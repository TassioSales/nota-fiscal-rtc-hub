import { useCallback, useEffect, useState } from "react";
import {
  AnalyticsSummary,
  CatalogoItem,
  Cliente,
  Emitente,
  FiscalDocument,
  FormaPagamento,
  ItemCupom,
  Regime,
  SimulationResponse,
  api,
} from "./api";

type Tab = "dashboard" | "nfse" | "nfce" | "docs" | "cadastros" | "rtc";

const brl = (v: number) =>
  v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export function App() {
  const [tab, setTab] = useState<Tab>("dashboard");
  const [docs, setDocs] = useState<FiscalDocument[]>([]);
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [emitentes, setEmitentes] = useState<Emitente[]>([]);
  const [clientes, setClientes] = useState<Cliente[]>([]);
  const [catalogo, setCatalogo] = useState<CatalogoItem[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastEmitted, setLastEmitted] = useState<FiscalDocument | null>(null);

  // Documentos filter & detail
  const [filterTipo, setFilterTipo] = useState<string>("");
  const [filterStatus, setFilterStatus] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedDoc, setSelectedDoc] = useState<FiscalDocument | null>(null);
  const [eventText, setEventText] = useState<string>("");

  // NFS-e form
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

  // NFC-e (PDV) form
  const [nfceHeader, setNfceHeader] = useState({
    emitente_nome: "Mercado Cerrado Ltda",
    emitente_cnpj: "11.222.333/0001-81",
    uf: "DF",
    destinatario_nome: "CONSUMIDOR FINAL",
    destinatario_documento: "",
    forma_pagamento: "PIX" as FormaPagamento,
    desconto: 0,
    valor_pago: 0,
    regime: "simples_nacional" as Regime,
    ano_referencia: 2026,
  });
  const [itens, setItens] = useState<ItemCupom[]>([
    { codigo: "CAF-500", descricao: "Café Especial 500g", ncm: "09012100", quantidade: 2, valor_unitario: 42.5, aliquota_is: 0 },
    { codigo: "BEB-2L", descricao: "Refrigerante 2L", ncm: "22021000", quantidade: 1, valor_unitario: 11.9, aliquota_is: 0.1 },
  ]);

  // Cadastros forms
  const [newEmitente, setNewEmitente] = useState({
    razao_social: "",
    cnpj: "",
    uf: "DF",
    municipio_ibge: "5300108",
    regime: "regime_regular" as Regime,
  });
  const [newCliente, setNewCliente] = useState({ nome: "", documento: "", email: "", uf: "DF" });
  const [newCatalogo, setNewCatalogo] = useState({
    tipo: "PRODUTO" as "PRODUTO" | "SERVICO",
    codigo: "",
    descricao: "",
    ncm_ou_cserv: "09012100",
    valor_unitario: 25,
    aliquota_is: 0,
  });

  // Simulador RTC
  const [simValor, setSimValor] = useState(10000);
  const [simRegime, setSimRegime] = useState<Regime>("regime_regular");
  const [simAno, setSimAno] = useState(2026);
  const [simResult, setSimResult] = useState<SimulationResponse | null>(null);

  const refreshData = useCallback(async () => {
    try {
      const [d, s, e, c, cat] = await Promise.all([
        api.listDocuments({
          tipo: filterTipo || undefined,
          status: filterStatus || undefined,
          q: searchQuery || undefined,
        }),
        api.getSummary(),
        api.listEmitentes(),
        api.listClientes(),
        api.listCatalogo(),
      ]);
      setDocs(d);
      setSummary(s);
      setEmitentes(e);
      setClientes(c);
      setCatalogo(cat);
    } catch {
      // Backend offline
    }
  }, [filterStatus, filterTipo, searchQuery]);

  useEffect(() => {
    void refreshData();
  }, [refreshData]);

  const handleSeed = async () => {
    setError(null);
    try {
      const res = await api.seed();
      setNotice(`Dados de exemplo carregados: ${res.emitentes} emitente, ${res.clientes} cliente, ${res.catalogo} itens.`);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao popular dados");
    }
  };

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

  const totalBrutoCupom = itens.reduce((acc, it) => acc + it.quantidade * it.valor_unitario, 0);
  const totalLiquidoCupom = Math.max(0, totalBrutoCupom - nfceHeader.desconto);
  const trocoCupom =
    nfceHeader.valor_pago > totalLiquidoCupom ? nfceHeader.valor_pago - totalLiquidoCupom : 0;

  const handleEmitNFCe = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await api.emitirNFCe({
        ...nfceHeader,
        valor_pago: nfceHeader.valor_pago > 0 ? nfceHeader.valor_pago : totalLiquidoCupom,
        itens,
      });
      setLastEmitted(created);
      setNotice(`Cupom NFC-e nº ${created.numero} autorizado! Total: ${brl(created.valor_total)}`);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao emitir Cupom NFC-e");
    }
  };

  const handleOpenDetails = async (id: number) => {
    setError(null);
    try {
      const full = await api.getDocument(id);
      setSelectedDoc(full);
      setEventText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar documento");
    }
  };

  const handleRegisterCCe = async () => {
    if (!selectedDoc) return;
    setError(null);
    try {
      await api.registrarCCe(selectedDoc.id, eventText);
      setNotice(`Carta de Correção registrada na ${selectedDoc.tipo} nº ${selectedDoc.numero}.`);
      await handleOpenDetails(selectedDoc.id);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao registrar CC-e");
    }
  };

  const handleCancelSelected = async () => {
    if (!selectedDoc) return;
    setError(null);
    try {
      await api.cancelarDocumento(selectedDoc.id, eventText);
      setNotice(`${selectedDoc.tipo} nº ${selectedDoc.numero} cancelada com sucesso.`);
      await handleOpenDetails(selectedDoc.id);
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao cancelar");
    }
  };

  const handleCreateEmitente = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createEmitente(newEmitente);
      setNewEmitente({ razao_social: "", cnpj: "", uf: "DF", municipio_ibge: "5300108", regime: "regime_regular" });
      setNotice("Emitente cadastrado com sucesso.");
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao cadastrar emitente");
    }
  };

  const handleCreateCliente = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createCliente(newCliente);
      setNewCliente({ nome: "", documento: "", email: "", uf: "DF" });
      setNotice("Cliente cadastrado com sucesso.");
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao cadastrar cliente");
    }
  };

  const handleCreateCatalogo = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createCatalogo(newCatalogo);
      setNewCatalogo({ tipo: "PRODUTO", codigo: "", descricao: "", ncm_ou_cserv: "09012100", valor_unitario: 25, aliquota_is: 0 });
      setNotice("Item adicionado ao catálogo.");
      await refreshData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao cadastrar item");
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

  const produtosCatalogo = catalogo.filter((c) => c.tipo === "PRODUTO");
  const servicosCatalogo = catalogo.filter((c) => c.tipo === "SERVICO");

  return (
    <div className="container">
      <header className="header">
        <div>
          <span className="badge">Reforma Tributária · Receita Federal RTC Ready · v0.2</span>
          <h1 style={{ margin: "8px 0 4px" }}>Nota Fiscal & Cupom RTC Hub</h1>
          <div style={{ color: "var(--muted)", fontSize: 14 }}>
            NFS-e Padrão Nacional, PDV Cupom NFC-e (80mm + QR SVG), Cadastros, CC-e e Exportação Contábil
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-secondary" onClick={handleSeed}>
            Carregar Dados Demo
          </button>
          <a className="btn btn-secondary" href={api.csvExportUrl()} target="_blank" rel="noreferrer">
            Livro CSV
          </a>
          <a className="btn" href={api.zipExportUrl()} target="_blank" rel="noreferrer">
            XML Lote (.zip)
          </a>
        </div>
      </header>

      <nav className="tabs" aria-label="Navegação principal">
        <button className={`tab ${tab === "dashboard" ? "active" : ""}`} onClick={() => setTab("dashboard")}>
          Dashboard
        </button>
        <button className={`tab ${tab === "nfse" ? "active" : ""}`} onClick={() => setTab("nfse")}>
          Emitir NFS-e
        </button>
        <button className={`tab ${tab === "nfce" ? "active" : ""}`} onClick={() => setTab("nfce")}>
          PDV Cupom NFC-e
        </button>
        <button className={`tab ${tab === "docs" ? "active" : ""}`} onClick={() => setTab("docs")}>
          Documentos ({docs.length})
        </button>
        <button className={`tab ${tab === "cadastros" ? "active" : ""}`} onClick={() => setTab("cadastros")}>
          Cadastros ({emitentes.length + clientes.length + catalogo.length})
        </button>
        <button className={`tab ${tab === "rtc" ? "active" : ""}`} onClick={() => setTab("rtc")}>
          Simulador RTC
        </button>
      </nav>

      {notice && (
        <div className="alert-ok" role="status">
          <div>{notice}</div>
          {lastEmitted && (
            <div style={{ marginTop: 8, display: "flex", gap: 8 }}>
              <a className="btn" href={api.danfeUrl(lastEmitted.id)} target="_blank" rel="noreferrer">
                Abrir {lastEmitted.tipo === "NFCE" ? "Cupom 80mm" : "DANFSe"}
              </a>
              <a className="btn btn-secondary" href={api.xmlUrl(lastEmitted.id)} target="_blank" rel="noreferrer">
                Baixar XML Assinado
              </a>
            </div>
          )}
        </div>
      )}
      {error && (
        <div className="alert-err" role="alert">
          {error}
        </div>
      )}

      {tab === "dashboard" && (
        <div>
          <div className="grid-4">
            <div className="kpi">
              <div className="kpi-label">Faturamento Autorizado</div>
              <div className="kpi-value">{brl(summary?.total_faturado ?? 0)}</div>
            </div>
            <div className="kpi">
              <div className="kpi-label">NFS-e / NFC-e Ativas</div>
              <div className="kpi-value">
                {summary?.qtd_nfse ?? 0} / {summary?.qtd_nfce ?? 0}
              </div>
            </div>
            <div className="kpi">
              <div className="kpi-label">CBS + IBS + IS</div>
              <div className="kpi-value">
                {brl((summary?.total_cbs ?? 0) + (summary?.total_ibs ?? 0) + (summary?.total_is ?? 0))}
              </div>
            </div>
            <div className="kpi">
              <div className="kpi-label">Carga Tributária Média</div>
              <div className="kpi-value">{(summary?.carga_media_pct ?? 0).toFixed(2)}%</div>
            </div>
          </div>

          <div className="card">
            <h2 style={{ marginTop: 0 }}>Composição Tributária Consolidada</h2>
            <div className="grid-4">
              <div className="kpi">
                <div className="kpi-label">CBS (Federal)</div>
                <div className="kpi-value">{brl(summary?.total_cbs ?? 0)}</div>
              </div>
              <div className="kpi">
                <div className="kpi-label">IBS (Estados/Municípios)</div>
                <div className="kpi-value">{brl(summary?.total_ibs ?? 0)}</div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Imposto Seletivo (IS)</div>
                <div className="kpi-value">{brl(summary?.total_is ?? 0)}</div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Legado (ISS / ICMS)</div>
                <div className="kpi-value">{brl(summary?.total_legado ?? 0)}</div>
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === "nfse" && (
        <form className="card" onSubmit={handleEmitNFSe}>
          <h2 style={{ marginTop: 0 }}>Nova NFS-e — Padrão Nacional (DPS + IBSCBS)</h2>
          {servicosCatalogo.length > 0 && (
            <div style={{ marginBottom: 14, display: "flex", gap: 8, flexWrap: "wrap" }}>
              {servicosCatalogo.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className="btn btn-secondary"
                  onClick={() =>
                    setNfseForm({
                      ...nfseForm,
                      codigo_servico: s.ncm_ou_cserv,
                      descricao: s.descricao,
                      valor_servico: s.valor_unitario,
                    })
                  }
                >
                  Usar: {s.descricao} ({brl(s.valor_unitario)})
                </button>
              ))}
            </div>
          )}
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
          <h2 style={{ marginTop: 0 }}>PDV — Cupom Fiscal Eletrônico (NFC-e Modelo 65)</h2>
          {produtosCatalogo.length > 0 && (
            <div style={{ marginBottom: 14, display: "flex", gap: 8, flexWrap: "wrap" }}>
              {produtosCatalogo.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className="btn btn-secondary"
                  onClick={() =>
                    setItens([
                      ...itens,
                      {
                        codigo: p.codigo,
                        descricao: p.descricao,
                        ncm: p.ncm_ou_cserv,
                        quantidade: 1,
                        valor_unitario: p.valor_unitario,
                        aliquota_is: p.aliquota_is,
                      },
                    ])
                  }
                >
                  + {p.descricao} ({brl(p.valor_unitario)})
                </button>
              ))}
            </div>
          )}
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
            <label>
              Desconto (R$)
              <input
                type="number"
                step="0.01"
                min="0"
                value={nfceHeader.desconto}
                onChange={(e) => setNfceHeader({ ...nfceHeader, desconto: Number(e.target.value) })}
              />
            </label>
            <label>
              Valor Recebido (R$ — 0 = exato)
              <input
                type="number"
                step="0.01"
                min="0"
                value={nfceHeader.valor_pago}
                onChange={(e) => setNfceHeader({ ...nfceHeader, valor_pago: Number(e.target.value) })}
              />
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
                <th>IS</th>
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
                      style={{ width: 92 }}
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
                      style={{ width: 68 }}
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

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 16, flexWrap: "wrap", gap: 12 }}>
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
              <div>
                <strong>Líquido: {brl(totalLiquidoCupom)}</strong>
                {trocoCupom > 0 && <span style={{ marginLeft: 10, color: "var(--ok)" }}>Troco: {brl(trocoCupom)}</span>}
              </div>
              <button className="btn" type="submit">Emitir Cupom NFC-e</button>
            </div>
          </div>
        </form>
      )}

      {tab === "docs" && (
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Documentos Fiscais & Eventos</h2>
          <div className="grid-4" style={{ marginBottom: 14 }}>
            <label>
              Buscar (Nº, Chave ou Destinatário)
              <input value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="Ex: Cliente ou 5326..." />
            </label>
            <label>
              Tipo
              <select value={filterTipo} onChange={(e) => setFilterTipo(e.target.value)}>
                <option value="">Todos</option>
                <option value="NFSE">NFS-e</option>
                <option value="NFCE">NFC-e</option>
              </select>
            </label>
            <label>
              Status
              <select value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
                <option value="">Todos</option>
                <option value="AUTORIZADA">Autorizada</option>
                <option value="CANCELADA">Cancelada</option>
              </select>
            </label>
          </div>

          {docs.length === 0 ? (
            <p style={{ color: "var(--muted)" }}>Nenhum documento encontrado para os filtros atuais.</p>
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
                      <button type="button" className="btn btn-secondary" onClick={() => handleOpenDetails(d.id)}>
                        Eventos / CC-e
                      </button>
                      <a className="btn btn-secondary" href={api.danfeUrl(d.id)} target="_blank" rel="noreferrer">
                        {d.tipo === "NFCE" ? "Cupom" : "DANFSe"}
                      </a>
                      <a className="btn btn-secondary" href={api.xmlUrl(d.id)} target="_blank" rel="noreferrer">
                        XML
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {selectedDoc && (
            <div className="card" style={{ marginTop: 16, background: "var(--surface-2)" }}>
              <h3 style={{ marginTop: 0 }}>
                Trilha de Eventos — {selectedDoc.tipo} #{selectedDoc.numero} ({selectedDoc.status})
              </h3>
              <div className="mono" style={{ marginBottom: 8 }}>Chave: {selectedDoc.chave_acesso}</div>
              <ul>
                {(selectedDoc.eventos ?? []).map((ev) => (
                  <li key={ev.id}>
                    <strong>#{ev.sequencia} {ev.tipo_evento}</strong> ({ev.criado_em.slice(0, 19)}): {ev.descricao}
                  </li>
                ))}
              </ul>
              {selectedDoc.status === "AUTORIZADA" && (
                <div style={{ marginTop: 12 }}>
                  <label>
                    Texto da Carta de Correção ou Motivo de Cancelamento (mín. 15 caracteres)
                    <input
                      value={eventText}
                      onChange={(e) => setEventText(e.target.value)}
                      placeholder="Ex.: Correção de dados cadastrais ou erro de digitação..."
                    />
                  </label>
                  <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
                    <button type="button" className="btn" onClick={handleRegisterCCe}>
                      Registrar CC-e
                    </button>
                    <button type="button" className="btn btn-danger" onClick={handleCancelSelected}>
                      Cancelar Documento
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "cadastros" && (
        <div className="grid-2">
          <form className="card" onSubmit={handleCreateEmitente}>
            <h3 style={{ marginTop: 0 }}>Emitentes ({emitentes.length})</h3>
            <label>
              Razão Social
              <input value={newEmitente.razao_social} onChange={(e) => setNewEmitente({ ...newEmitente, razao_social: e.target.value })} required />
            </label>
            <label style={{ marginTop: 8 }}>
              CNPJ
              <input value={newEmitente.cnpj} onChange={(e) => setNewEmitente({ ...newEmitente, cnpj: e.target.value })} required />
            </label>
            <button className="btn" type="submit" style={{ marginTop: 10 }}>Salvar Emitente</button>
            <ul>
              {emitentes.map((em) => (
                <li key={em.id}>{em.razao_social} ({em.cnpj})</li>
              ))}
            </ul>
          </form>

          <form className="card" onSubmit={handleCreateCliente}>
            <h3 style={{ marginTop: 0 }}>Clientes ({clientes.length})</h3>
            <label>
              Nome / Razão Social
              <input value={newCliente.nome} onChange={(e) => setNewCliente({ ...newCliente, nome: e.target.value })} required />
            </label>
            <label style={{ marginTop: 8 }}>
              CPF ou CNPJ
              <input value={newCliente.documento} onChange={(e) => setNewCliente({ ...newCliente, documento: e.target.value })} required />
            </label>
            <button className="btn" type="submit" style={{ marginTop: 10 }}>Salvar Cliente</button>
            <ul>
              {clientes.map((cl) => (
                <li key={cl.id}>{cl.nome} ({cl.documento})</li>
              ))}
            </ul>
          </form>

          <form className="card" onSubmit={handleCreateCatalogo}>
            <h3 style={{ marginTop: 0 }}>Catálogo Produtos/Serviços ({catalogo.length})</h3>
            <label>
              Tipo
              <select value={newCatalogo.tipo} onChange={(e) => setNewCatalogo({ ...newCatalogo, tipo: e.target.value as "PRODUTO" | "SERVICO" })}>
                <option value="PRODUTO">Produto (NFC-e)</option>
                <option value="SERVICO">Serviço (NFS-e)</option>
              </select>
            </label>
            <label style={{ marginTop: 8 }}>
              Código
              <input value={newCatalogo.codigo} onChange={(e) => setNewCatalogo({ ...newCatalogo, codigo: e.target.value })} required />
            </label>
            <label style={{ marginTop: 8 }}>
              Descrição
              <input value={newCatalogo.descricao} onChange={(e) => setNewCatalogo({ ...newCatalogo, descricao: e.target.value })} required />
            </label>
            <label style={{ marginTop: 8 }}>
              Valor Unitário (R$)
              <input type="number" step="0.01" value={newCatalogo.valor_unitario} onChange={(e) => setNewCatalogo({ ...newCatalogo, valor_unitario: Number(e.target.value) })} required />
            </label>
            <button className="btn" type="submit" style={{ marginTop: 10 }}>Salvar no Catálogo</button>
          </form>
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
