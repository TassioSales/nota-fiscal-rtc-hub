"""Suíte completa de testes do Nota Fiscal & Cupom RTC Hub (unitários, integração REST, XML, ZIP e mocks RTC)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi.testclient import TestClient

from app.fiscal import (
    calculate_rtc_taxes,
    compute_access_key_dv,
    format_doc,
    generate_access_key,
    render_deterministic_qr_svg,
    try_external_rtc_calculator,
    validate_cnpj,
    validate_cpf,
    validate_cpf_or_cnpj,
)
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("NFE_HUB_DB_PATH", str(tmp_path / "test_fiscal.db"))
    return TestClient(app)


def test_cpf_cnpj_validation_and_formatting():
    assert validate_cnpj("11.222.333/0001-81") is True
    assert validate_cnpj("11.222.333/0001-82") is False
    assert validate_cnpj("00.000.000/0000-00") is False
    assert validate_cpf("529.982.247-25") is True
    assert validate_cpf("529.982.247-26") is False
    assert validate_cpf("111.111.111-11") is False
    assert validate_cpf_or_cnpj("12345") is False
    assert format_doc("52998224725") == "529.982.247-25"
    assert format_doc("11222333000181") == "11.222.333/0001-81"
    assert format_doc("abc") == "abc"


def test_access_key_44_digits_mod11_and_error():
    key = generate_access_key("DF", "11222333000181", "65", 1, 42, codigo_numerico=12345678)
    assert len(key) == 44
    assert key.isdigit()
    assert key[-1] == compute_access_key_dv(key[:43])
    with pytest.raises(ValueError, match="43"):
        compute_access_key_dv("123")


def test_rtc_tax_transition_and_simples_reduction():
    t2026 = calculate_rtc_taxes(1000.0, regime="regime_regular", ano_referencia=2026, aliquota_legado=0.05)
    t2030 = calculate_rtc_taxes(1000.0, regime="regime_regular", ano_referencia=2030, aliquota_legado=0.05)
    t2033 = calculate_rtc_taxes(1000.0, regime="regime_regular", ano_referencia=2033, aliquota_legado=0.05)
    tsimples = calculate_rtc_taxes(
        1000.0, regime="simples_nacional", ano_referencia=2033, aliquota_legado=0.05, reducao_aliquota_pct=50.0
    )
    assert t2026.valor_cbs == 9.0
    assert t2026.valor_ibs == 1.0
    assert t2026.valor_tributo_legado == 50.0
    assert t2030.valor_tributo_legado == 40.0
    assert t2033.valor_cbs == 88.0
    assert t2033.valor_ibs == 177.0
    assert t2033.valor_tributo_legado == 0.0
    assert tsimples.valor_cbs < t2033.valor_cbs


def test_external_rtc_adapter_with_mock_transport(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("RTC_REGULAR_URL", raising=False)
    assert try_external_rtc_calculator({"valor": 100}, "regime_regular") is None

    monkeypatch.setenv("RTC_REGULAR_URL", "http://rtc-regular.local:8080")
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"cbs": 8.8, "ibs": 17.7}))
    with httpx.Client(transport=transport) as mock_http:
        res = try_external_rtc_calculator({"valor": 100}, "regime_regular", http_client=mock_http)
    assert res == {"cbs": 8.8, "ibs": 17.7}

    fail_transport = httpx.MockTransport(lambda req: httpx.Response(503))
    with httpx.Client(transport=fail_transport) as fail_http:
        assert try_external_rtc_calculator({"valor": 100}, "regime_regular", http_client=fail_http) is None


def test_deterministic_qr_svg_renders_valid_svg():
    svg = render_deterministic_qr_svg("53261211222333000181650010000000011123456789")
    assert svg.startswith("<svg")
    assert "</svg>" in svg
    ET.fromstring(svg)


def test_health_and_seed_and_crud_masters(client: TestClient):
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    assert h["version"] == "0.2.0"

    seeded = client.post("/api/seed").json()
    assert seeded == {"emitentes": 1, "clientes": 1, "catalogo": 3}
    # Idempotente
    assert client.post("/api/seed").json() == {"emitentes": 0, "clientes": 0, "catalogo": 0}

    assert len(client.get("/api/emitentes").json()) == 1
    assert len(client.get("/api/clientes").json()) == 1
    assert len(client.get("/api/catalogo?tipo=PRODUTO").json()) == 2
    assert len(client.get("/api/catalogo?tipo=SERVICO").json()) == 1

    # Duplicado retorna 409 e inválido retorna 422
    dup = client.post(
        "/api/emitentes",
        json={"razao_social": "Outro", "cnpj": "11.222.333/0001-81"},
    )
    assert dup.status_code == 409
    bad_cli = client.post("/api/clientes", json={"nome": "X", "documento": "000"})
    assert bad_cli.status_code == 422

    # Cria e exclui item do catálogo
    created = client.post(
        "/api/catalogo",
        json={
            "tipo": "PRODUTO",
            "codigo": "NEW-99",
            "descricao": "Água Mineral 500ml",
            "ncm_ou_cserv": "22011000",
            "valor_unitario": 4.5,
        },
    )
    assert created.status_code == 201
    cid = created.json()["id"]
    assert client.delete(f"/api/catalogo/{cid}").status_code == 200
    assert client.delete(f"/api/catalogo/{cid}").status_code == 404


def test_full_fiscal_lifecycle_nfse_nfce_cce_cancel_and_exports(client: TestClient):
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
    assert nfse["xml_digest"]
    assert len(nfse["eventos"]) == 1
    assert nfse["eventos"][0]["tipo_evento"] == "EMISSAO"

    xml_nfse = client.get(f"/api/documentos/{nfse['id']}/xml")
    assert "DigestValue" in xml_nfse.text
    ET.fromstring(xml_nfse.text)
    danfse = client.get(f"/api/documentos/{nfse['id']}/danfe")
    assert "DANFSe" in danfse.text

    # 2. Carta de Correção (CC-e) na NFS-e
    cce = client.post(
        f"/api/documentos/{nfse['id']}/carta-correcao",
        json={"motivo": "Correcao da competencia de prestacao para dezembro de 2026"},
    )
    assert cce.status_code == 200
    assert cce.json()["evento"]["sequencia"] == 2
    det = client.get(f"/api/documentos/{nfse['id']}").json()
    assert len(det["eventos"]) == 2

    # 3. Emite Cupom NFC-e com desconto, IS e troco
    r_nfce = client.post(
        "/api/nfce/emitir",
        json={
            "emitente_nome": "Mercado Cerrado Ltda",
            "emitente_cnpj": "11.222.333/0001-81",
            "uf": "DF",
            "forma_pagamento": "DINHEIRO",
            "desconto": 5.0,
            "valor_pago": 100.0,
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
    assert nfce["valor_total"] == 95.0
    assert nfce["desconto"] == 5.0
    cupom_html = client.get(f"/api/documentos/{nfce['id']}/danfe").text
    assert "<svg" in cupom_html
    assert "Troco: R$ 5.00" in cupom_html

    # 4. Filtros de busca
    assert len(client.get("/api/documentos?tipo=NFSE&q=Exemplo").json()) == 1
    assert len(client.get("/api/documentos?tipo=NFCE").json()) == 1

    # 5. Exportação CSV e ZIP de XMLs
    csv_resp = client.get("/api/exportar/csv")
    assert csv_resp.status_code == 200
    assert "chave_acesso" in csv_resp.text
    assert nfse["chave_acesso"] in csv_resp.text

    zip_resp = client.get("/api/exportar/xml-lote")
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = zf.namelist()
        assert len(names) == 2

    # 6. Cancelamento e bloqueio de CC-e / recancelamento
    r_cancel = client.post(
        f"/api/documentos/{nfce['id']}/cancelar",
        json={"motivo": "Erro de digitacao no item do cupom fiscal emitido"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELADA"
    assert (
        client.post(
            f"/api/documentos/{nfce['id']}/cancelar",
            json={"motivo": "Tentativa duplicada de cancelamento"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/documentos/{nfce['id']}/carta-correcao",
            json={"motivo": "Tentativa de carta de correcao apos cancelamento"},
        ).status_code
        == 409
    )

    # 7. Analytics pós-cancelamento (considera apenas autorizadas)
    resumo = client.get("/api/analytics/resumo").json()
    assert resumo["total_documentos"] == 2
    assert resumo["autorizadas"] == 1
    assert resumo["canceladas"] == 1
    assert resumo["total_faturado"] == 5000.0


def test_validation_errors_and_rtc_simulator(client: TestClient):
    assert (
        client.post(
            "/api/nfce/emitir",
            json={
                "emitente_nome": "Loja",
                "emitente_cnpj": "11.222.333/0001-81",
                "desconto": 20.0,
                "itens": [{"descricao": "Item", "quantidade": 1, "valor_unitario": 10.0}],
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/nfce/emitir",
            json={
                "emitente_nome": "Loja",
                "emitente_cnpj": "11.222.333/0001-81",
                "valor_pago": 5.0,
                "itens": [{"descricao": "Item", "quantidade": 1, "valor_unitario": 10.0}],
            },
        ).status_code
        == 422
    )
    assert client.get("/api/documentos/99999").status_code == 404
    assert client.get("/api/documentos/99999/xml").status_code == 404
    assert client.get("/api/documentos/99999/danfe").status_code == 404

    sim = client.post("/api/rtc/simular", json={"valor_base": 10000.0, "ano_referencia": 2033}).json()
    assert len(sim["curva_transicao"]) == 8
    assert sim["calculo"]["valor_cbs"] == 880.0
