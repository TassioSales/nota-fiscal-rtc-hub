"""API FastAPI completa: Cadastros, NFS-e, NFC-e, Eventos (CC-e/Cancelamento), Exportação CSV/ZIP e Simulador RTC."""

from __future__ import annotations

import csv
import io
import os
import sqlite3
import zipfile
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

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
from app.storage import DocumentStore

app = FastAPI(
    title="Nota Fiscal & Cupom RTC Hub API",
    version="0.2.0",
    description=(
        "Sistema completo de emissão de NFS-e (Padrão Nacional) e Cupom Fiscal (NFC-e) com "
        "cadastros, eventos fiscais (CC-e/Cancelamento), exportação contábil e motor da Reforma Tributária."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_store() -> DocumentStore:
    return DocumentStore()


# --- Schemas ---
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
    itens: list[ItemCupom] = Field(..., min_length=1)


class EventoJustificativaRequest(BaseModel):
    motivo: str = Field(..., min_length=15, description="Texto mínimo de 15 caracteres (padrão SEFAZ)")


# --- Health & Seed ---
@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "version": "0.2.0",
        "receita_federal_rtc": {
            "regime_regular_conectado": bool(os.getenv("RTC_REGULAR_URL")),
            "simples_nacional_conectado": bool(os.getenv("RTC_SIMPLES_URL")),
            "danfse_service_conectado": bool(os.getenv("DANFSE_SERVICE_URL")),
            "modo": "integrado" if os.getenv("RTC_REGULAR_URL") else "simulador-local-deterministico",
        },
    }


@app.post("/api/seed")
def seed_data() -> dict[str, int]:
    return get_store().seed_defaults()


# --- Cadastros CRUD ---
@app.get("/api/emitentes")
def listar_emitentes() -> list[dict[str, object]]:
    return get_store().list_emitentes()


@app.post("/api/emitentes", status_code=201)
def criar_emitente(req: EmitenteCreate) -> dict[str, object]:
    if not validate_cnpj(req.cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do emitente inválido.")
    try:
        return get_store().create_emitente(req.model_dump())
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="CNPJ já cadastrado.") from exc


@app.delete("/api/emitentes/{item_id}")
def excluir_emitente(item_id: int) -> dict[str, bool]:
    if not get_store().delete_emitente(item_id):
        raise HTTPException(status_code=404, detail="Emitente não encontrado.")
    return {"deleted": True}


@app.get("/api/clientes")
def listar_clientes() -> list[dict[str, object]]:
    return get_store().list_clientes()


@app.post("/api/clientes", status_code=201)
def criar_cliente(req: ClienteCreate) -> dict[str, object]:
    if not validate_cpf_or_cnpj(req.documento):
        raise HTTPException(status_code=422, detail="CPF/CNPJ do cliente inválido.")
    try:
        return get_store().create_cliente(req.model_dump())
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Documento já cadastrado.") from exc


@app.delete("/api/clientes/{item_id}")
def excluir_cliente(item_id: int) -> dict[str, bool]:
    if not get_store().delete_cliente(item_id):
        raise HTTPException(status_code=404, detail="Cliente não encontrado.")
    return {"deleted": True}


@app.get("/api/catalogo")
def listar_catalogo(tipo: str | None = None) -> list[dict[str, object]]:
    return get_store().list_catalogo(tipo=tipo)


@app.post("/api/catalogo", status_code=201)
def criar_item_catalogo(req: CatalogoCreate) -> dict[str, object]:
    try:
        return get_store().create_catalogo_item(req.model_dump())
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Código já cadastrado no catálogo.") from exc


@app.delete("/api/catalogo/{item_id}")
def excluir_item_catalogo(item_id: int) -> dict[str, bool]:
    if not get_store().delete_catalogo_item(item_id):
        raise HTTPException(status_code=404, detail="Item não encontrado.")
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


# --- Emissão NFS-e & NFC-e ---
@app.post("/api/nfse/emitir", status_code=201)
def emitir_nfse(req: EmitirNFSeRequest) -> dict[str, object]:
    if not validate_cnpj(req.emitente_cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do emitente inválido.")
    if not validate_cpf_or_cnpj(req.destinatario_documento):
        raise HTTPException(status_code=422, detail="CPF/CNPJ do tomador inválido.")

    store = get_store()
    numero = store.next_number("NFSE", serie=1)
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

    doc = {
        "tipo": "NFSE",
        "numero": numero,
        "serie": 1,
        "status": "AUTORIZADA",
        "chave_acesso": chave,
        "protocolo": f"NFSE{now.strftime('%Y%m%d%H%M%S')}{numero:04d}",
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
    return store.save(doc)


@app.post("/api/nfce/emitir", status_code=201)
def emitir_nfce(req: EmitirNFCeRequest) -> dict[str, object]:
    if not validate_cnpj(req.emitente_cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do emitente inválido.")
    if req.destinatario_documento.strip() and not validate_cpf_or_cnpj(req.destinatario_documento):
        raise HTTPException(status_code=422, detail="CPF/CNPJ do consumidor inválido.")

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

    store = get_store()
    numero = store.next_number("NFCE", serie=1)
    now = datetime.now(UTC)
    chave = generate_access_key(req.uf, req.emitente_cnpj, "65", 1, numero, emissao_dt=now)

    doc = {
        "tipo": "NFCE",
        "numero": numero,
        "serie": 1,
        "status": "AUTORIZADA",
        "chave_acesso": chave,
        "protocolo": f"NFCE{now.strftime('%Y%m%d%H%M%S')}{numero:04d}",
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
    return store.save(doc)


# --- Documentos, Eventos e Exportações ---
@app.get("/api/documentos")
def listar_documentos(
    tipo: str | None = None,
    status: str | None = None,
    q: str | None = None,
) -> list[dict[str, object]]:
    return get_store().list_documents(tipo=tipo, status=status, q=q)


@app.get("/api/documentos/{doc_id}")
def obter_documento(doc_id: int) -> dict[str, object]:
    doc = get_store().get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return doc


@app.get("/api/documentos/{doc_id}/xml")
def baixar_xml(doc_id: int) -> Response:
    doc = get_store().get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return Response(content=doc["xml_conteudo"], media_type="application/xml")


@app.get("/api/documentos/{doc_id}/danfe")
def visualizar_danfe(doc_id: int) -> Response:
    doc = get_store().get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return Response(content=render_printable_document_html(doc), media_type="text/html; charset=utf-8")


@app.post("/api/documentos/{doc_id}/cancelar")
def cancelar_documento(doc_id: int, req: EventoJustificativaRequest) -> dict[str, object]:
    store = get_store()
    doc = store.get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    if doc["status"] == "CANCELADA":
        raise HTTPException(status_code=409, detail="Documento já está cancelado.")
    updated = store.cancel(doc_id, req.motivo)
    assert updated is not None
    return updated


@app.post("/api/documentos/{doc_id}/carta-correcao")
def registrar_carta_correcao(doc_id: int, req: EventoJustificativaRequest) -> dict[str, object]:
    store = get_store()
    doc = store.get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    if doc["status"] == "CANCELADA":
        raise HTTPException(status_code=409, detail="Não é possível emitir CC-e para documento cancelado.")
    ev = store.add_event(doc_id, "CARTA_CORRECAO", req.motivo)
    return {"documento_id": doc_id, "evento": ev}


@app.get("/api/exportar/csv")
def exportar_livro_csv() -> Response:
    docs = get_store().list_documents()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id", "tipo", "numero", "serie", "status", "emitido_em", "chave_acesso",
            "emitente_cnpj", "destinatario_nome", "regime", "ano_referencia",
            "valor_total", "valor_cbs", "valor_ibs", "valor_is", "valor_legado", "carga_efetiva_pct",
        ]
    )
    for d in docs:
        t = d["tributos"]
        writer.writerow(
            [
                d["id"], d["tipo"], d["numero"], d["serie"], d["status"], d["emitido_em"], d["chave_acesso"],
                d["emitente_cnpj"], d["destinatario_nome"], d["regime"], d["ano_referencia"],
                f"{d['valor_total']:.2f}", f"{t['valor_cbs']:.2f}", f"{t['valor_ibs']:.2f}",
                f"{t['valor_is']:.2f}", f"{t['valor_tributo_legado']:.2f}", f"{t['carga_efetiva_pct']:.2f}",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="livro-fiscal-rtc.csv"'},
    )


@app.get("/api/exportar/xml-lote")
def exportar_xml_lote() -> Response:
    docs = [d for d in get_store().list_documents() if d["status"] == "AUTORIZADA"]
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


@app.get("/api/analytics/resumo")
def resumo_analytics() -> dict[str, object]:
    return get_store().analytics_summary()
