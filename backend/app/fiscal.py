"""Motor fiscal brasileiro: CPF/CNPJ, chave 44 dígitos, RTC (CBS/IBS/IS), XML SHA-256, QR SVG e DANFSe/NFC-e."""

from __future__ import annotations

import base64
import hashlib
import html
import os
import random
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from xml.etree import ElementTree as ET

import httpx

UF_CODES: dict[str, str] = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16", "TO": "17",
    "MA": "21", "PI": "22", "CE": "23", "RN": "24", "PB": "25", "PE": "26", "AL": "27",
    "SE": "28", "BA": "29", "MG": "31", "ES": "32", "RJ": "33", "SP": "35", "PR": "41",
    "SC": "42", "RS": "43", "MS": "50", "MT": "51", "GO": "52", "DF": "53",
}

RTC_TRANSITION_RATES: dict[int, tuple[float, float]] = {
    2026: (0.009, 0.001),
    2027: (0.088, 0.001),
    2028: (0.088, 0.001),
    2029: (0.088, 0.0177),
    2030: (0.088, 0.0354),
    2031: (0.088, 0.0531),
    2032: (0.088, 0.0708),
    2033: (0.088, 0.177),
}


def only_digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def validate_cpf(cpf: str) -> bool:
    digits = only_digits(cpf)
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    for idx in (9, 10):
        total = sum(int(digits[i]) * ((idx + 1) - i) for i in range(idx))
        check = ((total * 10) % 11) % 10
        if check != int(digits[idx]):
            return False
    return True


def validate_cnpj(cnpj: str) -> bool:
    digits = only_digits(cnpj)
    if len(digits) != 14 or len(set(digits)) == 1:
        return False
    weights_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    weights_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for weights, pos in ((weights_1, 12), (weights_2, 13)):
        rem = sum(int(digits[i]) * weights[i] for i in range(pos)) % 11
        expected = 0 if rem < 2 else 11 - rem
        if expected != int(digits[pos]):
            return False
    return True


def validate_cpf_or_cnpj(doc: str) -> bool:
    digits = only_digits(doc)
    if len(digits) == 11:
        return validate_cpf(digits)
    if len(digits) == 14:
        return validate_cnpj(digits)
    return False


def format_doc(doc: str) -> str:
    d = only_digits(doc)
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return doc


def compute_access_key_dv(key43: str) -> str:
    if len(key43) != 43 or not key43.isdigit():
        raise ValueError("Base da chave de acesso deve conter exatamente 43 dígitos")
    weight = 2
    total = 0
    for ch in reversed(key43):
        total += int(ch) * weight
        weight = 2 if weight == 9 else weight + 1
    rem = total % 11
    dv = 0 if rem in (0, 1) else 11 - rem
    return str(dv)


def generate_access_key(
    uf: str,
    cnpj_emitente: str,
    modelo: str,
    serie: int,
    numero: int,
    *,
    emissao_dt: datetime | None = None,
    codigo_numerico: int | None = None,
) -> str:
    dt = emissao_dt or datetime.now(UTC)
    c_uf = UF_CODES.get(uf.upper(), "53")
    aamm = dt.strftime("%y%m")
    cnpj = only_digits(cnpj_emitente).zfill(14)[:14]
    mod = modelo.zfill(2)[:2]
    ser = f"{serie:03d}"
    nnf = f"{numero:09d}"
    tp_emis = "1"
    cnf = f"{codigo_numerico if codigo_numerico is not None else random.randint(10000000, 99999999):08d}"
    base43 = f"{c_uf}{aamm}{cnpj}{mod}{ser}{nnf}{tp_emis}{cnf}"
    return base43 + compute_access_key_dv(base43)


@dataclass
class TaxBreakdown:
    regime: str
    ano_referencia: int
    base_calculo: float
    aliquota_cbs: float
    valor_cbs: float
    aliquota_ibs: float
    valor_ibs: float
    aliquota_is: float
    valor_is: float
    aliquota_tributo_legado: float
    valor_tributo_legado: float
    total_tributos: float
    carga_efetiva_pct: float
    motor_origem: str = "simulador-local-rtc"


def calculate_rtc_taxes(
    valor_base: float,
    *,
    regime: str = "regime_regular",
    ano_referencia: int = 2026,
    aliquota_legado: float = 0.05,
    aliquota_is: float = 0.0,
    reducao_aliquota_pct: float = 0.0,
) -> TaxBreakdown:
    ano = max(2026, min(2033, ano_referencia))
    cbs_ref, ibs_ref = RTC_TRANSITION_RATES[ano]
    fator_red = max(0.0, 1.0 - (reducao_aliquota_pct / 100.0))

    if regime == "simples_nacional":
        aliq_cbs = round(cbs_ref * 0.35 * fator_red, 5)
        aliq_ibs = round(ibs_ref * 0.35 * fator_red, 5)
        aliq_leg = round(aliquota_legado * 0.60, 5)
    else:
        aliq_cbs = round(cbs_ref * fator_red, 5)
        aliq_ibs = round(ibs_ref * fator_red, 5)
        if ano <= 2028:
            aliq_leg = aliquota_legado
        elif ano == 2033:
            aliq_leg = 0.0
        else:
            step = (ano - 2028) * 0.10
            aliq_leg = round(aliquota_legado * max(0.0, 1.0 - step), 5)

    valor_cbs = round(valor_base * aliq_cbs, 2)
    valor_ibs = round(valor_base * aliq_ibs, 2)
    valor_is = round(valor_base * max(0.0, aliquota_is), 2)
    valor_leg = round(valor_base * aliq_leg, 2)
    total = round(valor_cbs + valor_ibs + valor_is + valor_leg, 2)
    carga = round((total / valor_base) * 100.0, 2) if valor_base > 0 else 0.0

    return TaxBreakdown(
        regime=regime,
        ano_referencia=ano,
        base_calculo=round(valor_base, 2),
        aliquota_cbs=aliq_cbs,
        valor_cbs=valor_cbs,
        aliquota_ibs=aliq_ibs,
        valor_ibs=valor_ibs,
        aliquota_is=round(max(0.0, aliquota_is), 5),
        valor_is=valor_is,
        aliquota_tributo_legado=aliq_leg,
        valor_tributo_legado=valor_leg,
        total_tributos=total,
        carga_efetiva_pct=carga,
    )


def try_external_rtc_calculator(
    payload: dict[str, Any],
    regime: str,
    *,
    http_client: httpx.Client | None = None,
) -> dict[str, Any] | None:
    """Consulta opcionalmente a API oficial ReceitaFederal/calculadora-rtc-* quando configurada."""
    url = (
        os.getenv("RTC_SIMPLES_URL")
        if regime == "simples_nacional"
        else os.getenv("RTC_REGULAR_URL")
    )
    if not url:
        return None
    endpoint = f"{url.rstrip('/')}/api/calculadora/regime-geral"
    try:
        if http_client is not None:
            resp = http_client.post(endpoint, json=payload, timeout=3.0)
        else:
            resp = httpx.post(endpoint, json=payload, timeout=3.0)
        if resp.status_code == 200:
            return dict(resp.json())
    except Exception:
        return None
    return None


def _attach_xml_digest_signature(root: ET.Element, ref_uri: str) -> str:
    """Anexa bloco XMLDSig estrutural com DigestValue SHA-256 canônico (homologação)."""
    canonical = ET.tostring(root, encoding="utf-8")
    digest_b64 = base64.b64encode(hashlib.sha256(canonical).digest()).decode("ascii")
    sig = ET.SubElement(root, "Signature", {"xmlns": "http://www.w3.org/2000/09/xmldsig#"})
    signed_info = ET.SubElement(sig, "SignedInfo")
    ET.SubElement(
        signed_info,
        "CanonicalizationMethod",
        {"Algorithm": "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"},
    )
    ET.SubElement(signed_info, "SignatureMethod", {"Algorithm": "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"})
    ref = ET.SubElement(signed_info, "Reference", {"URI": f"#{ref_uri}"})
    ET.SubElement(ref, "DigestMethod", {"Algorithm": "http://www.w3.org/2001/04/xmlenc#sha256"})
    ET.SubElement(ref, "DigestValue").text = digest_b64
    return digest_b64


def build_nfse_dps_xml(doc: dict[str, Any]) -> tuple[str, str]:
    ref_id = f"NFS{doc['chave_acesso']}"
    root = ET.Element("NFSe", {"versao": "1.00", "xmlns": "http://www.sped.fazenda.gov.br/nfse"})
    inf = ET.SubElement(root, "infNFSe", {"Id": ref_id})
    ET.SubElement(inf, "nNFSe").text = str(doc["numero"])
    ET.SubElement(inf, "dhProc").text = doc["emitido_em"]
    ET.SubElement(inf, "cLocEmi").text = doc["municipio_ibge"]

    emit = ET.SubElement(inf, "emit")
    ET.SubElement(emit, "CNPJ").text = only_digits(doc["emitente_cnpj"])
    ET.SubElement(emit, "xNome").text = doc["emitente_nome"]

    toma = ET.SubElement(inf, "toma")
    t_doc = only_digits(doc["destinatario_documento"])
    ET.SubElement(toma, "CNPJ" if len(t_doc) == 14 else "CPF").text = t_doc
    ET.SubElement(toma, "xNome").text = doc["destinatario_nome"]

    serv = ET.SubElement(inf, "serv")
    ET.SubElement(serv, "cTribNac").text = doc.get("codigo_servico", "01.07.01")
    ET.SubElement(serv, "xDescServ").text = doc["descricao"]

    vals = ET.SubElement(inf, "valores")
    ET.SubElement(vals, "vServ").text = f"{doc['valor_total']:.2f}"
    ET.SubElement(vals, "vISSQN").text = f"{doc['tributos']['valor_tributo_legado']:.2f}"

    ibscbs = ET.SubElement(vals, "IBSCBS")
    ET.SubElement(ibscbs, "CST").text = doc.get("cst_rtc", "000")
    ET.SubElement(ibscbs, "vBC").text = f"{doc['tributos']['base_calculo']:.2f}"
    ET.SubElement(ibscbs, "pCBS").text = f"{doc['tributos']['aliquota_cbs'] * 100:.2f}"
    ET.SubElement(ibscbs, "vCBS").text = f"{doc['tributos']['valor_cbs']:.2f}"
    ET.SubElement(ibscbs, "pIBS").text = f"{doc['tributos']['aliquota_ibs'] * 100:.2f}"
    ET.SubElement(ibscbs, "vIBS").text = f"{doc['tributos']['valor_ibs']:.2f}"

    digest = _attach_xml_digest_signature(root, ref_id)
    xml_text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    return xml_text, digest


def build_nfce_xml(doc: dict[str, Any]) -> tuple[str, str]:
    ref_id = f"NFe{doc['chave_acesso']}"
    root = ET.Element("NFe", {"xmlns": "http://www.portalfiscal.inf.br/nfe"})
    inf = ET.SubElement(root, "infNFe", {"versao": "4.00", "Id": ref_id})

    ide = ET.SubElement(inf, "ide")
    ET.SubElement(ide, "cUF").text = UF_CODES.get(doc["uf"].upper(), "53")
    ET.SubElement(ide, "mod").text = "65"
    ET.SubElement(ide, "serie").text = str(doc["serie"])
    ET.SubElement(ide, "nNF").text = str(doc["numero"])
    ET.SubElement(ide, "dhEmi").text = doc["emitido_em"]

    emit = ET.SubElement(inf, "emit")
    ET.SubElement(emit, "CNPJ").text = only_digits(doc["emitente_cnpj"])
    ET.SubElement(emit, "xNome").text = doc["emitente_nome"]

    if doc.get("destinatario_documento"):
        dest = ET.SubElement(inf, "dest")
        d_doc = only_digits(doc["destinatario_documento"])
        ET.SubElement(dest, "CNPJ" if len(d_doc) == 14 else "CPF").text = d_doc
        ET.SubElement(dest, "xNome").text = doc.get("destinatario_nome") or "CONSUMIDOR"

    for idx, item in enumerate(doc.get("itens") or [], start=1):
        det = ET.SubElement(inf, "det", {"nItem": str(idx)})
        prod = ET.SubElement(det, "prod")
        ET.SubElement(prod, "cProd").text = str(item.get("codigo") or f"ITEM-{idx:03d}")
        ET.SubElement(prod, "xProd").text = str(item["descricao"])
        ET.SubElement(prod, "NCM").text = only_digits(str(item.get("ncm") or "00000000")).zfill(8)[:8]
        ET.SubElement(prod, "qCom").text = f"{float(item['quantidade']):.3f}"
        ET.SubElement(prod, "vUnCom").text = f"{float(item['valor_unitario']):.2f}"
        ET.SubElement(prod, "vProd").text = f"{float(item['subtotal']):.2f}"

    total = ET.SubElement(inf, "total")
    icms_tot = ET.SubElement(total, "ICMSTot")
    ET.SubElement(icms_tot, "vProd").text = f"{doc['valor_total'] + float(doc.get('desconto') or 0):.2f}"
    ET.SubElement(icms_tot, "vDesc").text = f"{float(doc.get('desconto') or 0):.2f}"
    ET.SubElement(icms_tot, "vNF").text = f"{doc['valor_total']:.2f}"
    ET.SubElement(icms_tot, "vTotTrib").text = f"{doc['tributos']['total_tributos']:.2f}"

    ibscbs = ET.SubElement(total, "IBSCBSTot")
    ET.SubElement(ibscbs, "vCBS").text = f"{doc['tributos']['valor_cbs']:.2f}"
    ET.SubElement(ibscbs, "vIBS").text = f"{doc['tributos']['valor_ibs']:.2f}"
    ET.SubElement(ibscbs, "vIS").text = f"{doc['tributos']['valor_is']:.2f}"

    supl = ET.SubElement(root, "infNFeSupl")
    ET.SubElement(supl, "qrCode").text = (
        f"https://www.nfce.fazenda.gov.br/qrcode?p={doc['chave_acesso']}|2|2|1"
    )

    digest = _attach_xml_digest_signature(root, ref_id)
    xml_text = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    return xml_text, digest


def render_deterministic_qr_svg(payload: str, size: int = 126) -> str:
    """Gera matriz visual QR determinística em SVG puro para visualização offline no Cupom 80mm."""
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    grid = 21
    cell = size // grid
    rects: list[str] = []

    def is_finder(r: int, c: int) -> bool:
        for fr, fc in ((0, 0), (0, grid - 7), (grid - 7, 0)):
            if fr <= r < fr + 7 and fc <= c < fc + 7:
                dr, dc = r - fr, c - fc
                return dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
        return False

    for r in range(grid):
        for c in range(grid):
            on = is_finder(r, c)
            if not on and not (
                (r < 8 and c < 8) or (r < 8 and c >= grid - 8) or (r >= grid - 8 and c < 8)
            ):
                bit_idx = (r * grid + c) % (len(digest) * 8)
                on = bool((digest[bit_idx // 8] >> (bit_idx % 8)) & 1)
            if on:
                rects.append(f'<rect x="{c * cell}" y="{r * cell}" width="{cell}" height="{cell}" fill="#111"/>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 {grid * cell} {grid * cell}" role="img" aria-label="QR Code NFC-e">'
        f'<rect width="100%" height="100%" fill="#fff"/>{"".join(rects)}</svg>'
    )


def render_printable_document_html(doc: dict[str, Any]) -> str:
    esc = html.escape
    trib = doc["tributos"]
    status_badge = (
        '<div style="color:#b91c1c;font-weight:bold;border:2px solid #b91c1c;padding:6px;'
        'text-align:center;margin:8px 0;">DOCUMENTO CANCELADO</div>'
        if doc["status"] == "CANCELADA"
        else ""
    )

    if doc["tipo"] == "NFCE":
        items_html = "".join(
            f"<tr><td>{esc(it['descricao'])}</td>"
            f"<td style='text-align:right'>{it['quantidade']}x</td>"
            f"<td style='text-align:right'>R$ {it['subtotal']:.2f}</td></tr>"
            for it in doc.get("itens") or []
        )
        qr_svg = render_deterministic_qr_svg(doc["chave_acesso"])
        desconto = float(doc.get("desconto") or 0.0)
        valor_pago = float(doc.get("valor_pago") or doc["valor_total"])
        troco = max(0.0, round(valor_pago - float(doc["valor_total"]), 2))
        return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Cupom NFC-e #{doc['numero']}</title>
<style>
  body {{ font-family: 'Courier New', monospace; width: 302px; margin: 16px auto; color: #111; font-size: 12px; }}
  h1 {{ font-size: 14px; text-align: center; margin: 0 0 4px; }}
  .sep {{ border-top: 1px dashed #333; margin: 8px 0; }}
  table {{ width: 100%; border-collapse: collapse; }}
  td {{ padding: 2px 0; vertical-align: top; }}
  .key {{ word-break: break-all; font-size: 10px; text-align: center; }}
  .qr {{ display: flex; justify-content: center; margin: 10px 0; }}
  @media print {{ button {{ display: none; }} }}
</style></head><body>
  <h1>{esc(doc['emitente_nome'])}</h1>
  <div style="text-align:center">CNPJ: {esc(format_doc(doc['emitente_cnpj']))} · UF: {esc(doc['uf'])}</div>
  <div style="text-align:center"><strong>DANFE NFC-e — Cupom Fiscal Eletrônico</strong></div>
  {status_badge}
  <div class="sep"></div>
  <table><thead><tr><th align="left">Item</th><th align="right">Qtd</th><th align="right">Subtotal</th></tr></thead>
  <tbody>{items_html}</tbody></table>
  <div class="sep"></div>
  <div>Desconto: R$ {desconto:.2f}</div>
  <div><strong>TOTAL A PAGAR: R$ {doc['valor_total']:.2f}</strong></div>
  <div>Pagamento ({esc(doc.get('forma_pagamento') or 'PIX')}): R$ {valor_pago:.2f} | Troco: R$ {troco:.2f}</div>
  <div class="sep"></div>
  <div>Tributos RTC ({trib['ano_referencia']} · {esc(trib['regime'])}):</div>
  <div>CBS: R$ {trib['valor_cbs']:.2f} | IBS: R$ {trib['valor_ibs']:.2f} | IS: R$ {trib['valor_is']:.2f}</div>
  <div>Legado (ICMS): R$ {trib['valor_tributo_legado']:.2f} | Carga: {trib['carga_efetiva_pct']:.2f}%</div>
  <div class="sep"></div>
  <div>NFC-e nº {doc['numero']} Série {doc['serie']} · {esc(doc['emitido_em'][:19])}</div>
  <div class="key">Chave: {esc(doc['chave_acesso'])}</div>
  <div class="qr">{qr_svg}</div>
  <div style="text-align:center;margin-top:8px"><button onclick="window.print()">Imprimir Cupom</button></div>
</body></html>"""

    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>DANFSe #{doc['numero']}</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 780px; margin: 24px auto; color: #0f172a; }}
  .box {{ border: 1px solid #cbd5e1; border-radius: 8px; padding: 16px; margin-bottom: 12px; }}
  .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
  h1 {{ margin: 0 0 6px; font-size: 20px; }}
  .mono {{ font-family: monospace; font-size: 12px; word-break: break-all; }}
  @media print {{ button {{ display: none; }} }}
</style></head><body>
  <div class="box">
    <h1>DANFSe — Documento Auxiliar da NFS-e Padrão Nacional</h1>
    <div>Nº <strong>{doc['numero']}</strong> · Série {doc['serie']} · Emissão: {esc(doc['emitido_em'][:19])}</div>
    <div class="mono">Chave de Acesso: {esc(doc['chave_acesso'])}</div>
    <div class="mono">Digest SHA-256: {esc(doc.get('xml_digest') or '-')}</div>
    {status_badge}
  </div>
  <div class="grid">
    <div class="box">
      <strong>Prestador</strong><br>{esc(doc['emitente_nome'])}<br>
      CNPJ: {esc(format_doc(doc['emitente_cnpj']))} · UF: {esc(doc['uf'])}
    </div>
    <div class="box">
      <strong>Tomador</strong><br>{esc(doc['destinatario_nome'])}<br>
      Doc: {esc(format_doc(doc['destinatario_documento']))}
    </div>
  </div>
  <div class="box">
    <strong>Discriminação do Serviço (Código {esc(doc.get('codigo_servico') or '01.07.01')})</strong>
    <p>{esc(doc['descricao'])}</p>
    <div><strong>Valor do Serviço: R$ {doc['valor_total']:.2f}</strong></div>
  </div>
  <div class="box">
    <strong>Detalhamento Reforma Tributária (RTC · {trib['ano_referencia']} · {esc(trib['regime'])})</strong>
    <p>
      CBS ({trib['aliquota_cbs']*100:.2f}%): R$ {trib['valor_cbs']:.2f} ·
      IBS ({trib['aliquota_ibs']*100:.2f}%): R$ {trib['valor_ibs']:.2f} ·
      ISS Legado ({trib['aliquota_tributo_legado']*100:.2f}%): R$ {trib['valor_tributo_legado']:.2f}
    </p>
    <div><strong>Total de Tributos: R$ {trib['total_tributos']:.2f} ({trib['carga_efetiva_pct']:.2f}%)</strong></div>
  </div>
  <button onclick="window.print()">Imprimir / Salvar PDF</button>
</body></html>"""
