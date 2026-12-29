"""Segurança: hash de senhas PBKDF2, JWT HMAC-SHA256 multi-tenant, assinatura HMAC de webhooks e cofre A1."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Any


def _jwt_secret() -> bytes:
    return os.getenv("NFE_HUB_JWT_SECRET", "dev-nota-fiscal-rtc-hub-secret-change-in-prod").encode("utf-8")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    pad = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + pad)


def hash_password(password: str, *, salt: str | None = None) -> str:
    used_salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), used_salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${used_salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected_hex = parts
    candidate = hash_password(password, salt=salt).split("$")[2]
    return hmac.compare_digest(candidate, expected_hex)


def create_access_token(
    *,
    email: str,
    tenant_id: str,
    nome: str,
    role: str = "admin",
    expires_hours: int = 24,
) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    exp = int((datetime.now(UTC) + timedelta(hours=expires_hours)).timestamp())
    payload = {
        "sub": email,
        "tenant_id": tenant_id,
        "nome": nome,
        "role": role,
        "exp": exp,
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(_jwt_secret(), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def verify_access_token(token: str) -> dict[str, Any] | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        h_b64, p_b64, sig_b64 = parts
        signing_input = f"{h_b64}.{p_b64}".encode("ascii")
        expected_sig = hmac.new(_jwt_secret(), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url_decode(sig_b64), expected_sig):
            return None
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(datetime.now(UTC).timestamp()):
            return None
        return dict(payload)
    except Exception:
        return None


def sign_webhook_payload(secret: str, payload_bytes: bytes) -> str:
    mac = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


def inspect_certificate_a1(
    *,
    arquivo_nome: str,
    conteudo_base64: str,
    validade_ate: str,
) -> dict[str, Any]:
    """Valida envelope base64 de certificado A1 (.pfx/.p12) e gera metadados seguros sem expor chave privada."""
    try:
        raw = base64.b64decode(conteudo_base64.encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError("Conteúdo do certificado A1 deve estar em Base64 válido.") from exc
    if not raw:
        raise ValueError("Arquivo de certificado A1 vazio.")

    try:
        exp_date = date.fromisoformat(validade_ate[:10])
    except ValueError as exc:
        raise ValueError("Data de validade deve seguir o formato YYYY-MM-DD.") from exc

    dias = (exp_date - datetime.now(UTC).date()).days
    if dias < 0:
        status_validade = "VENCIDO"
    elif dias <= 30:
        status_validade = "EXPIRANDO"
    else:
        status_validade = "VALIDO"

    fingerprint = hashlib.sha256(raw).hexdigest()
    return {
        "arquivo_nome": arquivo_nome,
        "sha256_fingerprint": fingerprint,
        "tamanho_bytes": len(raw),
        "validade_ate": exp_date.isoformat(),
        "status_validade": status_validade,
        "dias_restantes": dias,
    }
