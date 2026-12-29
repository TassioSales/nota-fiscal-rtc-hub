"""Persistência SQLite para notas fiscais (NFS-e) e cupons fiscais (NFC-e)."""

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
            con.execute(
                """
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
                    regime TEXT NOT NULL,
                    ano_referencia INTEGER NOT NULL,
                    valor_total REAL NOT NULL,
                    itens_json TEXT NOT NULL,
                    tributos_json TEXT NOT NULL,
                    xml_conteudo TEXT NOT NULL
                )
                """
            )

    def next_number(self, tipo: str, serie: int = 1) -> int:
        with self._connect() as con:
            row = con.execute(
                "SELECT COALESCE(MAX(numero), 0) + 1 FROM documentos WHERE tipo = ? AND serie = ?",
                (tipo, serie),
            ).fetchone()
            return int(row[0]) if row else 1

    def save(self, doc: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO documentos (
                    tipo, numero, serie, status, chave_acesso, protocolo, emitido_em,
                    uf, municipio_ibge, emitente_nome, emitente_cnpj,
                    destinatario_nome, destinatario_documento, descricao,
                    codigo_servico, forma_pagamento, regime, ano_referencia,
                    valor_total, itens_json, tributos_json, xml_conteudo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    doc["regime"],
                    doc["ano_referencia"],
                    doc["valor_total"],
                    json.dumps(doc.get("itens") or [], ensure_ascii=False),
                    json.dumps(doc["tributos"], ensure_ascii=False),
                    doc["xml_conteudo"],
                ),
            )
            doc_id = int(cur.lastrowid)
        return self.get(doc_id)  # type: ignore[return-value]

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["itens"] = json.loads(d.pop("itens_json"))
        d["tributos"] = json.loads(d.pop("tributos_json"))
        return d

    def list_documents(self, *, tipo: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if tipo:
            clauses.append("tipo = ?")
            params.append(tipo.upper())
        if status:
            clauses.append("status = ?")
            params.append(status.upper())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as con:
            rows = con.execute(
                f"SELECT * FROM documentos {where} ORDER BY id DESC LIMIT 200", params
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get(self, doc_id: int) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM documentos WHERE id = ?", (doc_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def cancel(self, doc_id: int, motivo: str) -> dict[str, Any] | None:
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as con:
            con.execute(
                "UPDATE documentos SET status = 'CANCELADA', cancelado_em = ?, motivo_cancelamento = ? WHERE id = ?",
                (now_iso, motivo, doc_id),
            )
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
