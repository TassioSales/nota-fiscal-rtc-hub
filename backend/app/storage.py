"""Persistência SQLite completa: emitentes, clientes, catálogo, documentos fiscais e eventos."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _default_db_path() -> Path:
    return Path(os.getenv("NFE_HUB_DB_PATH", "data/nota_fiscal_rtc.db"))


class DocumentStore:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else _default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS emitentes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    razao_social TEXT NOT NULL,
                    cnpj TEXT NOT NULL UNIQUE,
                    uf TEXT NOT NULL DEFAULT 'DF',
                    municipio_ibge TEXT NOT NULL DEFAULT '5300108',
                    regime TEXT NOT NULL DEFAULT 'regime_regular',
                    inscricao_municipal TEXT DEFAULT '',
                    ambiente TEXT NOT NULL DEFAULT 'homologacao'
                );

                CREATE TABLE IF NOT EXISTS clientes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    documento TEXT NOT NULL UNIQUE,
                    email TEXT DEFAULT '',
                    uf TEXT NOT NULL DEFAULT 'DF'
                );

                CREATE TABLE IF NOT EXISTS catalogo (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tipo TEXT NOT NULL,
                    codigo TEXT NOT NULL UNIQUE,
                    descricao TEXT NOT NULL,
                    ncm_ou_cserv TEXT NOT NULL,
                    valor_unitario REAL NOT NULL,
                    aliquota_is REAL NOT NULL DEFAULT 0.0
                );

                CREATE TABLE IF NOT EXISTS documentos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tipo TEXT NOT NULL,
                    numero INTEGER NOT NULL,
                    serie INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    chave_acesso TEXT NOT NULL UNIQUE,
                    protocolo TEXT NOT NULL,
                    emitido_em TEXT NOT NULL,
                    cancelado_em TEXT,
                    motivo_cancelamento TEXT,
                    uf TEXT NOT NULL,
                    municipio_ibge TEXT NOT NULL,
                    emitente_nome TEXT NOT NULL,
                    emitente_cnpj TEXT NOT NULL,
                    destinatario_nome TEXT NOT NULL,
                    destinatario_documento TEXT NOT NULL,
                    descricao TEXT NOT NULL,
                    codigo_servico TEXT,
                    forma_pagamento TEXT,
                    desconto REAL NOT NULL DEFAULT 0.0,
                    valor_pago REAL NOT NULL DEFAULT 0.0,
                    regime TEXT NOT NULL,
                    ano_referencia INTEGER NOT NULL,
                    valor_total REAL NOT NULL,
                    xml_digest TEXT NOT NULL DEFAULT '',
                    itens_json TEXT NOT NULL,
                    tributos_json TEXT NOT NULL,
                    xml_conteudo TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS eventos_fiscais (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    documento_id INTEGER NOT NULL,
                    tipo_evento TEXT NOT NULL,
                    sequencia INTEGER NOT NULL,
                    descricao TEXT NOT NULL,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (documento_id) REFERENCES documentos(id)
                );
                """
            )

    # --- Emitentes CRUD ---
    def list_emitentes(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            return [dict(r) for r in con.execute("SELECT * FROM emitentes ORDER BY id DESC").fetchall()]

    def create_emitente(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO emitentes (razao_social, cnpj, uf, municipio_ibge, regime, inscricao_municipal, ambiente)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["razao_social"],
                    data["cnpj"],
                    data["uf"].upper(),
                    data["municipio_ibge"],
                    data["regime"],
                    data.get("inscricao_municipal", ""),
                    data.get("ambiente", "homologacao"),
                ),
            )
            row = con.execute("SELECT * FROM emitentes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def delete_emitente(self, item_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM emitentes WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    # --- Clientes CRUD ---
    def list_clientes(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            return [dict(r) for r in con.execute("SELECT * FROM clientes ORDER BY id DESC").fetchall()]

    def create_cliente(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as con:
            cur = con.execute(
                "INSERT INTO clientes (nome, documento, email, uf) VALUES (?, ?, ?, ?)",
                (data["nome"], data["documento"], data.get("email", ""), data["uf"].upper()),
            )
            row = con.execute("SELECT * FROM clientes WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def delete_cliente(self, item_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM clientes WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    # --- Catálogo CRUD ---
    def list_catalogo(self, *, tipo: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as con:
            if tipo:
                rows = con.execute(
                    "SELECT * FROM catalogo WHERE tipo = ? ORDER BY id DESC", (tipo.upper(),)
                ).fetchall()
            else:
                rows = con.execute("SELECT * FROM catalogo ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def create_catalogo_item(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO catalogo (tipo, codigo, descricao, ncm_ou_cserv, valor_unitario, aliquota_is)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    data["tipo"].upper(),
                    data["codigo"],
                    data["descricao"],
                    data["ncm_ou_cserv"],
                    float(data["valor_unitario"]),
                    float(data.get("aliquota_is", 0.0)),
                ),
            )
            row = con.execute("SELECT * FROM catalogo WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def delete_catalogo_item(self, item_id: int) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM catalogo WHERE id = ?", (item_id,))
            return cur.rowcount > 0

    # --- Seed inicial ---
    def seed_defaults(self) -> dict[str, int]:
        added = {"emitentes": 0, "clientes": 0, "catalogo": 0}
        if not self.list_emitentes():
            self.create_emitente(
                {
                    "razao_social": "Sales Data Analytics Ltda",
                    "cnpj": "11.222.333/0001-81",
                    "uf": "DF",
                    "municipio_ibge": "5300108",
                    "regime": "regime_regular",
                    "inscricao_municipal": "0754321000199",
                    "ambiente": "homologacao",
                }
            )
            added["emitentes"] += 1
        if not self.list_clientes():
            self.create_cliente(
                {
                    "nome": "Cliente Corporativo Brasil SA",
                    "documento": "529.982.247-25",
                    "email": "fiscal@cliente.com.br",
                    "uf": "DF",
                }
            )
            added["clientes"] += 1
        if not self.list_catalogo():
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
                self.create_catalogo_item(item)
                added["catalogo"] += 1
        return added

    # --- Documentos & Eventos ---
    def next_number(self, tipo: str, serie: int = 1) -> int:
        with self._connect() as con:
            row = con.execute(
                "SELECT COALESCE(MAX(numero), 0) + 1 FROM documentos WHERE tipo = ? AND serie = ?",
                (tipo, serie),
            ).fetchone()
            return int(row[0]) if row else 1

    def add_event(self, documento_id: int, tipo_evento: str, descricao: str) -> dict[str, Any]:
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as con:
            row = con.execute(
                "SELECT COALESCE(MAX(sequencia), 0) + 1 FROM eventos_fiscais WHERE documento_id = ?",
                (documento_id,),
            ).fetchone()
            seq = int(row[0]) if row else 1
            cur = con.execute(
                """
                INSERT INTO eventos_fiscais (documento_id, tipo_evento, sequencia, descricao, criado_em)
                VALUES (?, ?, ?, ?, ?)
                """,
                (documento_id, tipo_evento, seq, descricao, now_iso),
            )
            ev = con.execute("SELECT * FROM eventos_fiscais WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(ev)

    def list_events(self, documento_id: int) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM eventos_fiscais WHERE documento_id = ? ORDER BY sequencia ASC",
                (documento_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def save(self, doc: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO documentos (
                    tipo, numero, serie, status, chave_acesso, protocolo, emitido_em,
                    uf, municipio_ibge, emitente_nome, emitente_cnpj,
                    destinatario_nome, destinatario_documento, descricao,
                    codigo_servico, forma_pagamento, desconto, valor_pago,
                    regime, ano_referencia, valor_total, xml_digest,
                    itens_json, tributos_json, xml_conteudo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc["tipo"],
                    doc["numero"],
                    doc["serie"],
                    doc["status"],
                    doc["chave_acesso"],
                    doc["protocolo"],
                    doc["emitido_em"],
                    doc["uf"],
                    doc["municipio_ibge"],
                    doc["emitente_nome"],
                    doc["emitente_cnpj"],
                    doc["destinatario_nome"],
                    doc["destinatario_documento"],
                    doc["descricao"],
                    doc.get("codigo_servico"),
                    doc.get("forma_pagamento"),
                    float(doc.get("desconto") or 0.0),
                    float(doc.get("valor_pago") or doc["valor_total"]),
                    doc["regime"],
                    doc["ano_referencia"],
                    doc["valor_total"],
                    doc.get("xml_digest", ""),
                    json.dumps(doc.get("itens") or [], ensure_ascii=False),
                    json.dumps(doc["tributos"], ensure_ascii=False),
                    doc["xml_conteudo"],
                ),
            )
            doc_id = int(cur.lastrowid)
        self.add_event(doc_id, "EMISSAO", f"Autorização {doc['protocolo']} ({doc['tributos']['motor_origem']})")
        return self.get(doc_id)  # type: ignore[return-value]

    def _row_to_dict(self, row: sqlite3.Row, *, include_events: bool = False) -> dict[str, Any]:
        d = dict(row)
        d["itens"] = json.loads(d.pop("itens_json"))
        d["tributos"] = json.loads(d.pop("tributos_json"))
        if include_events:
            d["eventos"] = self.list_events(int(d["id"]))
        return d

    def list_documents(
        self,
        *,
        tipo: str | None = None,
        status: str | None = None,
        q: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if tipo:
            clauses.append("tipo = ?")
            params.append(tipo.upper())
        if status:
            clauses.append("status = ?")
            params.append(status.upper())
        if q:
            like = f"%{q.strip()}%"
            clauses.append("(destinatario_nome LIKE ? OR chave_acesso LIKE ? OR CAST(numero AS TEXT) LIKE ?)")
            params.extend([like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as con:
            rows = con.execute(
                f"SELECT * FROM documentos {where} ORDER BY id DESC LIMIT 200", params
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get(self, doc_id: int) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM documentos WHERE id = ?", (doc_id,)).fetchone()
        return self._row_to_dict(row, include_events=True) if row else None

    def cancel(self, doc_id: int, motivo: str) -> dict[str, Any] | None:
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as con:
            con.execute(
                "UPDATE documentos SET status = 'CANCELADA', cancelado_em = ?, motivo_cancelamento = ? WHERE id = ?",
                (now_iso, motivo, doc_id),
            )
        self.add_event(doc_id, "CANCELAMENTO", motivo)
        return self.get(doc_id)

    def analytics_summary(self) -> dict[str, Any]:
        docs = self.list_documents()
        ativas = [d for d in docs if d["status"] == "AUTORIZADA"]
        total_faturado = round(sum(d["valor_total"] for d in ativas), 2)
        total_cbs = round(sum(d["tributos"]["valor_cbs"] for d in ativas), 2)
        total_ibs = round(sum(d["tributos"]["valor_ibs"] for d in ativas), 2)
        total_is = round(sum(d["tributos"]["valor_is"] for d in ativas), 2)
        total_legado = round(sum(d["tributos"]["valor_tributo_legado"] for d in ativas), 2)
        total_tributos = round(total_cbs + total_ibs + total_is + total_legado, 2)
        return {
            "total_documentos": len(docs),
            "autorizadas": len(ativas),
            "canceladas": len(docs) - len(ativas),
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
