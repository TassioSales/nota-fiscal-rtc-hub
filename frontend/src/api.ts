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

export interface FiscalEvent {
  id: number;
  documento_id: number;
  tipo_evento: string;
  sequencia: number;
  descricao: string;
  criado_em: string;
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
  desconto?: number;
  valor_pago?: number;
  forma_pagamento?: string | null;
  regime: Regime;
  ano_referencia: number;
  xml_digest?: string;
  tributos: TaxBreakdown;
  itens: ItemCupom[];
  eventos?: FiscalEvent[];
}

export interface Emitente {
  id: number;
  razao_social: string;
  cnpj: string;
  uf: string;
  municipio_ibge: string;
  regime: Regime;
  inscricao_municipal: string;
  ambiente: string;
}

export interface Cliente {
  id: number;
  nome: string;
  documento: string;
  email: string;
  uf: string;
}

export interface CatalogoItem {
  id: number;
  tipo: "PRODUTO" | "SERVICO";
  codigo: string;
  descricao: string;
  ncm_ou_cserv: string;
  valor_unitario: number;
  aliquota_is: number;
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
  seed: () => request<Record<string, number>>("/api/seed", { method: "POST" }),
  listEmitentes: () => request<Emitente[]>("/api/emitentes"),
  createEmitente: (payload: Record<string, unknown>) =>
    request<Emitente>("/api/emitentes", { method: "POST", body: JSON.stringify(payload) }),
  deleteEmitente: (id: number) => request<{ deleted: boolean }>(`/api/emitentes/${id}`, { method: "DELETE" }),
  listClientes: () => request<Cliente[]>("/api/clientes"),
  createCliente: (payload: Record<string, unknown>) =>
    request<Cliente>("/api/clientes", { method: "POST", body: JSON.stringify(payload) }),
  deleteCliente: (id: number) => request<{ deleted: boolean }>(`/api/clientes/${id}`, { method: "DELETE" }),
  listCatalogo: () => request<CatalogoItem[]>("/api/catalogo"),
  createCatalogo: (payload: Record<string, unknown>) =>
    request<CatalogoItem>("/api/catalogo", { method: "POST", body: JSON.stringify(payload) }),
  deleteCatalogo: (id: number) => request<{ deleted: boolean }>(`/api/catalogo/${id}`, { method: "DELETE" }),
  listDocuments: (params?: { tipo?: string; status?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.tipo) qs.set("tipo", params.tipo);
    if (params?.status) qs.set("status", params.status);
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<FiscalDocument[]>(`/api/documentos${suffix}`);
  },
  getDocument: (id: number) => request<FiscalDocument>(`/api/documentos/${id}`),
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
  registrarCCe: (id: number, motivo: string) =>
    request<{ documento_id: number; evento: FiscalEvent }>(`/api/documentos/${id}/carta-correcao`, {
      method: "POST",
      body: JSON.stringify({ motivo }),
    }),
  simularRTC: (payload: Record<string, unknown>) =>
    request<SimulationResponse>("/api/rtc/simular", { method: "POST", body: JSON.stringify(payload) }),
  danfeUrl: (id: number) => `${API_BASE}/api/documentos/${id}/danfe`,
  xmlUrl: (id: number) => `${API_BASE}/api/documentos/${id}/xml`,
  csvExportUrl: () => `${API_BASE}/api/exportar/csv`,
  zipExportUrl: () => `${API_BASE}/api/exportar/xml-lote`,
};
