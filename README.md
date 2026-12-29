# Nota Fiscal & Cupom RTC Hub

Sistema **Full-Stack** (**FastAPI + SQLite + React 18 + TypeScript + Vite**) para **emissão e simulação de Nota Fiscal de Serviço (NFS-e Padrão Nacional)** e **Cupom Fiscal Eletrônico (NFC-e Modelo 65)** com motor tributário da **Reforma Tributária (CBS, IBS e Imposto Seletivo · 2026–2033)** e adaptador pronto para os repositórios oficiais open-source da **Receita Federal** ([`ReceitaFederal/calculadora-rtc-regime-regular`](https://github.com/ReceitaFederal/calculadora-rtc-regime-regular), [`calculadora-rtc-simples-nacional`](https://github.com/ReceitaFederal/calculadora-rtc-simples-nacional) e [`calculadora-rtc-gerador-danfse`](https://github.com/ReceitaFederal/calculadora-rtc-gerador-danfse)).

```mermaid
flowchart LR
    UI["Frontend React + TypeScript (NFS-e / PDV NFC-e / Simulador RTC)"] --> API["Backend FastAPI"]
    API --> VAL["Validador CPF/CNPJ + Chave 44 dígitos (Mod 11)"]
    API --> RTC["Motor Reforma Tributária (CBS / IBS / IS)"]
    RTC -. opcional .-> RFB["Containers Oficiais ReceitaFederal/calculadora-rtc-*"]
    API --> XML["Gerador XML DPS/NFS-e & NFC-e + DANFSe / Cupom 80mm"]
    API --> DB["SQLite Fiscal Store"]
```

## Funcionalidades

- **Emissão de NFS-e (Padrão Nacional):** validação real de CPF/CNPJ, chave de acesso 44 dígitos (módulo 11 SEFAZ), geração de XML DPS com grupo `<IBSCBS>` e visualização imprimível **DANFSe**.
- **Emissão de Cupom Fiscal (NFC-e Modelo 65 — PDV):** carrinho multi-item com NCM e Imposto Seletivo (`IS`), geração de XML NFC-e com `<IBSCBSTot>` + QR Code e impressão em formato **Cupom Térmico 80mm**.
- **Simulador da Reforma Tributária (2026–2033):** comparativo **Regime Regular × Simples Nacional** e curva completa de transição de alíquotas CBS/IBS/Legado.
- **Gestão e Auditoria:** listagem de notas, download de XML, cancelamento com justificativa mínima de 15 caracteres (padrão SEFAZ) e KPIs consolidados.

## Como rodar

### Com Docker Compose
```bash
docker compose up --build
# Frontend: http://localhost:5173
# Backend Swagger: http://localhost:8000/docs
```

### Localmente
```bash
# Backend
cd backend && pip install -e ".[dev]" && uvicorn app.main:app --reload

# Frontend
cd frontend && npm install && npm run dev
```

## Aviso Legal

Projeto voltado a desenvolvimento, homologação, simulação tributária e estudos de integração com o ecossistema open-source da Receita Federal. Emissão em produção exige certificado digital ICP-Brasil (A1/A3) e credenciamento na SEFAZ / Portal Nacional NFS-e.

## Licença

MIT — Tássio Sales
