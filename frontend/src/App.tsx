import { useCallback, useEffect, useState } from "react";
import {
  AnalyticsSummary,
  FiscalDocument,
  FormaPagamento,
  ItemCupom,
  Regime,
  SimulationResponse,
  api,
} from "./api";

type Tab = "nfse" | "nfce" | "docs" | "rtc";

const brl = (v: number) =>
  v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export function App() {
  const [tab, setTab] = useState<Tab>("nfse");
  const [docs, setDocs] = useState<FiscalDocument[]>([]);
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastEmitted, setLastEmitted] = useState<FiscalDocument | null>(null);

  // NFS-e state
  const [nfseForm, setNfseForm] = useState({
    emitente_nome: "Sales Data Analytics Ltda",
    emitente_cnpj: "11.222.333/0001-81",
    uf: "DF",
    municipio_ibge: "5300108",
    destinatario_nome: "Empresa Tomadora SA",
    destinatario_documento: "529.982.247-25",
    codigo_servico: "01.07.01",
    descricao: "Consultoria em Engenharia de Dados, SQL e Power BI",
    valor_servico: 4500,
    regime: "regime_regular" as Regime,
    ano_referencia: 2026,
    aliquota_iss: 0.05,
  });

  // NFC-e (Cupom) state
  const [nfceHeader, setNfceHeader] = useState({
    emitente_nome: "Mercado Cerrado Ltda",
    emitente_cnpj: "11.222.333/0001-81",
    uf: "DF",
    destinatario_nome: "CONSUMIDOR FINAL",
    destinatario_documento: "",
    forma_pagamento: "PIX" as FormaPagamento,
    regime: "simples_nacional" as Regime,
    ano_referencia: 2026,
  });
  const [itens, setItens] = useState<ItemCupom[]>([
    { codigo: "CAF-01", descricao: "Café Especial 500g", ncm: "09012100", quantidade: 2, valor_unitario: 42.5, aliquota_is: 0 },
    { codigo: "BEB-02", descricao: "Refrigerante 2L", ncm: "22021000", quantidade: 1, valor_unitario: 11.9, aliquota_is: 0.1 },
  ]);

  // Simulador RTC state
  const [simValor, setSimValor] = useState(10000);
  const [simRegime, setSimRegime] = useState<Regime>("regime_regular");
  const [simAno, setSimAno] = useState(2026);
  const [simResult, setSimResult] = useState<SimulationResponse | null>(null);

  const refreshData = useCallback(async () => {
    try {
      const [d, s] = await Promise.all([api.listDocuments(), api.getSummary()]);
      setDocs(d);
      setSummary(s);
    } catch {
      // Backend may be offline during static preview
    }
  }, []);

  useEffect(() => {
    void refreshData();
  }, [refreshData]);

  const handleEmitNFSe = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await api.emitirNFSe(nfseForm);
      setLastEmitted(created);
      setNotice(`NFS-e nº ${created.numero} autorizada! Chave: ${created.chave_acesso}`);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao emitir NFS-e");
    }
  };

  const handleEmitNFCe = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await api.emitirNFCe({ ...nfceHeader, itens });
      setLastEmitted(created);
      setNotice(`Cupom NFC-e nº ${created.numero} autorizado! Total: ${brl(created.valor_total)}`);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao emitir Cupom NFC-e");
    }
  };

  const handleCancel = async (doc: FiscalDocument) => {
    setError(null);
    setNotice(null);
    try {
      await api.cancelarDocumento(doc.id, "Cancelamento solicitado pelo operador no painel fiscal");
      setNotice(`Documento ${doc.tipo} nº ${doc.numero} cancelado com sucesso.`);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao cancelar");
    }
  };

  const handleSimular = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await api.simularRTC({
        valor_base: simValor,
        regime: simRegime,
        ano_referencia: simAno,
      });
      setSimResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao simular RTC");
    }
  };

  const totalCupom = itens.reduce((acc, it) => acc + it.quantidade * it.valor_unitario, 0);

  return (
    <div className="container">
      <header className="header">
        <div>
          <span className="badge">Reforma Tributária · Receita Federal RTC Ready</span>
          <h1 style={{ margin: "8px 0 4px" }}>Nota Fiscal & Cupom RTC Hub</h1>
          <div style={{ color: "var(--muted)", fontSize: 14 }}>
            Emissão de NFS-e Padrão Nacional, Cupom Fiscal NFC-e (80mm) e Simulador CBS / IBS / IS
          </div>
        </div>
      </header>

      {summary && (
        <div className="grid-4">
          <div className="kpi">
            <div className="kpi-label">Faturamento Autorizado</div>
            <div className="kpi-value">{brl(summary.total_faturado)}</div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Documentos (NFS-e / NFC-e)</div>
            <div className="kpi-value">
              {summary.qtd_nfse} / {summary.qtd_nfce}
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">CBS + IBS + IS</div>
            <div className="kpi-value">{brl(summary.total_cbs + summary.total_ibs + summary.total_is)}</div>
          </div>
          <div className="kpi">
            <div className="kpi-label">Carga Tributária Média</div>
            <div className="kpi-value">{summary.carga_media_pct.toFixed(2)}%</div>
          </div>
        </div>
      )}

      <nav className="tabs">
        <button className={`tab ${tab === "nfse" ? "active" : ""}`} onClick={() => setTab("nfse")}>
          Emitir NFS-e (Serviço)
        </button>
        <button className={`tab ${tab === "nfce" ? "active" : ""}`} onClick={() => setTab("nfce")}>
          Emitir Cupom NFC-e (PDV)
        </button>
        <button className={`tab ${tab === "docs" ? "active" : ""}`} onClick={() => setTab("docs")}>
          Documentos ({docs.length})
        </button>
        <button className={`tab ${tab === "rtc" ? "active" : ""}`} onClick={() => setTab("rtc")}>
          Simulador Reforma Tributária (2026–2033)
        </button>
      </nav>

      {notice && (
        <div className="alert-ok">
          <div>{notice}</div>
          {lastEmitted && (
            <div style={{ marginTop: 8, display: "flex", gap: 8 }}>
              <a className="btn" href={api.danfeUrl(lastEmitted.id)} target="_blank" rel="noreferrer">
                Abrir {lastEmitted.tipo === "NFCE" ? "Cupom 80mm" : "DANFSe"}
              </a>
              <a className="btn btn-secondary" href={api.xmlUrl(lastEmitted.id)} target="_blank" rel="noreferrer">
                Baixar XML
              </a>
            </div>
          )}
        </div>
      )}
      {error && <div className="alert-err">{error}</div>}

      {tab === "nfse" && (
        <form className="card" onSubmit={handleEmitNFSe}>
          <h2 style={{ marginTop: 0 }}>Nova NFS-e — Padrão Nacional (DPS + IBSCBS)</h2>
          <div className="grid-2">
            <label>
              Razão Social do Prestador
              <input
                value={nfseForm.emitente_nome}
                onChange={(e) => setNfseForm({ ...nfseForm, emitente_nome: e.target.value })}
                required
              />
            </label>
            <label>
              CNPJ do Prestador
              <input
                value={nfseForm.emitente_cnpj}
                onChange={(e) => setNfseForm({ ...nfseForm, emitente_cnpj: e.target.value })}
                required
              />
            </label>
            <label>
              Nome do Tomador
              <input
                value={nfseForm.destinatario_nome}
                onChange={(e) => setNfseForm({ ...nfseForm, destinatario_nome: e.target.value })}
                required
              />
            </label>
            <label>
              CPF/CNPJ do Tomador
              <input
                value={nfseForm.destinatario_documento}
                onChange={(e) => setNfseForm({ ...nfseForm, destinatario_documento: e.target.value })}
                required
              />
            </label>
            <label>
              Valor do Serviço (R$)
              <input
                type="number"
                step="0.01"
                min="0.01"
                value={nfseForm.valor_servico}
                onChange={(e) => setNfseForm({ ...nfseForm, valor_servico: Number(e.target.value) })}
                required
              />
            </label>
            <label>
              Regime Tributário (RTC)
              <select
                value={nfseForm.regime}
                onChange={(e) => setNfseForm({ ...nfseForm, regime: e.target.value as Regime })}
              >
                <option value="regime_regular">Regime Regular (CBS/IBS)</option>
                <option value="simples_nacional">Simples Nacional</option>
              </select>
            </label>
            <label>
              Ano-Base Reforma Tributária
              <select
                value={nfseForm.ano_referencia}
                onChange={(e) => setNfseForm({ ...nfseForm, ano_referencia: Number(e.target.value) })}
              >
                {[2026, 2027, 2028, 2029, 2030, 2031, 2032, 2033].map((a) => (
                  <option key={a} value={a}>{a}</option>
                ))}
              </select>
            </label>
            <label>
              Código Tributação Nacional
              <input
                value={nfseForm.codigo_servico}
                onChange={(e) => setNfseForm({ ...nfseForm, codigo_servico: e.target.value })}
              />
            </label>
          </div>
          <label style={{ marginTop: 14 }}>
            Discriminação do Serviço
            <textarea
              rows={3}
              value={nfseForm.descricao}
              onChange={(e) => setNfseForm({ ...nfseForm, descricao: e.target.value })}
              required
            />
          </label>
          <div style={{ marginTop: 16 }}>
            <button className="btn" type="submit">Emitir NFS-e + Gerar XML & DANFSe</button>
          </div>
        </form>
      )}

      {tab === "nfce" && (
        <form className="card" onSubmit={handleEmitNFCe}>
          <h2 style={{ marginTop: 0 }}>PDV — Novo Cupom Fiscal Eletrônico (NFC-e Modelo 65)</h2>
          <div className="grid-2">
            <label>
              Estabelecimento
              <input
                value={nfceHeader.emitente_nome}
                onChange={(e) => setNfceHeader({ ...nfceHeader, emitente_nome: e.target.value })}
                required
              />
            </label>
            <label>
              CNPJ do Emitente
              <input
                value={nfceHeader.emitente_cnpj}
                onChange={(e) => setNfceHeader({ ...nfceHeader, emitente_cnpj: e.target.value })}
                required
              />
            </label>
            <label>
              CPF na Nota (opcional)
              <input
                placeholder="Somente dígitos ou formatado"
                value={nfceHeader.destinatario_documento}
                onChange={(e) => setNfceHeader({ ...nfceHeader, destinatario_documento: e.target.value })}
              />
            </label>
            <label>
              Forma de Pagamento
              <select
                value={nfceHeader.forma_pagamento}
                onChange={(e) => setNfceHeader({ ...nfceHeader, forma_pagamento: e.target.value as FormaPagamento })}
              >
                <option value="PIX">PIX</option>
                <option value="CREDITO">Cartão de Crédito</option>
                <option value="DEBITO">Cartão de Débito</option>
                <option value="DINHEIRO">Dinheiro</option>
              </select>
            </label>
          </div>

          <h3>Itens do Cupom</h3>
          <table className="table">
            <thead>
              <tr>
                <th>Descrição</th>
                <th>NCM</th>
                <th>Qtd</th>
                <th>Unit. (R$)</th>
                <th>IS %</th>
                <th>Subtotal</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {itens.map((item, idx) => (
                <tr key={idx}>
                  <td>
                    <input
                      value={item.descricao}
                      onChange={(e) =>
                        setItens(itens.map((x, i) => (i === idx ? { ...x, descricao: e.target.value } : x)))
                      }
                    />
                  </td>
                  <td>
                    <input
                      style={{ width: 96 }}
                      value={item.ncm}
                      onChange={(e) =>
                        setItens(itens.map((x, i) => (i === idx ? { ...x, ncm: e.target.value } : x)))
                      }
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      min="1"
                      style={{ width: 64 }}
                      value={item.quantidade}
                      onChange={(e) =>
                        setItens(itens.map((x, i) => (i === idx ? { ...x, quantidade: Number(e.target.value) } : x)))
                      }
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      step="0.01"
                      style={{ width: 88 }}
                      value={item.valor_unitario}
                      onChange={(e) =>
                        setItens(itens.map((x, i) => (i === idx ? { ...x, valor_unitario: Number(e.target.value) } : x)))
                      }
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      max="0.5"
                      style={{ width: 70 }}
                      value={item.aliquota_is}
                      onChange={(e) =>
                        setItens(itens.map((x, i) => (i === idx ? { ...x, aliquota_is: Number(e.target.value) } : x)))
                      }
                    />
                  </td>
                  <td>{brl(item.quantidade * item.valor_unitario)}</td>
                  <td>
                    {itens.length > 1 && (
                      <button
                        type="button"
                        className="btn btn-danger"
                        onClick={() => setItens(itens.filter((_, i) => i !== idx))}
                      >
                        Remover
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 16 }}>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                setItens([
                  ...itens,
                  { codigo: `ITEM-${itens.length + 1}`, descricao: "Novo Produto", ncm: "00000000", quantidade: 1, valor_unitario: 10, aliquota_is: 0 },
                ])
              }
            >
              + Adicionar Item
            </button>
            <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
              <strong>Total: {brl(totalCupom)}</strong>
              <button className="btn" type="submit">Emitir Cupom NFC-e</button>
            </div>
          </div>
        </form>
      )}

      {tab === "docs" && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Documentos Fiscais Emitidos</h2>
          {docs.length === 0 ? (
            <p style={{ color: "var(--muted)" }}>Nenhum documento emitido ainda. Use as abas NFS-e ou NFC-e acima.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Tipo / Nº</th>
                  <th>Status</th>
                  <th>Destinatário</th>
                  <th>Valor</th>
                  <th>CBS + IBS</th>
                  <th>Ações</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <strong>{d.tipo} #{d.numero}</strong>
                      <div className="mono" style={{ color: "var(--muted)" }}>{d.chave_acesso.slice(0, 22)}…</div>
                    </td>
                    <td>{d.status}</td>
                    <td>{d.destinatario_nome}</td>
                    <td>{brl(d.valor_total)}</td>
                    <td>{brl(d.tributos.valor_cbs + d.tributos.valor_ibs)}</td>
                    <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <a className="btn btn-secondary" href={api.danfeUrl(d.id)} target="_blank" rel="noreferrer">
                        {d.tipo === "NFCE" ? "Cupom" : "DANFSe"}
                      </a>
                      <a className="btn btn-secondary" href={api.xmlUrl(d.id)} target="_blank" rel="noreferrer">
                        XML
                      </a>
                      {d.status === "AUTORIZADA" && (
                        <button type="button" className="btn btn-danger" onClick={() => handleCancel(d)}>
                          Cancelar
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "rtc" && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Simulador Reforma Tributária (CBS / IBS · Transição 2026–2033)</h2>
          <form className="grid-4" onSubmit={handleSimular}>
            <label>
              Valor da Operação (R$)
              <input type="number" min="1" value={simValor} onChange={(e) => setSimValor(Number(e.target.value))} />
            </label>
            <label>
              Regime
              <select value={simRegime} onChange={(e) => setSimRegime(e.target.value as Regime)}>
                <option value="regime_regular">Regime Regular</option>
                <option value="simples_nacional">Simples Nacional</option>
              </select>
            </label>
            <label>
              Ano-Base
              <select value={simAno} onChange={(e) => setSimAno(Number(e.target.value))}>
                {[2026, 2027, 2028, 2029, 2030, 2031, 2032, 2033].map((a) => (
                  <option key={a} value={a}>{a}</option>
                ))}
              </select>
            </label>
            <div style={{ display: "flex", alignItems: "flex-end" }}>
              <button className="btn" type="submit" style={{ width: "100%", justifyContent: "center" }}>
                Simular Transição
              </button>
            </div>
          </form>

          {simResult && (
            <>
              <div className="grid-2" style={{ marginTop: 12 }}>
                <div className="kpi">
                  <div className="kpi-label">Regime Regular ({simAno})</div>
                  <div className="kpi-value">{brl(simResult.comparativo.regime_regular.total_tributos)}</div>
                  <div style={{ color: "var(--muted)", fontSize: 12 }}>
                    Carga efetiva: {simResult.comparativo.regime_regular.carga_efetiva_pct}%
                  </div>
                </div>
                <div className="kpi">
                  <div className="kpi-label">Simples Nacional ({simAno})</div>
                  <div className="kpi-value">{brl(simResult.comparativo.simples_nacional.total_tributos)}</div>
                  <div style={{ color: "var(--muted)", fontSize: 12 }}>
                    Carga efetiva: {simResult.comparativo.simples_nacional.carga_efetiva_pct}%
                  </div>
                </div>
              </div>
              <table className="table" style={{ marginTop: 16 }}>
                <thead>
                  <tr>
                    <th>Ano</th>
                    <th>CBS</th>
                    <th>IBS</th>
                    <th>Tributo Legado</th>
                    <th>Total Tributos</th>
                    <th>Carga %</th>
                  </tr>
                </thead>
                <tbody>
                  {simResult.curva_transicao.map((row) => (
                    <tr key={row.ano_referencia}>
                      <td><strong>{row.ano_referencia}</strong></td>
                      <td>{brl(row.valor_cbs)}</td>
                      <td>{brl(row.valor_ibs)}</td>
                      <td>{brl(row.valor_tributo_legado)}</td>
                      <td>{brl(row.total_tributos)}</td>
                      <td>{row.carga_efetiva_pct.toFixed(2)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}
    </div>
  );
}
