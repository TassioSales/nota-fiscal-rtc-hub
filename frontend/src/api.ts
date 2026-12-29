export type Regime = "regime_regular" | "simples_nacional";
export type FormaPagamento = "PIX" | "CREDITO" | "DEBITO" | "DINHEIRO";

export interface TaxBreakdown {
  regime: Regime;
  ano_referencia: number;
  base_calculo: number;
  aliquota_cbs: number;
  valor_cbs: number;
  aliquota_ibs: number;
  valor_ibs: number;
  aliquota_is: number;
  valor_is: number;
  aliquota_tributo_legado: number;
  valor_tributo_legado: number;
  total_tributos: number;
  carga_efetiva_pct: number;
  motor_origem: string;
}

export interface ItemCupom {
  codigo: string;
  descricao: string;
  ncm: string;
  quantidade: number;
  valor_unitario: number;
  aliquota_is: number;
  subtotal?: number;
}

export interface FiscalDocument {
  id: number;
  tipo: "NFSE" | "NFCE";
  numero: number;
  serie: number;
  status: "AUTORIZADA" | "CANCELADA";
  chave_acesso: string;
  protocolo: string;
  emitido_em: string;
  uf: string;
  emitente_nome: string;
  emitente_cnpj: string;
  destinatario_nome: string;
  destinatario_documento: string;
  descricao: string;
  valor_total: number;
  forma_pagamento?: string | null;
  regime: Regime;
  ano_referencia: number;
  tributos: TaxBreakdown;
  itens: ItemCupom[];
}

export interface AnalyticsSummary {
  total_documentos: number;
  autorizadas: number;
  canceladas: number;
  qtd_nfse: number;
  qtd_nfce: number;
  total_faturado: number;
  total_cbs: number;
  total_ibs: number;
  total_is: number;
  total_legado: number;
  total_tributos: number;
  carga_media_pct: number;
}

export interface SimulationResponse {
  calculo: TaxBreakdown;
  comparativo: {
    regime_regular: TaxBreakdown;
    simples_nacional: TaxBreakdown;
  };
  curva_transicao: TaxBreakdown[];
}

const API_BASE = import.meta.env.VITE_API_URL ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new Error(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail));
  }
  return (await res.json()) as T;
}

export const api = {
  listDocuments: (tipo?: string) =>
    request<FiscalDocument[]>(`/api/documentos${tipo ? `?tipo=${encodeURIComponent(tipo)}` : ""}`),
  getSummary: () => request<AnalyticsSummary>("/api/analytics/resumo"),
  emitirNFSe: (payload: Record<string, unknown>) =>
    request<FiscalDocument>("/api/nfse/emitir", { method: "POST", body: JSON.stringify(payload) }),
  emitirNFCe: (payload: Record<string, unknown>) =>
    request<FiscalDocument>("/api/nfce/emitir", { method: "POST", body: JSON.stringify(payload) }),
  cancelarDocumento: (id: number, motivo: string) =>
    request<FiscalDocument>(`/api/documentos/${id}/cancelar`, {
      method: "POST",
      body: JSON.stringify({ motivo }),
    }),
  simularRTC: (payload: Record<string, unknown>) =>
    request<SimulationResponse>("/api/rtc/simular", { method: "POST", body: JSON.stringify(payload) }),
  danfeUrl: (id: number) => `${API_BASE}/api/documentos/${id}/danfe`,
  xmlUrl: (id: number) => `${API_BASE}/api/documentos/${id}/xml`,
};
