"""Persistência dual SQLite + PostgreSQL via SQLAlchemy 2.0 Core com isolamento multi-tenant e motor BI."""

from __future__ import annotations

import json
import os
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    Engine,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    and_,
    create_engine,
    delete,
    desc,
    func,
    insert,
    or_,
    select,
    update,
)

from app.fiscal import RTC_TRANSITION_RATES, calculate_rtc_taxes

metadata = MetaData()

usuarios_tbl = Table(
    "usuarios",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, index=True),
    Column("nome", String(160), nullable=False),
    Column("email", String(160), nullable=False, unique=True),
    Column("senha_hash", String(256), nullable=False),
    Column("role", String(32), nullable=False, default="admin"),
    Column("criado_em", String(64), nullable=False),
)

emitentes_tbl = Table(
    "emitentes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, default="default", index=True),
    Column("razao_social", String(200), nullable=False),
    Column("cnpj", String(32), nullable=False),
    Column("uf", String(4), nullable=False, default="DF"),
    Column("municipio_ibge", String(16), nullable=False, default="5300108"),
    Column("regime", String(32), nullable=False, default="regime_regular"),
    Column("inscricao_municipal", String(64), nullable=False, default=""),
    Column("ambiente", String(32), nullable=False, default="homologacao"),
    UniqueConstraint("tenant_id", "cnpj", name="uq_emitentes_tenant_cnpj"),
)

clientes_tbl = Table(
    "clientes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, default="default", index=True),
    Column("nome", String(200), nullable=False),
    Column("documento", String(32), nullable=False),
    Column("email", String(160), nullable=False, default=""),
    Column("uf", String(4), nullable=False, default="DF"),
    UniqueConstraint("tenant_id", "documento", name="uq_clientes_tenant_doc"),
)

catalogo_tbl = Table(
    "catalogo",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, default="default", index=True),
    Column("tipo", String(16), nullable=False),
    Column("codigo", String(64), nullable=False),
    Column("descricao", String(255), nullable=False),
    Column("ncm_ou_cserv", String(32), nullable=False),
    Column("valor_unitario", Float, nullable=False),
    Column("aliquota_is", Float, nullable=False, default=0.0),
    UniqueConstraint("tenant_id", "codigo", name="uq_catalogo_tenant_codigo"),
)

documentos_tbl = Table(
    "documentos",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, default="default", index=True),
    Column("idempotency_key", String(128), nullable=True),
    Column("tipo", String(16), nullable=False, index=True),
    Column("numero", Integer, nullable=False),
    Column("serie", Integer, nullable=False),
    Column("status", String(24), nullable=False, index=True),
    Column("modo_emissao", String(24), nullable=False, default="NORMAL"),
    Column("chave_acesso", String(64), nullable=False, unique=True),
    Column("protocolo", String(64), nullable=False),
    Column("emitido_em", String(64), nullable=False, index=True),
    Column("cancelado_em", String(64), nullable=True),
    Column("motivo_cancelamento", Text, nullable=True),
    Column("uf", String(4), nullable=False),
    Column("municipio_ibge", String(16), nullable=False),
    Column("emitente_nome", String(200), nullable=False),
    Column("emitente_cnpj", String(32), nullable=False),
    Column("destinatario_nome", String(200), nullable=False),
    Column("destinatario_documento", String(32), nullable=False),
    Column("descricao", Text, nullable=False),
    Column("codigo_servico", String(32), nullable=True),
    Column("forma_pagamento", String(32), nullable=True),
    Column("desconto", Float, nullable=False, default=0.0),
    Column("valor_pago", Float, nullable=False, default=0.0),
    Column("regime", String(32), nullable=False),
    Column("ano_referencia", Integer, nullable=False),
    Column("valor_total", Float, nullable=False),
    Column("xml_digest", String(128), nullable=False, default=""),
    Column("itens_json", Text, nullable=False),
    Column("tributos_json", Text, nullable=False),
    Column("xml_conteudo", Text, nullable=False),
)

eventos_tbl = Table(
    "eventos_fiscais",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("documento_id", Integer, ForeignKey("documentos.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("tipo_evento", String(32), nullable=False),
    Column("sequencia", Integer, nullable=False),
    Column("descricao", Text, nullable=False),
    Column("criado_em", String(64), nullable=False),
)

webhooks_tbl = Table(
    "webhooks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, default="default", index=True),
    Column("url", String(500), nullable=False),
    Column("secret", String(128), nullable=False),
    Column("eventos_csv", String(255), nullable=False),
    Column("ativo", Boolean, nullable=False, default=True),
    Column("criado_em", String(64), nullable=False),
)

webhook_entregas_tbl = Table(
    "webhook_entregas",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("webhook_id", Integer, ForeignKey("webhooks.id", ondelete="CASCADE"), nullable=False),
    Column("tenant_id", String(64), nullable=False, default="default", index=True),
    Column("evento", String(48), nullable=False),
    Column("documento_id", Integer, nullable=False),
    Column("status_http", Integer, nullable=False),
    Column("sucesso", Boolean, nullable=False),
    Column("assinatura", String(128), nullable=False),
    Column("erro", Text, nullable=False, default=""),
    Column("criado_em", String(64), nullable=False),
)

certificados_tbl = Table(
    "certificados",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, default="default", index=True),
    Column("apelido", String(160), nullable=False),
    Column("cnpj", String(32), nullable=False),
    Column("arquivo_nome", String(200), nullable=False),
    Column("sha256_fingerprint", String(128), nullable=False),
    Column("tamanho_bytes", Integer, nullable=False),
    Column("validade_ate", String(32), nullable=False),
    Column("status_validade", String(24), nullable=False),
    Column("dias_restantes", Integer, nullable=False),
    Column("criado_em", String(64), nullable=False),
)

_ENGINE_CACHE: dict[str, Engine] = {}


def resolve_database_url(db_url_or_path: Path | str | None = None) -> str:
    if db_url_or_path is not None:
        raw = str(db_url_or_path)
        if "://" in raw:
            return _normalize_pg_url(raw)
        path = Path(raw)
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path.as_posix()}"

    env_url = os.getenv("DATABASE_URL", "").strip()
    if env_url:
        return _normalize_pg_url(env_url)

    path = Path(os.getenv("NFE_HUB_DB_PATH", "data/nota_fiscal_rtc.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path.as_posix()}"


def _normalize_pg_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _get_engine(url: str) -> Engine:
    eng = _ENGINE_CACHE.get(url)
    if eng is None:
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        eng = create_engine(url, **kwargs)
        metadata.create_all(eng)
        _ENGINE_CACHE[url] = eng
    return eng


class DocumentStore:
    def __init__(self, db_url_or_path: Path | str | None = None) -> None:
        self.database_url = resolve_database_url(db_url_or_path)
        self.engine = _get_engine(self.database_url)

    @property
    def backend_name(self) -> str:
        return "postgresql" if self.database_url.startswith("postgresql") else "sqlite"

    # --- Usuários / Auth ---
    def create_user(self, *, tenant_id: str, nome: str, email: str, senha_hash: str) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(usuarios_tbl)
                .values(
                    tenant_id=tenant_id,
                    nome=nome,
                    email=email.lower().strip(),
                    senha_hash=senha_hash,
                    role="admin",
                    criado_em=now_iso,
                )
                .returning(usuarios_tbl)
            )
            row = dict(res.mappings().one())
        row.pop("senha_hash", None)
        return row

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(usuarios_tbl).where(usuarios_tbl.c.email == email.lower().strip())
            ).mappings().first()
        return dict(row) if row else None

    # --- Emitentes CRUD ---
    def list_emitentes(self, *, tenant_id: str = "default") -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(emitentes_tbl)
                .where(emitentes_tbl.c.tenant_id == tenant_id)
                .order_by(desc(emitentes_tbl.c.id))
            ).mappings().all()
        return [dict(r) for r in rows]

    def create_emitente(self, data: dict[str, Any], *, tenant_id: str = "default") -> dict[str, Any]:
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(emitentes_tbl)
                .values(
                    tenant_id=tenant_id,
                    razao_social=data["razao_social"],
                    cnpj=data["cnpj"],
                    uf=data["uf"].upper(),
                    municipio_ibge=data["municipio_ibge"],
                    regime=data["regime"],
                    inscricao_municipal=data.get("inscricao_municipal", ""),
                    ambiente=data.get("ambiente", "homologacao"),
                )
                .returning(emitentes_tbl)
            )
            return dict(res.mappings().one())

    def delete_emitente(self, item_id: int, *, tenant_id: str = "default") -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(emitentes_tbl).where(
                    and_(emitentes_tbl.c.id == item_id, emitentes_tbl.c.tenant_id == tenant_id)
                )
            )
            return res.rowcount > 0

    # --- Clientes CRUD ---
    def list_clientes(self, *, tenant_id: str = "default") -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(clientes_tbl)
                .where(clientes_tbl.c.tenant_id == tenant_id)
                .order_by(desc(clientes_tbl.c.id))
            ).mappings().all()
        return [dict(r) for r in rows]

    def create_cliente(self, data: dict[str, Any], *, tenant_id: str = "default") -> dict[str, Any]:
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(clientes_tbl)
                .values(
                    tenant_id=tenant_id,
                    nome=data["nome"],
                    documento=data["documento"],
                    email=data.get("email", ""),
                    uf=data["uf"].upper(),
                )
                .returning(clientes_tbl)
            )
            return dict(res.mappings().one())

    def delete_cliente(self, item_id: int, *, tenant_id: str = "default") -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(clientes_tbl).where(
                    and_(clientes_tbl.c.id == item_id, clientes_tbl.c.tenant_id == tenant_id)
                )
            )
            return res.rowcount > 0

    # --- Catálogo CRUD ---
    def list_catalogo(self, *, tipo: str | None = None, tenant_id: str = "default") -> list[dict[str, Any]]:
        stmt = select(catalogo_tbl).where(catalogo_tbl.c.tenant_id == tenant_id)
        if tipo:
            stmt = stmt.where(catalogo_tbl.c.tipo == tipo.upper())
        stmt = stmt.order_by(desc(catalogo_tbl.c.id))
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [dict(r) for r in rows]

    def create_catalogo_item(self, data: dict[str, Any], *, tenant_id: str = "default") -> dict[str, Any]:
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(catalogo_tbl)
                .values(
                    tenant_id=tenant_id,
                    tipo=data["tipo"].upper(),
                    codigo=data["codigo"],
                    descricao=data["descricao"],
                    ncm_ou_cserv=data["ncm_ou_cserv"],
                    valor_unitario=float(data["valor_unitario"]),
                    aliquota_is=float(data.get("aliquota_is", 0.0)),
                )
                .returning(catalogo_tbl)
            )
            return dict(res.mappings().one())

    def delete_catalogo_item(self, item_id: int, *, tenant_id: str = "default") -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(catalogo_tbl).where(
                    and_(catalogo_tbl.c.id == item_id, catalogo_tbl.c.tenant_id == tenant_id)
                )
            )
            return res.rowcount > 0

    # --- Seed inicial ---
    def seed_defaults(self, *, tenant_id: str = "default") -> dict[str, int]:
        added = {"emitentes": 0, "clientes": 0, "catalogo": 0}
        if not self.list_emitentes(tenant_id=tenant_id):
            self.create_emitente(
                {
                    "razao_social": "Sales Data Analytics Ltda",
                    "cnpj": "11.222.333/0001-81",
                    "uf": "DF",
                    "municipio_ibge": "5300108",
                    "regime": "regime_regular",
                    "inscricao_municipal": "0754321000199",
                    "ambiente": "homologacao",
                },
                tenant_id=tenant_id,
            )
            added["emitentes"] += 1
        if not self.list_clientes(tenant_id=tenant_id):
            self.create_cliente(
                {
                    "nome": "Cliente Corporativo Brasil SA",
                    "documento": "529.982.247-25",
                    "email": "fiscal@cliente.com.br",
                    "uf": "DF",
                },
                tenant_id=tenant_id,
            )
            added["clientes"] += 1
        if not self.list_catalogo(tenant_id=tenant_id):
            defaults = [
                {
                    "tipo": "SERVICO",
                    "codigo": "SRV-BI-01",
                    "descricao": "Consultoria em Engenharia de Dados, SQL e Power BI",
                    "ncm_ou_cserv": "01.07.01",
                    "valor_unitario": 4500.0,
                    "aliquota_is": 0.0,
                },
                {
                    "tipo": "PRODUTO",
                    "codigo": "CAF-500",
                    "descricao": "Café Especial Cerrado 500g",
                    "ncm_ou_cserv": "09012100",
                    "valor_unitario": 42.5,
                    "aliquota_is": 0.0,
                },
                {
                    "tipo": "PRODUTO",
                    "codigo": "BEB-2L",
                    "descricao": "Refrigerante 2L (Incidência IS)",
                    "ncm_ou_cserv": "22021000",
                    "valor_unitario": 11.9,
                    "aliquota_is": 0.10,
                },
            ]
            for item in defaults:
                self.create_catalogo_item(item, tenant_id=tenant_id)
                added["catalogo"] += 1
        return added

    # --- Webhooks & Entregas ---
    def list_webhooks(self, *, tenant_id: str = "default") -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(webhooks_tbl)
                .where(webhooks_tbl.c.tenant_id == tenant_id)
                .order_by(desc(webhooks_tbl.c.id))
            ).mappings().all()
        result = []
        for r in rows:
            d = dict(r)
            d["eventos"] = [e for e in d.pop("eventos_csv", "").split(",") if e]
            d["secret_preview"] = d["secret"][:4] + "****" if d.get("secret") else ""
            result.append(d)
        return result

    def create_webhook(
        self, *, url: str, secret: str, eventos: list[str], tenant_id: str = "default"
    ) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        eventos_csv = ",".join(sorted({e.upper() for e in eventos}))
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(webhooks_tbl)
                .values(
                    tenant_id=tenant_id,
                    url=url.strip(),
                    secret=secret,
                    eventos_csv=eventos_csv,
                    ativo=True,
                    criado_em=now_iso,
                )
                .returning(webhooks_tbl)
            )
            d = dict(res.mappings().one())
        d["eventos"] = [e for e in d.pop("eventos_csv", "").split(",") if e]
        d["secret_preview"] = d["secret"][:4] + "****"
        return d

    def delete_webhook(self, webhook_id: int, *, tenant_id: str = "default") -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(webhooks_tbl).where(
                    and_(webhooks_tbl.c.id == webhook_id, webhooks_tbl.c.tenant_id == tenant_id)
                )
            )
            return res.rowcount > 0

    def record_webhook_delivery(
        self,
        *,
        webhook_id: int,
        tenant_id: str,
        evento: str,
        documento_id: int,
        status_http: int,
        sucesso: bool,
        assinatura: str,
        erro: str = "",
    ) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(webhook_entregas_tbl)
                .values(
                    webhook_id=webhook_id,
                    tenant_id=tenant_id,
                    evento=evento,
                    documento_id=documento_id,
                    status_http=status_http,
                    sucesso=sucesso,
                    assinatura=assinatura,
                    erro=erro,
                    criado_em=now_iso,
                )
                .returning(webhook_entregas_tbl)
            )
            return dict(res.mappings().one())

    def list_webhook_deliveries(self, *, tenant_id: str = "default", limit: int = 50) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(webhook_entregas_tbl)
                .where(webhook_entregas_tbl.c.tenant_id == tenant_id)
                .order_by(desc(webhook_entregas_tbl.c.id))
                .limit(limit)
            ).mappings().all()
        return [dict(r) for r in rows]

    # --- Certificados A1 ---
    def list_certificados(self, *, tenant_id: str = "default") -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(certificados_tbl)
                .where(certificados_tbl.c.tenant_id == tenant_id)
                .order_by(desc(certificados_tbl.c.id))
            ).mappings().all()
        return [dict(r) for r in rows]

    def create_certificado(self, data: dict[str, Any], *, tenant_id: str = "default") -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(certificados_tbl)
                .values(
                    tenant_id=tenant_id,
                    apelido=data["apelido"],
                    cnpj=data["cnpj"],
                    arquivo_nome=data["arquivo_nome"],
                    sha256_fingerprint=data["sha256_fingerprint"],
                    tamanho_bytes=int(data["tamanho_bytes"]),
                    validade_ate=data["validade_ate"],
                    status_validade=data["status_validade"],
                    dias_restantes=int(data["dias_restantes"]),
                    criado_em=now_iso,
                )
                .returning(certificados_tbl)
            )
            return dict(res.mappings().one())

    def delete_certificado(self, cert_id: int, *, tenant_id: str = "default") -> bool:
        with self.engine.begin() as conn:
            res = conn.execute(
                delete(certificados_tbl).where(
                    and_(certificados_tbl.c.id == cert_id, certificados_tbl.c.tenant_id == tenant_id)
                )
            )
            return res.rowcount > 0

    # --- Documentos & Eventos ---
    def find_by_idempotency_key(self, idempotency_key: str, *, tenant_id: str = "default") -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(documentos_tbl).where(
                    and_(
                        documentos_tbl.c.tenant_id == tenant_id,
                        documentos_tbl.c.idempotency_key == idempotency_key,
                    )
                )
            ).mappings().first()
        return self._row_to_dict(dict(row), include_events=True) if row else None

    def next_number(self, tipo: str, serie: int = 1, *, tenant_id: str = "default") -> int:
        with self.engine.connect() as conn:
            val = conn.execute(
                select(func.coalesce(func.max(documentos_tbl.c.numero), 0) + 1).where(
                    and_(
                        documentos_tbl.c.tenant_id == tenant_id,
                        documentos_tbl.c.tipo == tipo,
                        documentos_tbl.c.serie == serie,
                    )
                )
            ).scalar_one()
        return int(val)

    def add_event(self, documento_id: int, tipo_evento: str, descricao: str) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        with self.engine.begin() as conn:
            seq = int(
                conn.execute(
                    select(func.coalesce(func.max(eventos_tbl.c.sequencia), 0) + 1).where(
                        eventos_tbl.c.documento_id == documento_id
                    )
                ).scalar_one()
            )
            res = conn.execute(
                insert(eventos_tbl)
                .values(
                    documento_id=documento_id,
                    tipo_evento=tipo_evento,
                    sequencia=seq,
                    descricao=descricao,
                    criado_em=now_iso,
                )
                .returning(eventos_tbl)
            )
            return dict(res.mappings().one())

    def list_events(self, documento_id: int) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(eventos_tbl)
                .where(eventos_tbl.c.documento_id == documento_id)
                .order_by(eventos_tbl.c.sequencia.asc())
            ).mappings().all()
        return [dict(r) for r in rows]

    def save(self, doc: dict[str, Any], *, tenant_id: str = "default") -> dict[str, Any]:
        with self.engine.begin() as conn:
            res = conn.execute(
                insert(documentos_tbl)
                .values(
                    tenant_id=tenant_id,
                    idempotency_key=doc.get("idempotency_key"),
                    tipo=doc["tipo"],
                    numero=doc["numero"],
                    serie=doc["serie"],
                    status=doc["status"],
                    modo_emissao=doc.get("modo_emissao", "NORMAL"),
                    chave_acesso=doc["chave_acesso"],
                    protocolo=doc["protocolo"],
                    emitido_em=doc["emitido_em"],
                    uf=doc["uf"],
                    municipio_ibge=doc["municipio_ibge"],
                    emitente_nome=doc["emitente_nome"],
                    emitente_cnpj=doc["emitente_cnpj"],
                    destinatario_nome=doc["destinatario_nome"],
                    destinatario_documento=doc["destinatario_documento"],
                    descricao=doc["descricao"],
                    codigo_servico=doc.get("codigo_servico"),
                    forma_pagamento=doc.get("forma_pagamento"),
                    desconto=float(doc.get("desconto") or 0.0),
                    valor_pago=float(doc.get("valor_pago") or doc["valor_total"]),
                    regime=doc["regime"],
                    ano_referencia=doc["ano_referencia"],
                    valor_total=doc["valor_total"],
                    xml_digest=doc.get("xml_digest", ""),
                    itens_json=json.dumps(doc.get("itens") or [], ensure_ascii=False),
                    tributos_json=json.dumps(doc["tributos"], ensure_ascii=False),
                    xml_conteudo=doc["xml_conteudo"],
                )
                .returning(documentos_tbl.c.id)
            )
            doc_id = int(res.scalar_one())

        ev_tipo = "EMISSAO_CONTINGENCIA" if doc["status"] == "CONTINGENCIA" else "EMISSAO"
        ev_desc = (
            f"Emitido em contingência offline {doc['protocolo']} — aguardando transmissão"
            if doc["status"] == "CONTINGENCIA"
            else f"Autorização {doc['protocolo']} ({doc['tributos']['motor_origem']})"
        )
        self.add_event(doc_id, ev_tipo, ev_desc)
        saved = self.get(doc_id, tenant_id=tenant_id)
        assert saved is not None
        return saved

    def _row_to_dict(self, row: dict[str, Any], *, include_events: bool = False) -> dict[str, Any]:
        d = dict(row)
        d["itens"] = json.loads(d.pop("itens_json"))
        d["tributos"] = json.loads(d.pop("tributos_json"))
        if include_events:
            d["eventos"] = self.list_events(int(d["id"]))
        return d

    def list_documents(
        self,
        *,
        tenant_id: str = "default",
        tipo: str | None = None,
        status: str | None = None,
        regime: str | None = None,
        ano_referencia: int | None = None,
        q: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        stmt = select(documentos_tbl).where(documentos_tbl.c.tenant_id == tenant_id)
        if tipo:
            stmt = stmt.where(documentos_tbl.c.tipo == tipo.upper())
        if status:
            stmt = stmt.where(documentos_tbl.c.status == status.upper())
        if regime:
            stmt = stmt.where(documentos_tbl.c.regime == regime)
        if ano_referencia is not None:
            stmt = stmt.where(documentos_tbl.c.ano_referencia == ano_referencia)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    documentos_tbl.c.destinatario_nome.ilike(like),
                    documentos_tbl.c.chave_acesso.ilike(like),
                    documentos_tbl.c.protocolo.ilike(like),
                )
            )
        stmt = stmt.order_by(desc(documentos_tbl.c.id)).limit(limit)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._row_to_dict(dict(r)) for r in rows]

    def get(self, doc_id: int, *, tenant_id: str = "default") -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(documentos_tbl).where(
                    and_(documentos_tbl.c.id == doc_id, documentos_tbl.c.tenant_id == tenant_id)
                )
            ).mappings().first()
        return self._row_to_dict(dict(row), include_events=True) if row else None

    def cancel(self, doc_id: int, motivo: str, *, tenant_id: str = "default") -> dict[str, Any] | None:
        now_iso = datetime.now(UTC).isoformat()
        with self.engine.begin() as conn:
            conn.execute(
                update(documentos_tbl)
                .where(and_(documentos_tbl.c.id == doc_id, documentos_tbl.c.tenant_id == tenant_id))
                .values(status="CANCELADA", cancelado_em=now_iso, motivo_cancelamento=motivo)
            )
        self.add_event(doc_id, "CANCELAMENTO", motivo)
        return self.get(doc_id, tenant_id=tenant_id)

    def transmit_contingencies(self, *, tenant_id: str = "default") -> list[dict[str, Any]]:
        pending = self.list_documents(tenant_id=tenant_id, status="CONTINGENCIA")
        transmitted: list[dict[str, Any]] = []
        now = datetime.now(UTC)
        for doc in pending:
            new_protocolo = f"SYNC{now.strftime('%Y%m%d%H%M%S')}{doc['numero']:04d}"
            with self.engine.begin() as conn:
                conn.execute(
                    update(documentos_tbl)
                    .where(and_(documentos_tbl.c.id == doc["id"], documentos_tbl.c.tenant_id == tenant_id))
                    .values(status="AUTORIZADA", protocolo=new_protocolo)
                )
            self.add_event(
                int(doc["id"]),
                "CONTINGENCIA_TRANSMITIDA",
                f"Lote transmitido à SEFAZ/Prefeitura — protocolo {new_protocolo}",
            )
            updated = self.get(int(doc["id"]), tenant_id=tenant_id)
            if updated:
                transmitted.append(updated)
        return transmitted

    # --- Analytics Resumo (v0.2 compat) ---
    def analytics_summary(self, *, tenant_id: str = "default") -> dict[str, Any]:
        docs = self.list_documents(tenant_id=tenant_id)
        ativas = [d for d in docs if d["status"] in ("AUTORIZADA", "CONTINGENCIA")]
        autorizadas = [d for d in docs if d["status"] == "AUTORIZADA"]
        contingencia = [d for d in docs if d["status"] == "CONTINGENCIA"]
        canceladas = [d for d in docs if d["status"] == "CANCELADA"]
        total_faturado = round(sum(d["valor_total"] for d in ativas), 2)
        total_cbs = round(sum(d["tributos"]["valor_cbs"] for d in ativas), 2)
        total_ibs = round(sum(d["tributos"]["valor_ibs"] for d in ativas), 2)
        total_is = round(sum(d["tributos"]["valor_is"] for d in ativas), 2)
        total_legado = round(sum(d["tributos"]["valor_tributo_legado"] for d in ativas), 2)
        total_tributos = round(total_cbs + total_ibs + total_is + total_legado, 2)
        return {
            "total_documentos": len(docs),
            "autorizadas": len(autorizadas),
            "contingencia": len(contingencia),
            "canceladas": len(canceladas),
            "qtd_nfse": sum(1 for d in ativas if d["tipo"] == "NFSE"),
            "qtd_nfce": sum(1 for d in ativas if d["tipo"] == "NFCE"),
            "total_faturado": total_faturado,
            "total_cbs": total_cbs,
            "total_ibs": total_ibs,
            "total_is": total_is,
            "total_legado": total_legado,
            "total_tributos": total_tributos,
            "carga_media_pct": round((total_tributos / total_faturado) * 100.0, 2) if total_faturado else 0.0,
        }

    # --- Analytics Completo (BI Page v0.3) ---
    def analytics_complete(
        self,
        *,
        tenant_id: str = "default",
        tipo: str | None = None,
        regime: str | None = None,
        status: str | None = None,
        ano_referencia: int | None = None,
    ) -> dict[str, Any]:
        docs = self.list_documents(
            tenant_id=tenant_id,
            tipo=tipo,
            regime=regime,
            status=status,
            ano_referencia=ano_referencia,
            limit=2000,
        )
        validas = [d for d in docs if d["status"] != "CANCELADA"] if not status else docs
        autorizadas = [d for d in docs if d["status"] == "AUTORIZADA"]
        contingencia = [d for d in docs if d["status"] == "CONTINGENCIA"]
        canceladas = [d for d in docs if d["status"] == "CANCELADA"]

        faturamento_liquido = round(sum(float(d["valor_total"]) for d in validas), 2)
        total_descontos = round(sum(float(d.get("desconto") or 0.0) for d in validas), 2)
        faturamento_bruto = round(faturamento_liquido + total_descontos, 2)
        ticket_medio = round(faturamento_liquido / len(validas), 2) if validas else 0.0
        taxa_cancelamento = round((len(canceladas) / len(docs)) * 100.0, 2) if docs else 0.0

        total_cbs = round(sum(float(d["tributos"]["valor_cbs"]) for d in validas), 2)
        total_ibs = round(sum(float(d["tributos"]["valor_ibs"]) for d in validas), 2)
        total_is = round(sum(float(d["tributos"]["valor_is"]) for d in validas), 2)
        total_legado = round(sum(float(d["tributos"]["valor_tributo_legado"]) for d in validas), 2)
        total_tributos = round(total_cbs + total_ibs + total_is + total_legado, 2)
        carga_efetiva = round((total_tributos / faturamento_liquido) * 100.0, 2) if faturamento_liquido else 0.0

        # Série diária
        daily_acc: dict[str, dict[str, Any]] = {}
        for d in validas:
            day = str(d["emitido_em"])[:10]
            bucket = daily_acc.setdefault(
                day, {"data": day, "qtd": 0, "faturamento": 0.0, "tributos": 0.0, "cbs": 0.0, "ibs": 0.0, "legado": 0.0}
            )
            t = d["tributos"]
            bucket["qtd"] += 1
            bucket["faturamento"] = round(bucket["faturamento"] + float(d["valor_total"]), 2)
            bucket["tributos"] = round(bucket["tributos"] + float(t["total_tributos"]), 2)
            bucket["cbs"] = round(bucket["cbs"] + float(t["valor_cbs"]), 2)
            bucket["ibs"] = round(bucket["ibs"] + float(t["valor_ibs"]), 2)
            bucket["legado"] = round(bucket["legado"] + float(t["valor_tributo_legado"]), 2)
        serie_diaria = [daily_acc[k] for k in sorted(daily_acc)]

        # Por Tipo (NFS-e vs NFC-e)
        tipo_acc: dict[str, dict[str, Any]] = {
            "NFSE": {"tipo": "NFSE", "qtd": 0, "faturamento": 0.0, "tributos": 0.0, "participacao_pct": 0.0},
            "NFCE": {"tipo": "NFCE", "qtd": 0, "faturamento": 0.0, "tributos": 0.0, "participacao_pct": 0.0},
        }
        for d in validas:
            entry = tipo_acc.setdefault(
                d["tipo"], {"tipo": d["tipo"], "qtd": 0, "faturamento": 0.0, "tributos": 0.0, "participacao_pct": 0.0}
            )
            entry["qtd"] += 1
            entry["faturamento"] = round(entry["faturamento"] + float(d["valor_total"]), 2)
            entry["tributos"] = round(entry["tributos"] + float(d["tributos"]["total_tributos"]), 2)
        for entry in tipo_acc.values():
            entry["participacao_pct"] = (
                round((entry["faturamento"] / faturamento_liquido) * 100.0, 2) if faturamento_liquido else 0.0
            )
        por_tipo = list(tipo_acc.values())

        # Por Regime
        regime_acc: dict[str, dict[str, Any]] = {}
        for d in validas:
            reg = d["regime"]
            entry = regime_acc.setdefault(
                reg, {"regime": reg, "qtd": 0, "faturamento": 0.0, "tributos": 0.0, "carga_pct": 0.0}
            )
            entry["qtd"] += 1
            entry["faturamento"] = round(entry["faturamento"] + float(d["valor_total"]), 2)
            entry["tributos"] = round(entry["tributos"] + float(d["tributos"]["total_tributos"]), 2)
        for entry in regime_acc.values():
            entry["carga_pct"] = (
                round((entry["tributos"] / entry["faturamento"]) * 100.0, 2) if entry["faturamento"] else 0.0
            )
        por_regime = list(regime_acc.values())

        # Por Forma de Pagamento
        pag_acc: dict[str, dict[str, Any]] = {}
        for d in validas:
            forma = d.get("forma_pagamento") or "FATURADO_NFSE"
            entry = pag_acc.setdefault(
                forma, {"forma": forma, "qtd": 0, "faturamento": 0.0, "participacao_pct": 0.0}
            )
            entry["qtd"] += 1
            entry["faturamento"] = round(entry["faturamento"] + float(d["valor_total"]), 2)
        for entry in pag_acc.values():
            entry["participacao_pct"] = (
                round((entry["faturamento"] / faturamento_liquido) * 100.0, 2) if faturamento_liquido else 0.0
            )
        por_pagamento = sorted(pag_acc.values(), key=lambda x: x["faturamento"], reverse=True)

        # Top Clientes
        cli_acc: dict[tuple[str, str], dict[str, Any]] = {}
        for d in validas:
            key = (d["destinatario_nome"], d.get("destinatario_documento") or "")
            entry = cli_acc.setdefault(
                key,
                {"nome": key[0], "documento": key[1], "qtd": 0, "faturamento": 0.0, "ticket_medio": 0.0},
            )
            entry["qtd"] += 1
            entry["faturamento"] = round(entry["faturamento"] + float(d["valor_total"]), 2)
        for entry in cli_acc.values():
            entry["ticket_medio"] = round(entry["faturamento"] / entry["qtd"], 2) if entry["qtd"] else 0.0
        top_clientes = sorted(cli_acc.values(), key=lambda x: x["faturamento"], reverse=True)[:10]

        # Top Itens (Produtos NFC-e + Serviços NFS-e)
        item_acc: dict[tuple[str, str], dict[str, Any]] = {}
        for d in validas:
            if d["tipo"] == "NFCE" and d.get("itens"):
                for it in d["itens"]:
                    k = (str(it["descricao"]), "PRODUTO")
                    e = item_acc.setdefault(k, {"descricao": k[0], "tipo": "PRODUTO", "qtd": 0.0, "faturamento": 0.0})
                    e["qtd"] = round(e["qtd"] + float(it["quantidade"]), 3)
                    e["faturamento"] = round(e["faturamento"] + float(it["subtotal"]), 2)
            else:
                k = (str(d["descricao"]), "SERVICO")
                e = item_acc.setdefault(k, {"descricao": k[0], "tipo": "SERVICO", "qtd": 0.0, "faturamento": 0.0})
                e["qtd"] = round(e["qtd"] + 1.0, 3)
                e["faturamento"] = round(e["faturamento"] + float(d["valor_total"]), 2)
        top_itens = sorted(item_acc.values(), key=lambda x: x["faturamento"], reverse=True)[:10]

        # Projeção Reforma Tributária 2026-2033 sobre o faturamento real emitido
        base_proj = faturamento_liquido if faturamento_liquido > 0 else 0.0
        projecao_rtc: list[dict[str, Any]] = []
        for ano in sorted(RTC_TRANSITION_RATES):
            if base_proj > 0:
                reg_t = asdict(calculate_rtc_taxes(base_proj, regime="regime_regular", ano_referencia=ano))
                sim_t = asdict(calculate_rtc_taxes(base_proj, regime="simples_nacional", ano_referencia=ano))
            else:
                reg_t = {
                    "valor_cbs": 0.0,
                    "valor_ibs": 0.0,
                    "valor_tributo_legado": 0.0,
                    "total_tributos": 0.0,
                    "carga_efetiva_pct": 0.0,
                }
                sim_t = dict(reg_t)
            projecao_rtc.append(
                {
                    "ano": ano,
                    "base_faturamento": base_proj,
                    "regular_total": reg_t["total_tributos"],
                    "regular_carga_pct": reg_t["carga_efetiva_pct"],
                    "regular_cbs": reg_t["valor_cbs"],
                    "regular_ibs": reg_t["valor_ibs"],
                    "simples_total": sim_t["total_tributos"],
                    "simples_carga_pct": sim_t["carga_efetiva_pct"],
                    "diferenca_reais": round(reg_t["total_tributos"] - sim_t["total_tributos"], 2),
                }
            )

        # Saúde Operacional
        webhooks = self.list_webhooks(tenant_id=tenant_id)
        entregas = self.list_webhook_deliveries(tenant_id=tenant_id, limit=200)
        entregas_ok = sum(1 for e in entregas if e["sucesso"])
        certs = self.list_certificados(tenant_id=tenant_id)
        cert_top = certs[0] if certs else None

        # UF distribution
        uf_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"uf": "", "qtd": 0, "faturamento": 0.0})
        for d in validas:
            uf = d["uf"]
            uf_acc[uf]["uf"] = uf
            uf_acc[uf]["qtd"] += 1
            uf_acc[uf]["faturamento"] = round(uf_acc[uf]["faturamento"] + float(d["valor_total"]), 2)
        por_uf = sorted(uf_acc.values(), key=lambda x: x["faturamento"], reverse=True)

        return {
            "filtros_aplicados": {
                "tipo": tipo,
                "regime": regime,
                "status": status,
                "ano_referencia": ano_referencia,
            },
            "kpis": {
                "total_documentos": len(docs),
                "autorizadas": len(autorizadas),
                "contingencia": len(contingencia),
                "canceladas": len(canceladas),
                "taxa_cancelamento_pct": taxa_cancelamento,
                "faturamento_bruto": faturamento_bruto,
                "total_descontos": total_descontos,
                "faturamento_liquido": faturamento_liquido,
                "ticket_medio": ticket_medio,
                "total_cbs": total_cbs,
                "total_ibs": total_ibs,
                "total_is": total_is,
                "total_legado": total_legado,
                "total_tributos": total_tributos,
                "carga_efetiva_pct": carga_efetiva,
            },
            "serie_diaria": serie_diaria,
            "por_tipo": por_tipo,
            "por_regime": por_regime,
            "por_pagamento": por_pagamento,
            "por_uf": por_uf,
            "top_clientes": top_clientes,
            "top_itens": top_itens,
            "projecao_rtc": projecao_rtc,
            "saude_operacional": {
                "contingencia_pendente": len(contingencia),
                "webhooks_ativos": sum(1 for w in webhooks if w["ativo"]),
                "entregas_sucesso": entregas_ok,
                "entregas_total": len(entregas),
                "taxa_sucesso_webhook_pct": round((entregas_ok / len(entregas)) * 100.0, 2) if entregas else 100.0,
                "certificado_status": cert_top["status_validade"] if cert_top else "NAO_CONFIGURADO",
                "certificado_dias_restantes": cert_top["dias_restantes"] if cert_top else None,
                "database_backend": self.backend_name,
            },
        }
