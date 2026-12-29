"""Testes automatizados do motor fiscal (CPF/CNPJ, chave 44 dígitos, RTC, XML, NFS-e e NFC-e)."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from app.fiscal import (
    calculate_rtc_taxes,
    compute_access_key_dv,
    generate_access_key,
    validate_cnpj,
    validate_cpf,
)
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("NFE_HUB_DB_PATH", str(tmp_path / "test_fiscal.db"))
    return TestClient(app)


def test_cpf_and_cnpj_validation():
    assert validate_cnpj("11.222.333/0001-81") is True
    assert validate_cnpj("11.222.333/0001-82") is False
    assert validate_cnpj("00.000.000/0000-00") is False
    assert validate_cpf("529.982.247-25") is True
    assert validate_cpf("529.982.247-26") is False


def test_access_key_44_digits_and_mod11_dv():
    key = generate_access_key("DF", "11222333000181", "65", 1, 42, codigo_numerico=12345678)
    assert len(key) == 44
    assert key.isdigit()
    assert key[-1] == compute_access_key_dv(key[:43])


def test_rtc_tax_transition_2026_vs_2033():
    t2026 = calculate_rtc_taxes(1000.0, regime="regime_regular", ano_referencia=2026, aliquota_legado=0.05)
    t2033 = calculate_rtc_taxes(1000.0, regime="regime_regular", ano_referencia=2033, aliquota_legado=0.05)
    assert t2026.valor_cbs == 9.0
    assert t2026.valor_ibs == 1.0
    assert t2026.valor_tributo_legado == 50.0
    assert t2033.valor_cbs == 88.0
    assert t2033.valor_ibs == 177.0
    assert t2033.valor_tributo_legado == 0.0


def test_emit_nfse_nfce_xml_danfe_cancel_and_analytics(client: TestClient):
    # 1. Emite NFS-e
    r_nfse = client.post(
        "/api/nfse/emitir",
        json={
            "emitente_nome": "Sales Data Analytics Ltda",
            "emitente_cnpj": "11.222.333/0001-81",
            "uf": "DF",
            "municipio_ibge": "5300108",
            "destinatario_nome": "Cliente Exemplo SA",
            "destinatario_documento": "529.982.247-25",
            "descricao": "Consultoria em BI, SQL e Power BI",
            "valor_servico": 5000.0,
            "regime": "regime_regular",
            "ano_referencia": 2026,
        },
    )
    assert r_nfse.status_code == 201
    nfse = r_nfse.json()
    assert nfse["tipo"] == "NFSE"
    assert len(nfse["chave_acesso"]) == 44
    xml_nfse = client.get(f"/api/documentos/{nfse['id']}/xml")
    assert xml_nfse.status_code == 200
    ET.fromstring(xml_nfse.text)
    danfse = client.get(f"/api/documentos/{nfse['id']}/danfe")
    assert "DANFSe" in danfse.text

    # 2. Emite Cupom Fiscal NFC-e
    r_nfce = client.post(
        "/api/nfce/emitir",
        json={
            "emitente_nome": "Mercado Cerrado Ltda",
            "emitente_cnpj": "11.222.333/0001-81",
            "uf": "DF",
            "forma_pagamento": "PIX",
            "regime": "simples_nacional",
            "ano_referencia": 2026,
            "itens": [
                {"descricao": "Cafe Especial 500g", "ncm": "09012100", "quantidade": 2, "valor_unitario": 45.0},
                {
                    "descricao": "Refrigerante 2L",
                    "ncm": "22021000",
                    "quantidade": 1,
                    "valor_unitario": 10.0,
                    "aliquota_is": 0.10,
                },
            ],
        },
    )
    assert r_nfce.status_code == 201
    nfce = r_nfce.json()
    assert nfce["valor_total"] == 100.0
    assert nfce["tributos"]["valor_is"] == 1.0
    xml_nfce = client.get(f"/api/documentos/{nfce['id']}/xml")
    assert xml_nfce.status_code == 200
    ET.fromstring(xml_nfce.text)
    cupom_html = client.get(f"/api/documentos/{nfce['id']}/danfe")
    assert "Cupom Fiscal" in cupom_html.text

    # 3. Analytics antes do cancelamento
    resumo = client.get("/api/analytics/resumo").json()
    assert resumo["autorizadas"] == 2
    assert resumo["total_faturado"] == 5100.0

    # 4. Cancelamento
    r_cancel = client.post(
        f"/api/documentos/{nfce['id']}/cancelar",
        json={"motivo": "Erro de digitacao no item do cupom fiscal"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELADA"


def test_rejects_invalid_cnpj_and_simulates_rtc(client: TestClient):
    bad = client.post(
        "/api/nfse/emitir",
        json={
            "emitente_nome": "Empresa",
            "emitente_cnpj": "00.000.000/0000-00",
            "destinatario_nome": "Tomador",
            "destinatario_documento": "529.982.247-25",
            "descricao": "Servico",
            "valor_servico": 100.0,
        },
    )
    assert bad.status_code == 422

    sim = client.post("/api/rtc/simular", json={"valor_base": 10000.0, "ano_referencia": 2033})
    assert sim.status_code == 200
    body = sim.json()
    assert len(body["curva_transicao"]) == 8
    assert body["calculo"]["valor_cbs"] == 880.0
