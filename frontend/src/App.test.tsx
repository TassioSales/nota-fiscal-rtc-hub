import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const mockHealth = {
  status: "ok",
  version: "0.3.0",
  database_backend: "postgresql",
  receita_federal_rtc: {
    regime_regular_conectado: false,
    simples_nacional_conectado: false,
    danfse_service_conectado: false,
    modo: "simulador-local-deterministico",
  },
};

const mockSummary = {
  total_documentos: 2,
  autorizadas: 1,
  contingencia: 1,
  canceladas: 0,
  qtd_nfse: 1,
  qtd_nfce: 1,
  total_faturado: 4595,
  total_cbs: 40.8,
  total_ibs: 4.53,
  total_is: 1.0,
  total_legado: 235.26,
  total_tributos: 281.59,
  carga_media_pct: 6.13,
};

const mockAnalyticsComplete = {
  filtros_aplicados: { tipo: null, regime: null, status: null, ano_referencia: null },
  kpis: {
    total_documentos: 2,
    autorizadas: 1,
    contingencia: 1,
    canceladas: 0,
    taxa_cancelamento_pct: 0,
    faturamento_bruto: 4600,
    total_descontos: 5,
    faturamento_liquido: 4595,
    ticket_medio: 2297.5,
    total_cbs: 40.8,
    total_ibs: 4.53,
    total_is: 1.0,
    total_legado: 235.26,
    total_tributos: 281.59,
    carga_efetiva_pct: 6.13,
  },
  serie_diaria: [
    { data: "2026-12-29", qtd: 2, faturamento: 4595, tributos: 281.59, cbs: 40.8, ibs: 4.53, legado: 235.26 },
  ],
  por_tipo: [
    { tipo: "NFSE", qtd: 1, faturamento: 4500, tributos: 270, participacao_pct: 97.93 },
    { tipo: "NFCE", qtd: 1, faturamento: 95, tributos: 11.59, participacao_pct: 2.07 },
  ],
  por_regime: [
    { regime: "regime_regular", qtd: 1, faturamento: 4500, tributos: 270, carga_pct: 6.0 },
  ],
  por_pagamento: [
    { forma: "FATURADO_NFSE", qtd: 1, faturamento: 4500, participacao_pct: 97.93 },
    { forma: "PIX", qtd: 1, faturamento: 95, participacao_pct: 2.07 },
  ],
  por_uf: [{ uf: "DF", qtd: 2, faturamento: 4595 }],
  top_clientes: [
    { nome: "Empresa Tomadora SA", documento: "529.982.247-25", qtd: 1, faturamento: 4500, ticket_medio: 4500 },
  ],
  top_itens: [
    { descricao: "Consultoria BI", tipo: "SERVICO", qtd: 1, faturamento: 4500 },
    { descricao: "Café Especial 500g", tipo: "PRODUTO", qtd: 2, faturamento: 85 },
  ],
  projecao_rtc: [
    {
      ano: 2026,
      base_faturamento: 4595,
      regular_total: 275.7,
      regular_carga_pct: 6.0,
      regular_cbs: 41.36,
      regular_ibs: 4.6,
      simples_total: 153.93,
      simples_carga_pct: 3.35,
      diferenca_reais: 121.77,
    },
    {
      ano: 2033,
      base_faturamento: 4595,
      regular_total: 1217.68,
      regular_carga_pct: 26.5,
      regular_cbs: 404.36,
      regular_ibs: 813.32,
      simples_total: 564.04,
      simples_carga_pct: 12.28,
      diferenca_reais: 653.64,
    },
  ],
  saude_operacional: {
    contingencia_pendente: 1,
    webhooks_ativos: 1,
    entregas_sucesso: 2,
    entregas_total: 2,
    taxa_sucesso_webhook_pct: 100,
    certificado_status: "VALIDO",
    certificado_dias_restantes: 365,
    database_backend: "postgresql",
  },
};

const mockDoc = {
  id: 1,
  tipo: "NFSE",
  numero: 1,
  serie: 1,
  status: "AUTORIZADA",
  modo_emissao: "NORMAL",
  chave_acesso: "53261211222333000181900010000000011123456789",
  protocolo: "NFSE202612290001",
  emitido_em: "2026-12-29T14:00:00+00:00",
  uf: "DF",
  emitente_nome: "Sales Data Analytics Ltda",
  emitente_cnpj: "11.222.333/0001-81",
  destinatario_nome: "Empresa Tomadora SA",
  destinatario_documento: "529.982.247-25",
  descricao: "Consultoria BI",
  valor_total: 4500,
  regime: "regime_regular",
  ano_referencia: 2026,
  tributos: {
    regime: "regime_regular",
    ano_referencia: 2026,
    base_calculo: 4500,
    aliquota_cbs: 0.009,
    valor_cbs: 40.5,
    aliquota_ibs: 0.001,
    valor_ibs: 4.5,
    aliquota_is: 0,
    valor_is: 0,
    aliquota_tributo_legado: 0.05,
    valor_tributo_legado: 225,
    total_tributos: 270,
    carga_efetiva_pct: 6.0,
    motor_origem: "simulador-local-rtc",
  },
  itens: [],
};

describe("Nota Fiscal & Cupom RTC Hub UI v0.3", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/api/health")) {
          return new Response(JSON.stringify(mockHealth), { status: 200 });
        }
        if (url.includes("/api/analytics/completo")) {
          return new Response(JSON.stringify(mockAnalyticsComplete), { status: 200 });
        }
        if (url.includes("/api/analytics/resumo")) {
          return new Response(JSON.stringify(mockSummary), { status: 200 });
        }
        if (url.includes("/api/documentos/contingencia/transmitir")) {
          return new Response(JSON.stringify({ transmitidos: 1, documentos: [mockDoc] }), { status: 200 });
        }
        if (url.includes("/api/documentos") && (!init || init.method !== "POST")) {
          return new Response(JSON.stringify([mockDoc]), { status: 200 });
        }
        if (url.includes("/api/nfse/emitir")) {
          return new Response(JSON.stringify(mockDoc), { status: 201 });
        }
        if (url.includes("/api/rtc/simular")) {
          return new Response(
            JSON.stringify({
              calculo: mockDoc.tributos,
              comparativo: { regime_regular: mockDoc.tributos, simples_nacional: mockDoc.tributos },
              curva_transicao: [mockDoc.tributos],
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify([]), { status: 200 });
      }),
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("renders dashboard with PostgreSQL badge and opens dedicated Analytics & BI page", async () => {
    render(<App />);
    expect(screen.getByText("Nota Fiscal & Cupom RTC Hub")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Banco: POSTGRESQL")).toBeInTheDocument());

    fireEvent.click(screen.getByText("Análises & BI"));
    await waitFor(() => expect(screen.getByText("Empresa Tomadora SA")).toBeInTheDocument());
    expect(screen.getByText("Central de Análises Fiscais & BI (RTC)")).toBeInTheDocument();
    expect(screen.getByText("Composição Tributária Empilhada (CBS × IBS × IS × Legado)")).toBeInTheDocument();
    expect(screen.getByText("Projeção Reforma Tributária (2026–2033) sobre o Faturamento Real Emitido")).toBeInTheDocument();
    expect(screen.getByText("Café Especial 500g")).toBeInTheDocument();
    expect(screen.getAllByText("2033").length).toBeGreaterThanOrEqual(2);
  });

  it("emits an NFS-e and displays DANFSe and XML actions", async () => {
    render(<App />);
    fireEvent.click(screen.getByText("Emitir NFS-e"));
    fireEvent.click(screen.getByText("Emitir NFS-e + Gerar XML & DANFSe"));

    await waitFor(() => expect(screen.getByText(/NFS-e nº 1 autorizada!/)).toBeInTheDocument());
    expect(screen.getByText("Abrir DANFSe")).toBeInTheDocument();
    expect(screen.getByText("Baixar XML Assinado")).toBeInTheDocument();
  });

  it("displays Webhooks & A1 integrations and transmits contingencies", async () => {
    render(<App />);
    await waitFor(() => expect(screen.getByText("1 em contingência")).toBeInTheDocument());

    fireEvent.click(screen.getByText(/Documentos/));
    fireEvent.click(screen.getByText(/Transmitir 1 Contingência/));
    await waitFor(() => expect(screen.getByText(/1 documento\(s\) em contingência transmitido/)).toBeInTheDocument());

    fireEvent.click(screen.getByText("Webhooks & A1"));
    expect(screen.getByText("Webhooks Assinados (HMAC-SHA256)")).toBeInTheDocument();
    expect(screen.getByText(/Cofre de Certificado Digital A1/)).toBeInTheDocument();
  });

  it("simulates Reforma Tributária transition table", async () => {
    render(<App />);
    fireEvent.click(screen.getByText("Simulador RTC"));
    fireEvent.click(screen.getByText("Simular Transição"));

    await waitFor(() => expect(screen.getByText("2026")).toBeInTheDocument());
  });
});
