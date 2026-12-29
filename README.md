# Nota Fiscal & Cupom RTC Hub (`v0.3`)

Sistema **Web Full-Stack** completo para emissão de **NFS-e (Padrão Nacional)** e **PDV Cupom Fiscal (NFC-e Modelo 65)** preparado para a **Reforma Tributária (CBS, IBS e Imposto Seletivo — 2026 a 2033)**, com página dedicada de **Análises & BI**, suporte dual **PostgreSQL (produção) + SQLite (desenvolvimento)**, autenticação **JWT multi-tenant**, **contingência offline**, **webhooks HMAC-SHA256** e **cofre de certificado digital A1**.

---

## Arquitetura Web & Banco de Dados

| Camada | Tecnologia | Papel em Produção |
| :--- | :--- | :--- |
| **Frontend Web (SPA)** | React 19 + TypeScript + Vite + Nginx | Emissão web (desktop/PDV), Página Completa de Análises & BI, Simulador RTC e visualização DANFSe / Cupom 80mm. |
| **Backend API** | FastAPI + Pydantic v2 + SQLAlchemy 2.0 | API REST stateless com `Idempotency-Key`, JWT multi-tenant, XML SHA-256, contingência offline e webhooks assinados. |
| **Banco de Dados** | **PostgreSQL 16** (produção) / **SQLite** (dev) | Mesma camada SQLAlchemy Core via `DATABASE_URL` (`postgresql+psycopg://...` no Docker/Nuvem ou SQLite local zero-config). |
| **Motor RTC (Opcional)** | `ReceitaFederal/calculadora-rtc-*` | Conector HTTP nativo para as calculadoras oficiais da Receita Federal (`RTC_REGULAR_URL` / `RTC_SIMPLES_URL`), com fallback determinístico embutido. |

---

## Funcionalidades (`v0.3`)

- **Central de Análises Fiscais & BI (página dedicada `/analytics`):**
  - Filtros combináveis por **Tipo** (NFS-e/NFC-e), **Regime** (Regular/Simples), **Status** e **Ano-Base**.
  - 6 KPIs executivos: Faturamento Líquido/Bruto/Descontos, Ticket Médio, Carga Tributária Efetiva, Total CBS+IBS+IS, Taxa de Cancelamento e Saúde Operacional (DB, Certificado A1, Contingência e Webhooks).
  - Gráficos interativos em SVG/CSS: Evolução Diária (Faturamento × Tributos), Composição Tributária Empilhada, Mix por Tipo e Meios de Pagamento (PIX/Crédito/Débito/Dinheiro/Faturado) e **Projeção 2026–2033 calculada sobre o faturamento real emitido**.
  - Rankings de **Top Clientes/Tomadores** e **Top Produtos/Serviços**, além de exportação **JSON BI** e **Livro Fiscal CSV**.
- **Emissão NFS-e & PDV Cupom NFC-e:** validação real de CPF/CNPJ, chave de acesso 44 dígitos (Módulo 11), XML Padrão Nacional + tags `IBSCBS` + `DigestValue` SHA-256, QR Code SVG offline no cupom 80mm e proteção anti-duplicidade via header `Idempotency-Key`.
- **Contingência Offline & Transmissão em Lote:** emissão com `contingencia: true` quando SEFAZ/Prefeitura estiver fora e sincronização em lote (`POST /api/documentos/contingencia/transmitir`).
- **Eventos Fiscais:** Carta de Correção Eletrônica (`CC-e`) e Cancelamento com trilha de auditoria sequencial.
- **Integrações & Segurança:** Login/Registro **JWT multi-tenant** (workspaces isolados), **Webhooks assinados (`X-RTC-Signature: sha256=...`)** com log de entregas e **Cofre de Certificado Digital A1** (fingerprint SHA-256 e alerta de vencimento sem expor chave privada).

---

## Como rodar via Web (Docker Compose + PostgreSQL 16)

```bash
docker compose up --build
```

- **Aplicação Web:** `http://localhost:5173`
- **API & Swagger Docs:** `http://localhost:8000/docs`
- **PostgreSQL 16:** `localhost:5432` (banco `nota_fiscal_rtc`)

### Desenvolvimento local (SQLite zero-config)

```bash
# Backend
cd backend
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend
npm install
npm run dev
```

---

## Qualidade & CI (GitHub Actions)

Cada commit executa automaticamente 4 jobs independentes:
1. **Backend SQLite:** `ruff check` + `pytest --cov=app --cov-fail-under=85`
2. **Backend PostgreSQL 16:** suíte `pytest` completa contra container PostgreSQL 16 real
3. **Frontend:** `vitest run` + `tsc --noEmit` + `vite build`
4. **Live Full-Stack E2E:** sobe `uvicorn` real, valida JWT, A1, idempotência, contingência, BI completo, CSV/ZIP e `docker compose config`
