"""Suíte v0.3 (SQLite & PostgreSQL): Auth JWT, Idempotência, Contingência, Webhooks HMAC, A1 e BI."""

from __future__ import annotations

import base64
import io
import os
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main as main_module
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
from app.security import create_access_token, hash_password, sign_webhook_payload, verify_access_token, verify_password
from app.storage import DocumentStore, metadata


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(main_module, "_WEBHOOK_HTTP_CLIENT", None)
    if os.getenv("DATABASE_URL"):
        store = DocumentStore()
        metadata.drop_all(store.engine)
        metadata.create_all(store.engine)
    else:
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


def test_security_hashing_jwt_and_hmac():
    hashed = hash_password("SenhaForte123")
    assert verify_password("SenhaForte123", hashed) is True
    assert verify_password("Errada", hashed) is False
    assert verify_password("SenhaForte123", "malformado") is False

    token = create_access_token(email="user@empresa.com", tenant_id="t_abc", nome="Tassio")
    decoded = verify_access_token(token)
    assert decoded is not None
    assert decoded["tenant_id"] == "t_abc"
    assert verify_access_token(token + "tampered") is None
    assert verify_access_token("not-a-jwt") is None

    sig = sign_webhook_payload("secret123", b'{"evento":"EMISSAO"}')
    assert sig.startswith("sha256=")
    assert len(sig) == 71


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


def test_health_seed_and_crud_masters(client: TestClient):
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    assert h["version"] == "0.3.0"
    assert h["database_backend"] in ("sqlite", "postgresql")

    seeded = client.post("/api/seed").json()
    assert seeded == {"emitentes": 1, "clientes": 1, "catalogo": 3}
    assert client.post("/api/seed").json() == {"emitentes": 0, "clientes": 0, "catalogo": 0}

    assert len(client.get("/api/emitentes").json()) == 1
    assert len(client.get("/api/clientes").json()) == 1
    assert len(client.get("/api/catalogo?tipo=PRODUTO").json()) == 2
    assert len(client.get("/api/catalogo?tipo=SERVICO").json()) == 1

    dup = client.post("/api/emitentes", json={"razao_social": "Outro", "cnpj": "11.222.333/0001-81"})
    assert dup.status_code == 409
    assert client.post("/api/clientes", json={"nome": "X", "documento": "000"}).status_code == 422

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


def test_multitenant_jwt_auth_and_isolation(client: TestClient):
    reg1 = client.post(
        "/api/auth/register",
        json={"nome": "Ana Fiscal", "email": "ana@empresa1.com", "senha": "password123"},
    )
    assert reg1.status_code == 201
    tok1 = reg1.json()["access_token"]
    h1 = {"Authorization": f"Bearer {tok1}"}

    # E-mail duplicado -> 409
    assert (
        client.post(
            "/api/auth/register",
            json={"nome": "Ana 2", "email": "ana@empresa1.com", "senha": "password123"},
        ).status_code
        == 409
    )

    # Login válido e inválido
    login_ok = client.post("/api/auth/login", json={"email": "ana@empresa1.com", "senha": "password123"})
    assert login_ok.status_code == 200
    assert client.post("/api/auth/login", json={"email": "ana@empresa1.com", "senha": "wrong"}).status_code == 401

    # /api/auth/me
    me = client.get("/api/auth/me", headers=h1)
    assert me.status_code == 200
    assert me.json()["sub"] == "ana@empresa1.com"
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer invalido"}).status_code == 401

    # Isolamento entre tenant 1 e workspace default
    client.post("/api/seed", headers=h1)
    assert len(client.get("/api/emitentes", headers=h1).json()) == 1
    assert len(client.get("/api/emitentes").json()) == 0


def test_idempotency_contingency_webhooks_certificado_and_analytics_bi(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    # 1. Configura Webhook com MockTransport para capturar assinatura HMAC
    captured_requests: list[httpx.Request] = []

    def _handler(req: httpx.Request) -> httpx.Response:
        captured_requests.append(req)
        return httpx.Response(200, json={"received": True})

    mock_http = httpx.Client(transport=httpx.MockTransport(_handler))
    monkeypatch.setattr(main_module, "_WEBHOOK_HTTP_CLIENT", mock_http)

    wh = client.post(
        "/api/webhooks",
        json={
            "url": "https://erp.local/webhook",
            "secret": "segredo-super-forte",
            "eventos": ["EMISSAO", "CONTINGENCIA_TRANSMITIDA", "CANCELAMENTO", "CARTA_CORRECAO"],
        },
    )
    assert wh.status_code == 201
    wh_id = wh.json()["id"]
    assert len(client.get("/api/webhooks").json()) == 1

    # 2. Cadastra Certificado Digital A1 no Cofre
    cert_b64 = base64.b64encode(b"FAKE-PFX-BINARY-PAYLOAD-FOR-TEST").decode("ascii")
    cert = client.post(
        "/api/certificados",
        json={
            "apelido": "A1 Matriz",
            "cnpj": "11.222.333/0001-81",
            "arquivo_nome": "matriz.pfx",
            "conteudo_base64": cert_b64,
            "validade_ate": "2030-12-31",
        },
    )
    assert cert.status_code == 201
    assert cert.json()["status_validade"] == "VALIDO"
    assert len(cert.json()["sha256_fingerprint"]) == 64

    # Validação de erro no certificado
    bad_cert = client.post(
        "/api/certificados",
        json={
            "apelido": "Invalido",
            "cnpj": "11.222.333/0001-81",
            "conteudo_base64": "!!!not-base64!!!",
            "validade_ate": "2030-12-31",
        },
    )
    assert bad_cert.status_code == 422

    # 3. Emissão NFS-e com Idempotency-Key (repetição não duplica!)
    nfse_payload = {
        "emitente_nome": "Sales Data Analytics Ltda",
        "emitente_cnpj": "11.222.333/0001-81",
        "uf": "DF",
        "municipio_ibge": "5300108",
        "destinatario_nome": "Cliente Alpha SA",
        "destinatario_documento": "529.982.247-25",
        "descricao": "Consultoria em BI, SQL e Power BI",
        "valor_servico": 5000.0,
        "regime": "regime_regular",
        "ano_referencia": 2026,
    }
    r1 = client.post("/api/nfse/emitir", json=nfse_payload, headers={"Idempotency-Key": "req-nfse-001"})
    r2 = client.post("/api/nfse/emitir", json=nfse_payload, headers={"Idempotency-Key": "req-nfse-001"})
    assert r1.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]
    assert r1.json()["chave_acesso"] == r2.json()["chave_acesso"]

    # 4. Emissão NFC-e em CONTINGÊNCIA offline + transmissão em lote
    nfce_cont = client.post(
        "/api/nfce/emitir",
        json={
            "emitente_nome": "Mercado Cerrado Ltda",
            "emitente_cnpj": "11.222.333/0001-81",
            "uf": "DF",
            "forma_pagamento": "PIX",
            "desconto": 5.0,
            "valor_pago": 95.0,
            "regime": "simples_nacional",
            "ano_referencia": 2026,
            "contingencia": True,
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
        headers={"Idempotency-Key": "req-nfce-001"},
    )
    assert nfce_cont.status_code == 201
    assert nfce_cont.json()["status"] == "CONTINGENCIA"

    # Antes de transmitir, analytics mostra 1 contingência pendente
    bi_before = client.get("/api/analytics/completo").json()
    assert bi_before["kpis"]["contingencia"] == 1
    assert bi_before["saude_operacional"]["contingencia_pendente"] == 1
    assert bi_before["saude_operacional"]["certificado_status"] == "VALIDO"

    # Transmite contingências em lote
    sync = client.post("/api/documentos/contingencia/transmitir")
    assert sync.status_code == 200
    assert sync.json()["transmitidos"] == 1
    assert sync.json()["documentos"][0]["status"] == "AUTORIZADA"

    # 5. Verifica webhooks recebidos com HMAC válido
    assert len(captured_requests) >= 3
    for req in captured_requests:
        expected_sig = sign_webhook_payload("segredo-super-forte", req.content)
        assert req.headers["X-RTC-Signature"] == expected_sig
    deliveries = client.get("/api/webhooks/entregas").json()
    assert len(deliveries) >= 3
    assert all(d["sucesso"] for d in deliveries)

    # 6. Analytics Completo BI (KPIs, série diária, pagamento, top clientes, top itens, projeção 2026-2033)
    bi = client.get("/api/analytics/completo").json()
    assert bi["kpis"]["total_documentos"] == 2
    assert bi["kpis"]["autorizadas"] == 2
    assert bi["kpis"]["faturamento_liquido"] == 5095.0
    assert bi["kpis"]["total_descontos"] == 5.0
    assert bi["kpis"]["faturamento_bruto"] == 5100.0
    assert bi["kpis"]["ticket_medio"] == 2547.5
    assert len(bi["serie_diaria"]) >= 1
    assert len(bi["por_tipo"]) == 2
    assert len(bi["por_pagamento"]) == 2
    assert len(bi["top_clientes"]) == 2
    assert bi["top_clientes"][0]["nome"] == "Cliente Alpha SA"
    assert len(bi["top_itens"]) == 3
    assert len(bi["projecao_rtc"]) == 8
    assert bi["projecao_rtc"][0]["ano"] == 2026
    assert bi["projecao_rtc"][-1]["ano"] == 2033
    assert bi["saude_operacional"]["contingencia_pendente"] == 0
    assert bi["saude_operacional"]["webhooks_ativos"] == 1

    # Filtro por tipo no BI
    bi_nfce = client.get("/api/analytics/completo?tipo=NFCE").json()
    assert bi_nfce["kpis"]["total_documentos"] == 1
    assert bi_nfce["kpis"]["faturamento_liquido"] == 95.0

    # Exclusão de webhook e certificado
    assert client.delete(f"/api/webhooks/{wh_id}").status_code == 200
    assert client.delete(f"/api/certificados/{cert.json()['id']}").status_code == 200
    mock_http.close()


def test_full_fiscal_lifecycle_cce_cancel_and_exports(client: TestClient):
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
    nfse = r_nfse.json()
    xml_nfse = client.get(f"/api/documentos/{nfse['id']}/xml")
    assert "DigestValue" in xml_nfse.text
    ET.fromstring(xml_nfse.text)
    assert "DANFSe" in client.get(f"/api/documentos/{nfse['id']}/danfe").text

    cce = client.post(
        f"/api/documentos/{nfse['id']}/carta-correcao",
        json={"motivo": "Correcao da competencia de prestacao para dezembro de 2026"},
    )
    assert cce.status_code == 200
    assert cce.json()["evento"]["sequencia"] == 2

    r_nfce = client.post(
        "/api/nfce/emitir",
        json={
            "emitente_nome": "Mercado Cerrado Ltda",
            "emitente_cnpj": "11.222.333/0001-81",
            "forma_pagamento": "DINHEIRO",
            "desconto": 5.0,
            "valor_pago": 100.0,
            "itens": [{"descricao": "Cafe", "ncm": "09012100", "quantidade": 2, "valor_unitario": 50.0}],
        },
    )
    nfce = r_nfce.json()
    assert "Troco: R$ 5.00" in client.get(f"/api/documentos/{nfce['id']}/danfe").text

    csv_resp = client.get("/api/exportar/csv")
    assert "chave_acesso" in csv_resp.text and nfse["chave_acesso"] in csv_resp.text
    zip_resp = client.get("/api/exportar/xml-lote")
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        assert len(zf.namelist()) == 2

    assert (
        client.post(
            f"/api/documentos/{nfce['id']}/cancelar",
            json={"motivo": "Erro de digitacao no item do cupom fiscal emitido"},
        ).json()["status"]
        == "CANCELADA"
    )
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

    resumo = client.get("/api/analytics/resumo").json()
    assert resumo["autorizadas"] == 1
    assert resumo["canceladas"] == 1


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
