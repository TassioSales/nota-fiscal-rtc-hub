import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const mockSummary = {
  total_documentos: 1,
  autorizadas: 1,
  canceladas: 0,
  qtd_nfse: 1,
  qtd_nfce: 0,
  total_faturado: 4500,
  total_cbs: 40.5,
  total_ibs: 4.5,
  total_is: 0,
  total_legado: 225,
  total_tributos: 270,
  carga_media_pct: 6.0,
};

const mockDoc = {
  id: 1,
  tipo: "NFSE",
  numero: 1,
  serie: 1,
  status: "AUTORIZADA",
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

describe("Nota Fiscal & Cupom RTC Hub UI", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/api/analytics/resumo")) {
          return new Response(JSON.stringify(mockSummary), { status: 200 });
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

  it("renders dashboard KPIs and navigates between tabs", async () => {
    render(<App />);
    expect(screen.getByText("Nota Fiscal & Cupom RTC Hub")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("6.00%")).toBeInTheDocument());

    fireEvent.click(screen.getByText("PDV Cupom NFC-e"));
    expect(screen.getByText(/PDV — Cupom Fiscal Eletrônico/)).toBeInTheDocument();

    fireEvent.click(screen.getByText(/Documentos/));
    expect(screen.getByText("Empresa Tomadora SA")).toBeInTheDocument();
  });

  it("emits an NFS-e and displays DANFSe and XML actions", async () => {
    render(<App />);
    fireEvent.click(screen.getByText("Emitir NFS-e"));
    fireEvent.click(screen.getByText("Emitir NFS-e + Gerar XML & DANFSe"));

    await waitFor(() =>
      expect(screen.getByText(/NFS-e nº 1 autorizada!/)).toBeInTheDocument(),
    );
    expect(screen.getByText("Abrir DANFSe")).toBeInTheDocument();
    expect(screen.getByText("Baixar XML Assinado")).toBeInTheDocument();
  });

  it("simulates Reforma Tributária transition table", async () => {
    render(<App />);
    fireEvent.click(screen.getByText("Simulador RTC"));
    fireEvent.click(screen.getByText("Simular Transição"));

    await waitFor(() => expect(screen.getByText("2026")).toBeInTheDocument());
  });
});
