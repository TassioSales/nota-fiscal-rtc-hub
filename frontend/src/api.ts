export type Regime = "regime_regular" | "simples_nacional";
export type FormaPagamento = "PIX" | "CREDITO" | "DEBITO" | "DINHEIRO";
export type WebhookEventType = "EMISSAO" | "CANCELAMENTO" | "CARTA_CORRECAO" | "CONTINGENCIA_TRANSMITIDA";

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
  status: "AUTORIZADA" | "CONTINGENCIA" | "CANCELADA";
  modo_emissao?: "NORMAL" | "CONTINGENCIA";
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

export interface WebhookConfig {
  id: number;
  url: string;
  secret_preview: string;
  eventos: WebhookEventType[];
  ativo: boolean;
  criado_em: string;
}

export interface WebhookDelivery {
  id: number;
  webhook_id: number;
  evento: string;
  documento_id: number;
  status_http: number;
  sucesso: boolean;
  assinatura: string;
  erro: string;
  criado_em: string;
}

export interface CertificadoA1 {
  id: number;
  apelido: string;
  cnpj: string;
  arquivo_nome: string;
  sha256_fingerprint: string;
  tamanho_bytes: number;
  validade_ate: string;
  status_validade: "VALIDO" | "EXPIRANDO" | "VENCIDO";
  dias_restantes: number;
  criado_em: string;
}

export interface AuthUser {
  id?: number;
  tenant_id: string;
  nome: string;
  email: string;
  role: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

export interface AnalyticsSummary {
  total_documentos: number;
  autorizadas: number;
  contingencia: number;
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

export interface AnalyticsComplete {
  filtros_aplicados: {
    tipo: string | null;
    regime: string | null;
    status: string | null;
    ano_referencia: number | null;
  };
  kpis: {
    total_documentos: number;
    autorizadas: number;
    contingencia: number;
    canceladas: number;
    taxa_cancelamento_pct: number;
    faturamento_bruto: number;
    total_descontos: number;
    faturamento_liquido: number;
    ticket_medio: number;
    total_cbs: number;
    total_ibs: number;
    total_is: number;
    total_legado: number;
    total_tributos: number;
    carga_efetiva_pct: number;
  };
  serie_diaria: Array<{
    data: string;
    qtd: number;
    faturamento: number;
    tributos: number;
    cbs: number;
    ibs: number;
    legado: number;
  }>;
  por_tipo: Array<{
    tipo: string;
    qtd: number;
    faturamento: number;
    tributos: number;
    participacao_pct: number;
  }>;
  por_regime: Array<{
    regime: string;
    qtd: number;
    faturamento: number;
    tributos: number;
    carga_pct: number;
  }>;
  por_pagamento: Array<{
    forma: string;
    qtd: number;
    faturamento: number;
    participacao_pct: number;
  }>;
  por_uf: Array<{
    uf: string;
    qtd: number;
    faturamento: number;
  }>;
  top_clientes: Array<{
    nome: string;
    documento: string;
    qtd: number;
    faturamento: number;
    ticket_medio: number;
  }>;
  top_itens: Array<{
    descricao: string;
    tipo: string;
    qtd: number;
    faturamento: number;
  }>;
  projecao_rtc: Array<{
    ano: number;
    base_faturamento: number;
    regular_total: number;
    regular_carga_pct: number;
    regular_cbs: number;
    regular_ibs: number;
    simples_total: number;
    simples_carga_pct: number;
    diferenca_reais: number;
  }>;
  saude_operacional: {
    contingencia_pendente: number;
    webhooks_ativos: number;
    entregas_sucesso: number;
    entregas_total: number;
    taxa_sucesso_webhook_pct: number;
    certificado_status: string;
    certificado_dias_restantes: number | null;
    database_backend: string;
  };
}

export interface SimulationResponse {
  calculo: TaxBreakdown;
  comparativo: {
    regime_regular: TaxBreakdown;
    simples_nacional: TaxBreakdown;
  };
  curva_transicao: TaxBreakdown[];
}

export interface HealthInfo {
  status: string;
  version: string;
  database_backend: string;
  receita_federal_rtc: {
    regime_regular_conectado: boolean;
    simples_nacional_conectado: boolean;
    danfse_service_conectado: boolean;
    modo: string;
  };
}

const API_BASE = import.meta.env.VITE_API_URL ?? "";
let authToken: string | null = null;

export function setAuthToken(token: string | null) {
  authToken = token;
}

export function getAuthToken(): string | null {
  return authToken;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new Error(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail));
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthInfo>("/api/health"),
  register: (payload: { nome: string; email: string; senha: string; empresa?: string }) =>
    request<AuthResponse>("/api/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload: { email: string; senha: string }) =>
    request<AuthResponse>("/api/auth/login", { method: "POST", body: JSON.stringify(payload) }),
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
  listWebhooks: () => request<WebhookConfig[]>("/api/webhooks"),
  createWebhook: (payload: Record<string, unknown>) =>
    request<WebhookConfig>("/api/webhooks", { method: "POST", body: JSON.stringify(payload) }),
  deleteWebhook: (id: number) => request<{ deleted: boolean }>(`/api/webhooks/${id}`, { method: "DELETE" }),
  listWebhookDeliveries: () => request<WebhookDelivery[]>("/api/webhooks/entregas"),
  listCertificados: () => request<CertificadoA1[]>("/api/certificados"),
  createCertificado: (payload: Record<string, unknown>) =>
    request<CertificadoA1>("/api/certificados", { method: "POST", body: JSON.stringify(payload) }),
  deleteCertificado: (id: number) => request<{ deleted: boolean }>(`/api/certificados/${id}`, { method: "DELETE" }),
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
  getAnalyticsComplete: (params?: {
    tipo?: string;
    regime?: string;
    status?: string;
    ano_referencia?: number | null;
  }) => {
    const qs = new URLSearchParams();
    if (params?.tipo) qs.set("tipo", params.tipo);
    if (params?.regime) qs.set("regime", params.regime);
    if (params?.status) qs.set("status", params.status);
    if (params?.ano_referencia) qs.set("ano_referencia", String(params.ano_referencia));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<AnalyticsComplete>(`/api/analytics/completo${suffix}`);
  },
  emitirNFSe: (payload: Record<string, unknown>, idempotencyKey?: string) =>
    request<FiscalDocument>("/api/nfse/emitir", {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),
  emitirNFCe: (payload: Record<string, unknown>, idempotencyKey?: string) =>
    request<FiscalDocument>("/api/nfce/emitir", {
      method: "POST",
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
      body: JSON.stringify(payload),
    }),
  transmitirContingencias: () =>
    request<{ transmitidos: number; documentos: FiscalDocument[] }>("/api/documentos/contingencia/transmitir", {
      method: "POST",
    }),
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
