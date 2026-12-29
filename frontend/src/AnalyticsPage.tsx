import { useCallback, useEffect, useState } from "react";
import { AnalyticsComplete, api } from "./api";

const brl = (v: number) =>
  v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

const pct = (v: number) => `${v.toFixed(2)}%`;

interface AnalyticsPageProps {
  refreshSignal: number;
}

export function AnalyticsPage({ refreshSignal }: AnalyticsPageProps) {
  const [data, setData] = useState<AnalyticsComplete | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const [tipo, setTipo] = useState("");
  const [regime, setRegime] = useState("");
  const [status, setStatus] = useState("");
  const [ano, setAno] = useState("");

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const res = await api.getAnalyticsComplete({
        tipo: tipo || undefined,
        regime: regime || undefined,
        status: status || undefined,
        ano_referencia: ano ? Number(ano) : null,
      });
      setData(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Erro ao carregar análises");
    } finally {
      setLoading(false);
    }
  }, [ano, regime, status, tipo]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics, refreshSignal]);

  const handleExportJson = () => {
    if (!data) return;
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "analise-fiscal-rtc.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  const kpis = data?.kpis;
  const saude = data?.saude_operacional;

  const totalTrib = kpis?.total_tributos || 0;
  const cbsPct = totalTrib > 0 ? ((kpis?.total_cbs || 0) / totalTrib) * 100 : 0;
  const ibsPct = totalTrib > 0 ? ((kpis?.total_ibs || 0) / totalTrib) * 100 : 0;
  const isPct = totalTrib > 0 ? ((kpis?.total_is || 0) / totalTrib) * 100 : 0;
  const legPct = totalTrib > 0 ? ((kpis?.total_legado || 0) / totalTrib) * 100 : 0;

  const maxDaily = Math.max(...(data?.serie_diaria.map((d) => d.faturamento) ?? [1]), 1);
  const maxProj = Math.max(
    ...(data?.projecao_rtc.map((p) => Math.max(p.regular_total, p.simples_total)) ?? [1]),
    1,
  );

  return (
    <section aria-label="Página Completa de Análises Fiscais e BI">
      {/* Cabeçalho e Filtros */}
      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <div>
            <h2 style={{ margin: 0 }}>Central de Análises Fiscais &amp; BI (RTC)</h2>
            <div style={{ color: "var(--muted)", fontSize: 13 }}>
              Inteligência sobre faturamento real, carga CBS/IBS/IS, mix de meios de pagamento, rankings e projeção 2026–2033
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-secondary" onClick={loadAnalytics} disabled={loading}>
              {loading ? "Atualizando..." : "Atualizar BI"}
            </button>
            <button type="button" className="btn btn-secondary" onClick={handleExportJson} disabled={!data}>
              Exportar JSON BI
            </button>
            <a className="btn" href={api.csvExportUrl()} target="_blank" rel="noreferrer">
              Baixar Livro CSV
            </a>
          </div>
        </div>

        <div className="grid-4" style={{ marginTop: 16, marginBottom: 0 }}>
          <label>
            Tipo de Documento
            <select aria-label="Filtrar tipo na análise" value={tipo} onChange={(e) => setTipo(e.target.value)}>
              <option value="">Todos (NFS-e + NFC-e)</option>
              <option value="NFSE">Somente NFS-e (Serviços)</option>
              <option value="NFCE">Somente NFC-e (Cupons PDV)</option>
            </select>
          </label>
          <label>
            Regime Tributário
            <select aria-label="Filtrar regime na análise" value={regime} onChange={(e) => setRegime(e.target.value)}>
              <option value="">Todos os Regimes</option>
              <option value="regime_regular">Regime Regular</option>
              <option value="simples_nacional">Simples Nacional</option>
            </select>
          </label>
          <label>
            Status Fiscal
            <select aria-label="Filtrar status na análise" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">Ativas (Autorizadas + Contingência)</option>
              <option value="AUTORIZADA">Somente Autorizadas</option>
              <option value="CONTINGENCIA">Somente Contingência</option>
              <option value="CANCELADA">Somente Canceladas</option>
            </select>
          </label>
          <label>
            Ano-Base RTC
            <select aria-label="Filtrar ano na análise" value={ano} onChange={(e) => setAno(e.target.value)}>
              <option value="">Todos os Anos</option>
              {[2026, 2027, 2028, 2029, 2030, 2031, 2032, 2033].map((a) => (
                <option key={a} value={a}>{a}</option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {err && (
        <div className="alert-err" role="alert">
          {err}
        </div>
      )}

      {/* 6 KPIs Executivos */}
      <div className="grid-3">
        <div className="kpi">
          <div className="kpi-label">Faturamento Líquido</div>
          <div className="kpi-value">{brl(kpis?.faturamento_liquido ?? 0)}</div>
          <div className="kpi-sub">
            Bruto: {brl(kpis?.faturamento_bruto ?? 0)} · Descontos: {brl(kpis?.total_descontos ?? 0)}
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Ticket Médio</div>
          <div className="kpi-value">{brl(kpis?.ticket_medio ?? 0)}</div>
          <div className="kpi-sub">
            Docs totais: {kpis?.total_documentos ?? 0} ({kpis?.autorizadas ?? 0} autorizadas · {kpis?.contingencia ?? 0} contingência)
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Carga Tributária Efetiva</div>
          <div className="kpi-value">{pct(kpis?.carga_efetiva_pct ?? 0)}</div>
          <div className="kpi-sub">Total tributos: {brl(kpis?.total_tributos ?? 0)}</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Reforma Tributária (CBS + IBS + IS)</div>
          <div className="kpi-value">
            {brl((kpis?.total_cbs ?? 0) + (kpis?.total_ibs ?? 0) + (kpis?.total_is ?? 0))}
          </div>
          <div className="kpi-sub">
            CBS {brl(kpis?.total_cbs ?? 0)} · IBS {brl(kpis?.total_ibs ?? 0)} · IS {brl(kpis?.total_is ?? 0)}
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Taxa de Cancelamento</div>
          <div className="kpi-value">{pct(kpis?.taxa_cancelamento_pct ?? 0)}</div>
          <div className="kpi-sub">{kpis?.canceladas ?? 0} documento(s) cancelado(s)</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Saúde Operacional</div>
          <div className="kpi-value" style={{ fontSize: 16 }}>
            DB: {(saude?.database_backend ?? "sqlite").toUpperCase()} · A1: {saude?.certificado_status ?? "NAO_CONFIGURADO"}
          </div>
          <div className="kpi-sub">
            Contingências: {saude?.contingencia_pendente ?? 0} · Webhooks ativos: {saude?.webhooks_ativos ?? 0} ({pct(saude?.taxa_sucesso_webhook_pct ?? 100)} OK)
          </div>
        </div>
      </div>

      {/* Composição Tributária Empilhada */}
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Composição Tributária Empilhada (CBS × IBS × IS × Legado)</h3>
        <div className="stacked-bar" aria-label="Barra empilhada de composição tributária">
          <div style={{ width: `${cbsPct}%`, background: "#38bdf8" }} title={`CBS: ${brl(kpis?.total_cbs ?? 0)}`} />
          <div style={{ width: `${ibsPct}%`, background: "#a78bfa" }} title={`IBS: ${brl(kpis?.total_ibs ?? 0)}`} />
          <div style={{ width: `${isPct}%`, background: "#f59e0b" }} title={`IS: ${brl(kpis?.total_is ?? 0)}`} />
          <div style={{ width: `${legPct}%`, background: "#22c55e" }} title={`Legado: ${brl(kpis?.total_legado ?? 0)}`} />
        </div>
        <div className="legend">
          <span><i className="legend-dot" style={{ background: "#38bdf8" }} />CBS Federal: {brl(kpis?.total_cbs ?? 0)} ({pct(cbsPct)})</span>
          <span><i className="legend-dot" style={{ background: "#a78bfa" }} />IBS Est./Mun.: {brl(kpis?.total_ibs ?? 0)} ({pct(ibsPct)})</span>
          <span><i className="legend-dot" style={{ background: "#f59e0b" }} />Imposto Seletivo: {brl(kpis?.total_is ?? 0)} ({pct(isPct)})</span>
          <span><i className="legend-dot" style={{ background: "#22c55e" }} />Legado (ISS/ICMS): {brl(kpis?.total_legado ?? 0)} ({pct(legPct)})</span>
        </div>
      </div>

      {/* Gráficos: Série Diária + Mix Tipo & Pagamentos */}
      <div className="grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Evolução Diária — Faturamento × Tributos</h3>
          {!data || data.serie_diaria.length === 0 ? (
            <p style={{ color: "var(--muted)" }}>Emita documentos para visualizar a série temporal.</p>
          ) : (
            <svg
              viewBox="0 0 520 210"
              style={{ width: "100%", height: "auto", display: "block" }}
              role="img"
              aria-label="Gráfico de evolução diária de faturamento e tributos"
            >
              <line x1="36" y1="170" x2="505" y2="170" stroke="#334155" strokeWidth="1" />
              {data.serie_diaria.slice(-10).map((point, idx, arr) => {
                const slot = 460 / Math.max(arr.length, 1);
                const x = 44 + idx * slot;
                const barW = Math.min(26, Math.max(10, slot * 0.36));
                const hFat = Math.max(4, (point.faturamento / maxDaily) * 140);
                const hTrib = Math.max(2, (point.tributos / maxDaily) * 140);
                return (
                  <g key={point.data}>
                    <rect x={x} y={170 - hFat} width={barW} height={hFat} rx="3" fill="#38bdf8">
                      <title>{`${point.data}: Faturamento ${brl(point.faturamento)}`}</title>
                    </rect>
                    <rect x={x + barW + 3} y={170 - hTrib} width={barW * 0.8} height={hTrib} rx="3" fill="#f59e0b">
                      <title>{`${point.data}: Tributos ${brl(point.tributos)}`}</title>
                    </rect>
                    <text x={x + barW} y="188" fill="#94a3b8" fontSize="10" textAnchor="middle">
                      {point.data.slice(5)}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
          <div className="legend">
            <span><i className="legend-dot" style={{ background: "#38bdf8" }} />Faturamento (R$)</span>
            <span><i className="legend-dot" style={{ background: "#f59e0b" }} />Tributos Totais (R$)</span>
          </div>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Mix por Tipo &amp; Meios de Pagamento</h3>
          <div style={{ marginBottom: 16 }}>
            {(data?.por_tipo ?? []).map((item) => (
              <div className="bar-row" key={item.tipo}>
                <div className="bar-row-head">
                  <strong>{item.tipo} ({item.qtd})</strong>
                  <span>{brl(item.faturamento)} ({pct(item.participacao_pct)})</span>
                </div>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{
                      width: `${Math.min(100, item.participacao_pct)}%`,
                      background: item.tipo === "NFSE" ? "#38bdf8" : "#22c55e",
                    }}
                  />
                </div>
              </div>
            ))}
          </div>

          <h4 style={{ margin: "12px 0 8px", color: "var(--muted)", fontSize: 13 }}>Meios de Pagamento</h4>
          {(data?.por_pagamento ?? []).length === 0 ? (
            <p style={{ color: "var(--muted)", fontSize: 13 }}>Sem movimentações no filtro atual.</p>
          ) : (
            (data?.por_pagamento ?? []).map((p) => (
              <div className="bar-row" key={p.forma}>
                <div className="bar-row-head">
                  <span>{p.forma} ({p.qtd})</span>
                  <span>{brl(p.faturamento)} · {pct(p.participacao_pct)}</span>
                </div>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{ width: `${Math.min(100, p.participacao_pct)}%`, background: "#a78bfa" }}
                  />
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Projeção Reforma Tributária 2026-2033 sobre o Faturamento Real */}
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Projeção Reforma Tributária (2026–2033) sobre o Faturamento Real Emitido</h3>
        <p style={{ color: "var(--muted)", fontSize: 13, marginTop: -6 }}>
          Simulação automática da carga tributária anual projetada sobre o volume real filtrado ({brl(kpis?.faturamento_liquido ?? 0)}), comparando Regime Regular × Simples Nacional.
        </p>

        <svg
          viewBox="0 0 640 195"
          style={{ width: "100%", height: "auto", display: "block", marginBottom: 12 }}
          role="img"
          aria-label="Gráfico de projeção Reforma Tributária 2026 a 2033"
        >
          <line x1="24" y1="160" x2="624" y2="160" stroke="#334155" strokeWidth="1" />
          {(data?.projecao_rtc ?? []).map((row, idx) => {
            const x = 36 + idx * 74;
            const hReg = Math.max(3, (row.regular_total / maxProj) * 130);
            const hSim = Math.max(3, (row.simples_total / maxProj) * 130);
            return (
              <g key={row.ano}>
                <rect x={x} y={160 - hReg} width="22" height={hReg} rx="3" fill="#38bdf8">
                  <title>{`${row.ano} Regular: ${brl(row.regular_total)}`}</title>
                </rect>
                <rect x={x + 26} y={160 - hSim} width="22" height={hSim} rx="3" fill="#22c55e">
                  <title>{`${row.ano} Simples: ${brl(row.simples_total)}`}</title>
                </rect>
                <text x={x + 24} y="178" fill="#94a3b8" fontSize="11" textAnchor="middle">
                  {row.ano}
                </text>
              </g>
            );
          })}
        </svg>

        <table className="table">
          <thead>
            <tr>
              <th>Ano</th>
              <th>Regular (Total)</th>
              <th>Regular (%)</th>
              <th>Simples (Total)</th>
              <th>Simples (%)</th>
              <th>Diferença (Reg − Simp)</th>
            </tr>
          </thead>
          <tbody>
            {(data?.projecao_rtc ?? []).map((p) => (
              <tr key={p.ano}>
                <td><strong>{p.ano}</strong></td>
                <td>{brl(p.regular_total)}</td>
                <td>{pct(p.regular_carga_pct)}</td>
                <td>{brl(p.simples_total)}</td>
                <td>{pct(p.simples_carga_pct)}</td>
                <td style={{ color: p.diferenca_reais >= 0 ? "#fcd34d" : "#86efac" }}>
                  {brl(p.diferenca_reais)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Rankings: Top Clientes & Top Produtos/Serviços */}
      <div className="grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Top Clientes / Tomadores</h3>
          {(data?.top_clientes ?? []).length === 0 ? (
            <p style={{ color: "var(--muted)" }}>Nenhum cliente faturado no filtro atual.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Cliente</th>
                  <th>Docs</th>
                  <th>Faturamento</th>
                  <th>Ticket Médio</th>
                </tr>
              </thead>
              <tbody>
                {(data?.top_clientes ?? []).map((c) => (
                  <tr key={`${c.nome}-${c.documento}`}>
                    <td>
                      <strong>{c.nome}</strong>
                      {c.documento && <div className="mono" style={{ color: "var(--muted)" }}>{c.documento}</div>}
                    </td>
                    <td>{c.qtd}</td>
                    <td>{brl(c.faturamento)}</td>
                    <td>{brl(c.ticket_medio)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Top Produtos &amp; Serviços</h3>
          {(data?.top_itens ?? []).length === 0 ? (
            <p style={{ color: "var(--muted)" }}>Nenhum produto ou serviço faturado no filtro atual.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Item / Serviço</th>
                  <th>Tipo</th>
                  <th>Qtd</th>
                  <th>Faturamento</th>
                </tr>
              </thead>
              <tbody>
                {(data?.top_itens ?? []).map((it) => (
                  <tr key={`${it.tipo}-${it.descricao}`}>
                    <td><strong>{it.descricao}</strong></td>
                    <td>{it.tipo}</td>
                    <td>{it.qtd}</td>
                    <td>{brl(it.faturamento)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </section>
  );
}
