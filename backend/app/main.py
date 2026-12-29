"""API FastAPI para Emissão de NFS-e, Cupom Fiscal NFC-e e Simulação Reforma Tributária (RTC)."""

from __future__ import annotations

import os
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
    version="0.1.0",
    description=(
        "Emissão de NFS-e (Padrão Nacional) e Cupom Fiscal (NFC-e) com motor de cálculo "
        "da Reforma Tributária (CBS/IBS/IS) compatível com a Calculadora RTC da Receita Federal."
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
    regime: Literal["regime_regular", "simples_nacional"] = "simples_nacional"
    ano_referencia: int = Field(2026, ge=2026, le=2033)
    aliquota_icms: float = Field(0.18, ge=0.0, le=0.35)
    itens: list[ItemCupom] = Field(..., min_length=1)


class CancelarDocumentoRequest(BaseModel):
    motivo: str = Field(..., min_length=15, description="Justificativa mínima de 15 caracteres (padrão SEFAZ)")


@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "receita_federal_rtc": {
            "regime_regular_conectado": bool(os.getenv("RTC_REGULAR_URL")),
            "simples_nacional_conectado": bool(os.getenv("RTC_SIMPLES_URL")),
            "danfse_service_conectado": bool(os.getenv("DANFSE_SERVICE_URL")),
            "modo": "integrado" if os.getenv("RTC_REGULAR_URL") else "simulador-local-deterministico",
        },
    }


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
        "regime": req.regime,
        "ano_referencia": req.ano_referencia,
        "valor_total": round(req.valor_servico, 2),
        "itens": [],
        "tributos": tributos,
    }
    doc["xml_conteudo"] = build_nfse_dps_xml(doc)
    return store.save(doc)


@app.post("/api/nfce/emitir", status_code=201)
def emitir_nfce(req: EmitirNFCeRequest) -> dict[str, object]:
    if not validate_cnpj(req.emitente_cnpj):
        raise HTTPException(status_code=422, detail="CNPJ do emitente inválido.")
    if req.destinatario_documento.strip() and not validate_cpf_or_cnpj(req.destinatario_documento):
        raise HTTPException(status_code=422, detail="CPF/CNPJ do consumidor inválido.")

    itens_calc = []
    valor_total = 0.0
    valor_is_total = 0.0
    for item in req.itens:
        subtotal = round(item.quantidade * item.valor_unitario, 2)
        valor_total += subtotal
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

    valor_total = round(valor_total, 2)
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
        "regime": req.regime,
        "ano_referencia": req.ano_referencia,
        "valor_total": valor_total,
        "itens": itens_calc,
        "tributos": asdict(tax),
    }
    doc["xml_conteudo"] = build_nfce_xml(doc)
    return store.save(doc)


@app.get("/api/documentos")
def listar_documentos(tipo: str | None = None, status: str | None = None) -> list[dict[str, object]]:
    return get_store().list_documents(tipo=tipo, status=status)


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
def cancelar_documento(doc_id: int, req: CancelarDocumentoRequest) -> dict[str, object]:
    store = get_store()
    doc = store.get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    if doc["status"] == "CANCELADA":
        raise HTTPException(status_code=409, detail="Documento já está cancelado.")
    updated = store.cancel(doc_id, req.motivo)
    assert updated is not None
    return updated


@app.get("/api/analytics/resumo")
def resumo_analytics() -> dict[str, object]:
    return get_store().analytics_summary()
