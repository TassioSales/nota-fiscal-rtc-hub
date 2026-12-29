"""API FastAPI v0.3: Multi-tenant JWT, PostgreSQL/SQLite, Contingência, Webhooks HMAC, Cofre A1 e Analytics BI."""

from __future__ import annotations

import csv
import io
import json
import os
import secrets
import zipfile
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import httpx
from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.fiscal import (
    RTC_TRANSITION_RATES,
    build_nfce_xml,
    build_nfse_dps_xml,
    calculate_rtc_taxes,
    generate_access_key,
    render_printable_document_html,
    try_external_rtc_calculator,
    validate_cnpj,
    validate_cpf_or_cnpj,
)
from app.security import (
    create_access_token,
    hash_password,
    inspect_certificate_a1,
    sign_webhook_payload,
    verify_access_token,
    verify_password,
)
from app.storage import DocumentStore

app = FastAPI(
    title="Nota Fiscal & Cupom RTC Hub API",
    version="0.3.0",
    description=(
        "Sistema web completo de emissão de NFS-e (Padrão Nacional) e Cupom Fiscal (NFC-e) com "
        "PostgreSQL/SQLite, multi-tenant JWT, contingência offline, webhooks HMAC, cofre A1 e Analytics BI."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Transport opcional injetável em testes de webhook
_WEBHOOK_HTTP_CLIENT: httpx.Client | None = None


def get_store() -> DocumentStore:
    return DocumentStore()


def _resolve_tenant(authorization: str | None) -> str:
    if not authorization:
        return "default"
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Cabeçalho Authorization inválido. Use: Bearer <token>.")
    payload = verify_access_token(parts[1])
    if not payload or not payload.get("tenant_id"):
        raise HTTPException(status_code=401, detail="Token JWT inválido ou expirado.")
    return str(payload["tenant_id"])


def _dispatch_webhooks(store: DocumentStore, *, tenant_id: str, evento: str, doc: dict[str, Any]) -> None:
    hooks = [w for w in store.list_webhooks(tenant_id=tenant_id) if w["ativo"] and evento in w["eventos"]]
    if not hooks:
        return
    body_dict = {
        "evento": evento,
        "tenant_id": tenant_id,
        "documento_id": doc["id"],
        "tipo": doc["tipo"],
        "numero": doc["numero"],
        "status": doc["status"],
        "chave_acesso": doc["chave_acesso"],
        "valor_total": doc["valor_total"],
        "ocorrido_em": datetime.now(UTC).isoformat(),
    }
    body_bytes = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
    for hook in hooks:
        signature = sign_webhook_payload(hook["secret"], body_bytes)
        headers = {
            "Content-Type": "application/json",
            "X-RTC-Event": evento,
            "X-RTC-Signature": signature,
        }
        status_http = 0
        sucesso = False
        erro = ""
        try:
            if _WEBHOOK_HTTP_CLIENT is not None:
                resp = _WEBHOOK_HTTP_CLIENT.post(hook["url"], content=body_bytes, headers=headers, timeout=3.0)
            else:
                resp = httpx.post(hook["url"], content=body_bytes, headers=headers, timeout=3.0)
            status_http = resp.status_code
            sucesso = 200 <= resp.status_code < 300
        except Exception as exc:
            erro = str(exc)[:300]
        store.record_webhook_delivery(
            webhook_id=int(hook["id"]),
            tenant_id=tenant_id,
            evento=evento,
            documento_id=int(doc["id"]),
            status_http=status_http,
            sucesso=sucesso,
            assinatura=signature,
            erro=erro,
        )


# --- Schemas ---
class AuthRegisterRequest(BaseModel):
    nome: str = Field(..., min_length=2)
    email: str = Field(..., min_length=5)
    senha: str = Field(..., min_length=6)
    empresa: str = Field("Empresa Padrão", min_length=2)


class AuthLoginRequest(BaseModel):
    email: str
    senha: str


class EmitenteCreate(BaseModel):
    razao_social: str = Field(..., min_length=2)
    cnpj: str
    uf: str = Field("DF", min_length=2, max_length=2)
    municipio_ibge: str = Field("5300108", min_length=7, max_length=7)
    regime: Literal["regime_regular", "simples_nacional"] = "regime_regular"
    inscricao_municipal: str = ""
    ambiente: Literal["homologacao", "producao"] = "homologacao"


class ClienteCreate(BaseModel):
    nome: str = Field(..., min_length=2)
    documento: str
    email: str = ""
    uf: str = Field("DF", min_length=2, max_length=2)


class CatalogoCreate(BaseModel):
    tipo: Literal["PRODUTO", "SERVICO"]
    codigo: str = Field(..., min_length=1)
    descricao: str = Field(..., min_length=2)
    ncm_ou_cserv: str = Field(..., min_length=4)
    valor_unitario: float = Field(..., gt=0)
    aliquota_is: float = Field(0.0, ge=0.0, le=0.50)


class WebhookCreate(BaseModel):
    url: str = Field(..., min_length=8)
    secret: str = Field(..., min_length=8)
    eventos: list[Literal["EMISSAO", "CANCELAMENTO", "CARTA_CORRECAO", "CONTINGENCIA_TRANSMITIDA"]] = Field(
        default_factory=lambda: ["EMISSAO", "CANCELAMENTO"]
    )


class CertificadoCreate(BaseModel):
    apelido: str = Field(..., min_length=2)
    cnpj: str
    arquivo_nome: str = Field("certificado_a1.pfx", min_length=3)
    conteudo_base64: str = Field(..., min_length=4)
    validade_ate: str = Field(..., min_length=10, description="Data YYYY-MM-DD")


class SimularRTCRequest(BaseModel):
    valor_base: float = Field(..., gt=0)
    regime: Literal["regime_regular", "simples_nacional"] = "regime_regular"
    ano_referencia: int = Field(2026, ge=2026, le=2033)
    aliquota_legado: float = Field(0.05, ge=0.0, le=0.35)
    aliquota_is: float = Field(0.0, ge=0.0, le=0.50)
    reducao_aliquota_pct: float = Field(0.0, ge=0.0, le=100.0)


class EmitirNFSeRequest(BaseModel):
    emitente_nome: str = Field(..., min_length=2)
    emitente_cnpj: str
    uf: str = Field("DF", min_length=2, max_length=2)
    municipio_ibge: str = Field("5300108", min_length=7, max_length=7)
    destinatario_nome: str = Field(..., min_length=2)
    destinatario_documento: str
    codigo_servico: str = "01.07.01"
    descricao: str = Field(..., min_length=3)
    valor_servico: float = Field(..., gt=0)
    regime: Literal["regime_regular", "simples_nacional"] = "regime_regular"
    ano_referencia: int = Field(2026, ge=2026, le=2033)
    aliquota_iss: float = Field(0.05, ge=0.0, le=0.05)
    reducao_aliquota_pct: float = Field(0.0, ge=0.0, le=100.0)
    contingencia: bool = False


class ItemCupom(BaseModel):
    codigo: str = "PROD-001"
    descricao: str = Field(..., min_length=1)
    ncm: str = "22021000"
    quantidade: float = Field(..., gt=0)
    valor_unitario: float = Field(..., gt=0)
    aliquota_is: float = Field(0.0, ge=0.0, le=0.50)


class EmitirNFCeRequest(BaseModel):
    emitente_nome: str = Field(..., min_length=2)
    emitente_cnpj: str
    uf: str = Field("DF", min_length=2, max_length=2)
    municipio_ibge: str = Field("5300108", min_length=7, max_length=7)
    destinatario_nome: str = "CONSUMIDOR FINAL"
    destinatario_documento: str = ""
    forma_pagamento: Literal["PIX", "CREDITO", "DEBITO", "DINHEIRO"] = "PIX"
    desconto: float = Field(0.0, ge=0.0)
    valor_pago: float | None = Field(None, ge=0.0)
    regime: Literal["regime_regular", "simples_nacional"] = "simples_nacional"
    ano_referencia: int = Field(2026, ge=2026, le=2033)
    aliquota_icms: float = Field(0.18, ge=0.0, le=0.35)
    contingencia: bool = False
    itens: list[ItemCupom] = Field(..., min_length=1)


class EventoJustificativaRequest(BaseModel):
    motivo: str = Field(..., min_length=15, description="Texto mínimo de 15 caracteres (padrão SEFAZ)")


# --- Health & Auth ---
@app.get("/api/health")
def health() -> dict[str, object]:
    store = get_store()
    return {
        "status": "ok",
        "version": "0.3.0",
        "database_backend": store.backend_name,
        "receita_federal_rtc": {
            "regime_regular_conectado": bool(os.getenv("RTC_REGULAR_URL")),
            "simples_nacional_conectado": bool(os.getenv("RTC_SIMPLES_URL")),
            "danfse_service_conectado": bool(os.getenv("DANFSE_SERVICE_URL")),
            "modo": "integrado" if os.getenv("RTC_REGULAR_URL") else "simulador-local-deterministico",
        },
    }


@app.post("/api/auth/register", status_code=201)
def registrar_usuario(req: AuthRegisterRequest) -> dict[str, object]:
    store = get_store()
    tenant_id = f"tenant_{secrets.token_hex(6)}"
    try:
        user = store.create_user(
            tenant_id=tenant_id,
            nome=req.nome,
            email=req.email,
            senha_hash=hash_password(req.senha),
        )
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="E-mail já cadastrado.") from exc
    token = create_access_token(email=user["email"], tenant_id=tenant_id, nome=user["nome"], role=user["role"])
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/api/auth/login")
def login_usuario(req: AuthLoginRequest) -> dict[str, object]:
    store = get_store()
    user = store.get_user_by_email(req.email)
    if not user or not verify_password(req.senha, user["senha_hash"]):
        raise HTTPException(status_code=401, detail="Credenciais inválidas.")
    token = create_access_token(
        email=user["email"],
        tenant_id=user["tenant_id"],
        nome=user["nome"],
        role=user["role"],
    )
    user_clean = {k: v for k, v in user.items() if k != "senha_hash"}
    return {"access_token": token, "token_type": "bearer", "user": user_clean}


AuthHeader = Annotated[str | None, Header()]
IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key")]


@app.get("/api/auth/me")
def usuario_atual(authorization: AuthHeader = None) -> dict[str, object]:
    if not authorization:
        raise HTTPException(status_code=401, detail="Token Bearer obrigatório.")
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Cabeçalho Authorization inválido.")
    payload = verify_access_token(parts[1])
    if not payload:
        raise HTTPException(status_code=401, detail="Token JWT inválido ou expirado.")
    return payload


@app.post("/api/seed")
def seed_data(authorization: AuthHeader = None) -> dict[str, int]:
    tenant_id = _resolve_tenant(authorization)
    return get_store().seed_defaults(tenant_id=tenant_id)


# --- Cadastros CRUD ---
@app.get("/api/emitentes")
def listar_emitentes(authorization: AuthHeader = None) -> list[dict[str, object]]:
    return get_store().list_emitentes(tenant_id=_resolve_tenant(authorization))


@app.post("/api/emitentes", status_code=201)
def criar_emitente(req: EmitenteCreate, authorization: AuthHeader = None) -> dict[str, object]:
    if not validate_cnpj(req.cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do emitente inválido.")
    try:
        return get_store().create_emitente(req.model_dump(), tenant_id=_resolve_tenant(authorization))
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="CNPJ já cadastrado.") from exc


@app.delete("/api/emitentes/{item_id}")
def excluir_emitente(item_id: int, authorization: AuthHeader = None) -> dict[str, bool]:
    if not get_store().delete_emitente(item_id, tenant_id=_resolve_tenant(authorization)):
        raise HTTPException(status_code=404, detail="Emitente não encontrado.")
    return {"deleted": True}


@app.get("/api/clientes")
def listar_clientes(authorization: AuthHeader = None) -> list[dict[str, object]]:
    return get_store().list_clientes(tenant_id=_resolve_tenant(authorization))


@app.post("/api/clientes", status_code=201)
def criar_cliente(req: ClienteCreate, authorization: AuthHeader = None) -> dict[str, object]:
    if not validate_cpf_or_cnpj(req.documento):
        raise HTTPException(status_code=422, detail="CPF/CNPJ do cliente inválido.")
    try:
        return get_store().create_cliente(req.model_dump(), tenant_id=_resolve_tenant(authorization))
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Documento já cadastrado.") from exc


@app.delete("/api/clientes/{item_id}")
def excluir_cliente(item_id: int, authorization: AuthHeader = None) -> dict[str, bool]:
    if not get_store().delete_cliente(item_id, tenant_id=_resolve_tenant(authorization)):
        raise HTTPException(status_code=404, detail="Cliente não encontrado.")
    return {"deleted": True}


@app.get("/api/catalogo")
def listar_catalogo(
    tipo: str | None = None,
    authorization: AuthHeader = None,
) -> list[dict[str, object]]:
    return get_store().list_catalogo(tipo=tipo, tenant_id=_resolve_tenant(authorization))


@app.post("/api/catalogo", status_code=201)
def criar_item_catalogo(req: CatalogoCreate, authorization: AuthHeader = None) -> dict[str, object]:
    try:
        return get_store().create_catalogo_item(req.model_dump(), tenant_id=_resolve_tenant(authorization))
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Código já cadastrado no catálogo.") from exc


@app.delete("/api/catalogo/{item_id}")
def excluir_item_catalogo(item_id: int, authorization: AuthHeader = None) -> dict[str, bool]:
    if not get_store().delete_catalogo_item(item_id, tenant_id=_resolve_tenant(authorization)):
        raise HTTPException(status_code=404, detail="Item não encontrado.")
    return {"deleted": True}


# --- Webhooks & Certificado A1 ---
@app.get("/api/webhooks")
def listar_webhooks(authorization: AuthHeader = None) -> list[dict[str, object]]:
    return get_store().list_webhooks(tenant_id=_resolve_tenant(authorization))


@app.post("/api/webhooks", status_code=201)
def criar_webhook(req: WebhookCreate, authorization: AuthHeader = None) -> dict[str, object]:
    return get_store().create_webhook(
        url=req.url,
        secret=req.secret,
        eventos=list(req.eventos),
        tenant_id=_resolve_tenant(authorization),
    )


@app.delete("/api/webhooks/{webhook_id}")
def excluir_webhook(webhook_id: int, authorization: AuthHeader = None) -> dict[str, bool]:
    if not get_store().delete_webhook(webhook_id, tenant_id=_resolve_tenant(authorization)):
        raise HTTPException(status_code=404, detail="Webhook não encontrado.")
    return {"deleted": True}


@app.get("/api/webhooks/entregas")
def listar_entregas_webhooks(authorization: AuthHeader = None) -> list[dict[str, object]]:
    return get_store().list_webhook_deliveries(tenant_id=_resolve_tenant(authorization))


@app.get("/api/certificados")
def listar_certificados(authorization: AuthHeader = None) -> list[dict[str, object]]:
    return get_store().list_certificados(tenant_id=_resolve_tenant(authorization))


@app.post("/api/certificados", status_code=201)
def cadastrar_certificado(req: CertificadoCreate, authorization: AuthHeader = None) -> dict[str, object]:
    if not validate_cnpj(req.cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do certificado A1 inválido.")
    try:
        meta = inspect_certificate_a1(
            arquivo_nome=req.arquivo_nome,
            conteudo_base64=req.conteudo_base64,
            validade_ate=req.validade_ate,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return get_store().create_certificado(
        {"apelido": req.apelido, "cnpj": req.cnpj, **meta},
        tenant_id=_resolve_tenant(authorization),
    )


@app.delete("/api/certificados/{cert_id}")
def excluir_certificado(cert_id: int, authorization: AuthHeader = None) -> dict[str, bool]:
    if not get_store().delete_certificado(cert_id, tenant_id=_resolve_tenant(authorization)):
        raise HTTPException(status_code=404, detail="Certificado não encontrado.")
    return {"deleted": True}


# --- Simulador RTC ---
@app.post("/api/rtc/simular")
def simular_rtc(req: SimularRTCRequest) -> dict[str, object]:
    atual = calculate_rtc_taxes(
        req.valor_base,
        regime=req.regime,
        ano_referencia=req.ano_referencia,
        aliquota_legado=req.aliquota_legado,
        aliquota_is=req.aliquota_is,
        reducao_aliquota_pct=req.reducao_aliquota_pct,
    )
    comparativo_simples = calculate_rtc_taxes(
        req.valor_base,
        regime="simples_nacional",
        ano_referencia=req.ano_referencia,
        aliquota_legado=req.aliquota_legado,
        aliquota_is=req.aliquota_is,
        reducao_aliquota_pct=req.reducao_aliquota_pct,
    )
    comparativo_regular = calculate_rtc_taxes(
        req.valor_base,
        regime="regime_regular",
        ano_referencia=req.ano_referencia,
        aliquota_legado=req.aliquota_legado,
        aliquota_is=req.aliquota_is,
        reducao_aliquota_pct=req.reducao_aliquota_pct,
    )
    curva = [
        asdict(
            calculate_rtc_taxes(
                req.valor_base,
                regime=req.regime,
                ano_referencia=ano,
                aliquota_legado=req.aliquota_legado,
                aliquota_is=req.aliquota_is,
                reducao_aliquota_pct=req.reducao_aliquota_pct,
            )
        )
        for ano in sorted(RTC_TRANSITION_RATES)
    ]
    return {
        "calculo": asdict(atual),
        "comparativo": {
            "regime_regular": asdict(comparativo_regular),
            "simples_nacional": asdict(comparativo_simples),
        },
        "curva_transicao": curva,
    }


# --- Emissão NFS-e & NFC-e (com Idempotency-Key + Contingência + Webhooks) ---
@app.post("/api/nfse/emitir", status_code=201)
def emitir_nfse(
    req: EmitirNFSeRequest,
    authorization: AuthHeader = None,
    idempotency_key: IdempotencyHeader = None,
) -> dict[str, object]:
    tenant_id = _resolve_tenant(authorization)
    if not validate_cnpj(req.emitente_cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do emitente inválido.")
    if not validate_cpf_or_cnpj(req.destinatario_documento):
        raise HTTPException(status_code=422, detail="CPF/CNPJ do tomador inválido.")

    store = get_store()
    if idempotency_key:
        existing = store.find_by_idempotency_key(idempotency_key, tenant_id=tenant_id)
        if existing:
            return existing

    numero = store.next_number("NFSE", serie=1, tenant_id=tenant_id)
    now = datetime.now(UTC)
    chave = generate_access_key(req.uf, req.emitente_cnpj, "90", 1, numero, emissao_dt=now)
    tax = calculate_rtc_taxes(
        req.valor_servico,
        regime=req.regime,
        ano_referencia=req.ano_referencia,
        aliquota_legado=req.aliquota_iss,
        reducao_aliquota_pct=req.reducao_aliquota_pct,
    )
    external = try_external_rtc_calculator({"valor": req.valor_servico, "ano": req.ano_referencia}, req.regime)
    tributos = asdict(tax)
    if external:
        tributos["motor_origem"] = "receita-federal-rtc-api"

    status_doc = "CONTINGENCIA" if req.contingencia else "AUTORIZADA"
    modo_emissao = "CONTINGENCIA" if req.contingencia else "NORMAL"
    prefix = "CONT-NFSE" if req.contingencia else "NFSE"

    doc = {
        "idempotency_key": idempotency_key,
        "tipo": "NFSE",
        "numero": numero,
        "serie": 1,
        "status": status_doc,
        "modo_emissao": modo_emissao,
        "chave_acesso": chave,
        "protocolo": f"{prefix}{now.strftime('%Y%m%d%H%M%S')}{numero:04d}",
        "emitido_em": now.isoformat(),
        "uf": req.uf.upper(),
        "municipio_ibge": req.municipio_ibge,
        "emitente_nome": req.emitente_nome,
        "emitente_cnpj": req.emitente_cnpj,
        "destinatario_nome": req.destinatario_nome,
        "destinatario_documento": req.destinatario_documento,
        "descricao": req.descricao,
        "codigo_servico": req.codigo_servico,
        "forma_pagamento": None,
        "desconto": 0.0,
        "valor_pago": round(req.valor_servico, 2),
        "regime": req.regime,
        "ano_referencia": req.ano_referencia,
        "valor_total": round(req.valor_servico, 2),
        "itens": [],
        "tributos": tributos,
    }
    xml_text, digest = build_nfse_dps_xml(doc)
    doc["xml_conteudo"] = xml_text
    doc["xml_digest"] = digest
    saved = store.save(doc, tenant_id=tenant_id)
    _dispatch_webhooks(store, tenant_id=tenant_id, evento="EMISSAO", doc=saved)
    return saved


@app.post("/api/nfce/emitir", status_code=201)
def emitir_nfce(
    req: EmitirNFCeRequest,
    authorization: AuthHeader = None,
    idempotency_key: IdempotencyHeader = None,
) -> dict[str, object]:
    tenant_id = _resolve_tenant(authorization)
    if not validate_cnpj(req.emitente_cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do emitente inválido.")
    if req.destinatario_documento.strip() and not validate_cpf_or_cnpj(req.destinatario_documento):
        raise HTTPException(status_code=422, detail="CPF/CNPJ do consumidor inválido.")

    store = get_store()
    if idempotency_key:
        existing = store.find_by_idempotency_key(idempotency_key, tenant_id=tenant_id)
        if existing:
            return existing

    itens_calc = []
    bruto = 0.0
    valor_is_total = 0.0
    for item in req.itens:
        subtotal = round(item.quantidade * item.valor_unitario, 2)
        bruto += subtotal
        valor_is_total += round(subtotal * item.aliquota_is, 2)
        itens_calc.append(
            {
                "codigo": item.codigo,
                "descricao": item.descricao,
                "ncm": item.ncm,
                "quantidade": item.quantidade,
                "valor_unitario": item.valor_unitario,
                "aliquota_is": item.aliquota_is,
                "subtotal": subtotal,
            }
        )

    if req.desconto >= bruto:
        raise HTTPException(status_code=422, detail="Desconto não pode ser igual ou superior ao total bruto.")

    valor_total = round(bruto - req.desconto, 2)
    valor_pago = round(req.valor_pago if req.valor_pago is not None else valor_total, 2)
    if valor_pago < valor_total:
        raise HTTPException(status_code=422, detail="Valor pago é inferior ao total líquido do cupom.")

    aliq_is_efetiva = (valor_is_total / valor_total) if valor_total > 0 else 0.0
    tax = calculate_rtc_taxes(
        valor_total,
        regime=req.regime,
        ano_referencia=req.ano_referencia,
        aliquota_legado=req.aliquota_icms,
        aliquota_is=aliq_is_efetiva,
    )

    numero = store.next_number("NFCE", serie=1, tenant_id=tenant_id)
    now = datetime.now(UTC)
    chave = generate_access_key(req.uf, req.emitente_cnpj, "65", 1, numero, emissao_dt=now)

    status_doc = "CONTINGENCIA" if req.contingencia else "AUTORIZADA"
    modo_emissao = "CONTINGENCIA" if req.contingencia else "NORMAL"
    prefix = "CONT-NFCE" if req.contingencia else "NFCE"

    doc = {
        "idempotency_key": idempotency_key,
        "tipo": "NFCE",
        "numero": numero,
        "serie": 1,
        "status": status_doc,
        "modo_emissao": modo_emissao,
        "chave_acesso": chave,
        "protocolo": f"{prefix}{now.strftime('%Y%m%d%H%M%S')}{numero:04d}",
        "emitido_em": now.isoformat(),
        "uf": req.uf.upper(),
        "municipio_ibge": req.municipio_ibge,
        "emitente_nome": req.emitente_nome,
        "emitente_cnpj": req.emitente_cnpj,
        "destinatario_nome": req.destinatario_nome,
        "destinatario_documento": req.destinatario_documento,
        "descricao": f"Cupom Fiscal NFC-e ({len(itens_calc)} item(ns))",
        "codigo_servico": None,
        "forma_pagamento": req.forma_pagamento,
        "desconto": round(req.desconto, 2),
        "valor_pago": valor_pago,
        "regime": req.regime,
        "ano_referencia": req.ano_referencia,
        "valor_total": valor_total,
        "itens": itens_calc,
        "tributos": asdict(tax),
    }
    xml_text, digest = build_nfce_xml(doc)
    doc["xml_conteudo"] = xml_text
    doc["xml_digest"] = digest
    saved = store.save(doc, tenant_id=tenant_id)
    _dispatch_webhooks(store, tenant_id=tenant_id, evento="EMISSAO", doc=saved)
    return saved


# --- Documentos, Contingência, Eventos e Exportações ---
@app.get("/api/documentos")
def listar_documentos(
    tipo: str | None = None,
    status: str | None = None,
    q: str | None = None,
    authorization: AuthHeader = None,
) -> list[dict[str, object]]:
    return get_store().list_documents(tenant_id=_resolve_tenant(authorization), tipo=tipo, status=status, q=q)


@app.post("/api/documentos/contingencia/transmitir")
def transmitir_contingencias(authorization: AuthHeader = None) -> dict[str, object]:
    tenant_id = _resolve_tenant(authorization)
    store = get_store()
    transmitted = store.transmit_contingencies(tenant_id=tenant_id)
    for doc in transmitted:
        _dispatch_webhooks(store, tenant_id=tenant_id, evento="CONTINGENCIA_TRANSMITIDA", doc=doc)
    return {"transmitidos": len(transmitted), "documentos": transmitted}


@app.get("/api/documentos/{doc_id}")
def obter_documento(doc_id: int, authorization: AuthHeader = None) -> dict[str, object]:
    doc = get_store().get(doc_id, tenant_id=_resolve_tenant(authorization))
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return doc


@app.get("/api/documentos/{doc_id}/xml")
def baixar_xml(doc_id: int, authorization: AuthHeader = None) -> Response:
    doc = get_store().get(doc_id, tenant_id=_resolve_tenant(authorization))
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return Response(content=doc["xml_conteudo"], media_type="application/xml")


@app.get("/api/documentos/{doc_id}/danfe")
def visualizar_danfe(doc_id: int, authorization: AuthHeader = None) -> Response:
    doc = get_store().get(doc_id, tenant_id=_resolve_tenant(authorization))
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return Response(content=render_printable_document_html(doc), media_type="text/html; charset=utf-8")


@app.post("/api/documentos/{doc_id}/cancelar")
def cancelar_documento(
    doc_id: int,
    req: EventoJustificativaRequest,
    authorization: AuthHeader = None,
) -> dict[str, object]:
    tenant_id = _resolve_tenant(authorization)
    store = get_store()
    doc = store.get(doc_id, tenant_id=tenant_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    if doc["status"] == "CANCELADA":
        raise HTTPException(status_code=409, detail="Documento já está cancelado.")
    updated = store.cancel(doc_id, req.motivo, tenant_id=tenant_id)
    assert updated is not None
    _dispatch_webhooks(store, tenant_id=tenant_id, evento="CANCELAMENTO", doc=updated)
    return updated


@app.post("/api/documentos/{doc_id}/carta-correcao")
def registrar_carta_correcao(
    doc_id: int,
    req: EventoJustificativaRequest,
    authorization: AuthHeader = None,
) -> dict[str, object]:
    tenant_id = _resolve_tenant(authorization)
    store = get_store()
    doc = store.get(doc_id, tenant_id=tenant_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    if doc["status"] == "CANCELADA":
        raise HTTPException(status_code=409, detail="Não é possível emitir CC-e para documento cancelado.")
    ev = store.add_event(doc_id, "CARTA_CORRECAO", req.motivo)
    _dispatch_webhooks(store, tenant_id=tenant_id, evento="CARTA_CORRECAO", doc=doc)
    return {"documento_id": doc_id, "evento": ev}


@app.get("/api/exportar/csv")
def exportar_livro_csv(authorization: AuthHeader = None) -> Response:
    docs = get_store().list_documents(tenant_id=_resolve_tenant(authorization))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id", "tipo", "numero", "serie", "status", "modo_emissao", "emitido_em", "chave_acesso",
            "emitente_cnpj", "destinatario_nome", "regime", "ano_referencia",
            "valor_total", "valor_cbs", "valor_ibs", "valor_is", "valor_legado", "carga_efetiva_pct",
        ]
    )
    for d in docs:
        t = d["tributos"]
        writer.writerow(
            [
                d["id"], d["tipo"], d["numero"], d["serie"], d["status"], d.get("modo_emissao", "NORMAL"),
                d["emitido_em"], d["chave_acesso"], d["emitente_cnpj"], d["destinatario_nome"],
                d["regime"], d["ano_referencia"], f"{d['valor_total']:.2f}", f"{t['valor_cbs']:.2f}",
                f"{t['valor_ibs']:.2f}", f"{t['valor_is']:.2f}", f"{t['valor_tributo_legado']:.2f}",
                f"{t['carga_efetiva_pct']:.2f}",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="livro-fiscal-rtc.csv"'},
    )


@app.get("/api/exportar/xml-lote")
def exportar_xml_lote(authorization: AuthHeader = None) -> Response:
    tenant_id = _resolve_tenant(authorization)
    docs = [d for d in get_store().list_documents(tenant_id=tenant_id) if d["status"] == "AUTORIZADA"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for d in docs:
            fname = f"{d['tipo']}_{d['numero']:06d}_{d['chave_acesso']}.xml"
            zf.writestr(fname, d["xml_conteudo"])
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="xml-lote-fiscal.zip"'},
    )


# --- Analytics (Resumo + Página Completa BI) ---
@app.get("/api/analytics/resumo")
def resumo_analytics(authorization: AuthHeader = None) -> dict[str, object]:
    return get_store().analytics_summary(tenant_id=_resolve_tenant(authorization))


@app.get("/api/analytics/completo")
def analytics_completo(
    tipo: str | None = None,
    regime: str | None = None,
    status: str | None = None,
    ano_referencia: int | None = None,
    authorization: AuthHeader = None,
) -> dict[str, object]:
    return get_store().analytics_complete(
        tenant_id=_resolve_tenant(authorization),
        tipo=tipo,
        regime=regime,
        status=status,
        ano_referencia=ano_referencia,
    )
