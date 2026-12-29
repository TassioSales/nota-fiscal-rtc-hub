# Nota Fiscal & Cupom RTC Hub

Sistema **Full-Stack completo e testado em 3 camadas** (**FastAPI + SQLite + React 18 + TypeScript + Vite + Nginx + Docker Compose**) para **emissão de Nota Fiscal de Serviço (NFS-e Padrão Nacional)** e **Cupom Fiscal Eletrônico (NFC-e Modelo 65)** com motor tributário da **Reforma Tributária (CBS, IBS e Imposto Seletivo · 2026–2033)** e adaptador HTTP pronto para os repositórios oficiais open-source da **Receita Federal** ([`ReceitaFederal/calculadora-rtc-regime-regular`](https://github.com/ReceitaFederal/calculadora-rtc-regime-regular), [`calculadora-rtc-simples-nacional`](https://github.com/ReceitaFederal/calculadora-rtc-simples-nacional) e [`calculadora-rtc-gerador-danfse`](https://github.com/ReceitaFederal/calculadora-rtc-gerador-danfse)).

```mermaid
flowchart LR
    UI["Frontend React + TS (6 Módulos + Vitest)"] -->|"Proxy /api"| API["Backend FastAPI (Pytest + Cov >= 85%)"]
    API --> CRUD["Cadastros (Emitentes / Clientes / Catálogo)"]
    API --> RTC["Motor RTC (CBS / IBS / IS · 2026-2033)"]
    RTC -. opcional .-> RFB["Containers Oficiais ReceitaFederal/calculadora-rtc-*"]
    API --> DOCS["XML Assinado (SHA-256) + DANFSe A4 + Cupom 80mm QR SVG"]
    API --> EXP["Eventos (CC-e / Cancelamento) + Livro CSV + Lote XML (.zip)"]
```

## Módulos Entregues

1. **Dashboard Fiscal & Exportação Contábil:** KPIs em tempo real (Faturamento, CBS, IBS, IS, Legado, Carga Média), botão *Carregar Dados Demo*, exportação de **Livro Fiscal CSV** e download de **Lote XML (.zip)** para o contador.
2. **Emissor NFS-e (Padrão Nacional):** seleção rápida do catálogo de serviços, validação de CPF/CNPJ, chave 44 dígitos (módulo 11), XML DPS com `<IBSCBS>` + `<Signature>` (Digest SHA-256) e **DANFSe A4** imprimível.
3. **PDV Cupom Fiscal (NFC-e Modelo 65):** adição rápida de produtos do catálogo, NCM, Imposto Seletivo (`IS`), desconto, troco automático, pagamento (PIX/Crédito/Débito/Dinheiro), XML NFC-e e **Cupom Térmico 80mm com QR Code SVG**.
4. **Documentos & Trilha de Eventos:** busca por número/chave/destinatário, filtros por tipo e status, emissão de **Carta de Correção (CC-e)** e **Cancelamento** (justificativa ≥ 15 caracteres) com histórico sequencial de eventos.
5. **Cadastros Mestres (CRUD):** gestão persistida em SQLite de Emitentes, Clientes e Catálogo de Produtos/Serviços.
6. **Simulador Reforma Tributária (2026–2033):** comparativo **Regime Regular × Simples Nacional** e curva anual completa.

## Testes & Qualidade (GitHub Actions CI)

| Camada | Ferramentas | O que valida |
| :--- | :--- | :--- |
| **Backend** | `ruff` + `pytest` + `pytest-cov` | CPF/CNPJ, chave 44 dígitos mod-11, RTC 2026–2033, mock HTTP `ReceitaFederal`, CRUD, NFS-e, NFC-e, CC-e, cancelamento, CSV, ZIP e **cobertura ≥ 85%** |
| **Frontend** | `Vitest` + `Testing Library` + `tsc` + `vite build` | Renderização do Dashboard, navegação, emissão NFS-e, simulador RTC, tipagem estrita e build de produção |
| **E2E & Infra** | `uvicorn` live + `httpx` + `docker compose config` | Fluxo HTTP completo contra servidor real + validação de sintaxe do `docker-compose.yml` |

## Como rodar

```bash
docker compose up --build
# App completo (Nginx + proxy /api): http://localhost:5173
# Swagger API: http://localhost:8000/docs
```

## Licença

MIT — Tássio Sales
