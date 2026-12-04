// Tudo o que faz o site funcionar sem rede: banco local (IndexedDB), login sem rede, lista de ovitrampas no aparelho,
// fila de visitas e envio automático ao servidor quando a rede volta. Carregado depois do comum.js.

// ---- Instala o aplicativo (service worker: guarda as páginas para abrir sem rede) ----
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => { /* sem HTTPS: segue sem cache */ }); });
}
// Pede ao navegador para não apagar os dados do aparelho (as visitas ainda não enviadas ficam lá).
if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => null);

// ---------------------------------------------------------------
// Banco local
// ---------------------------------------------------------------
const bdLocal = (() => {
  let abertura = null;
  const abrir = () => abertura || (abertura = new Promise((ok, falha) => {
    const r = indexedDB.open("ovitrampas", 1);
    r.onupgradeneeded = () => {
      const d = r.result;
      d.createObjectStore("credenciais", { keyPath: "matricula" });   // para entrar sem rede
      d.createObjectStore("fila", { keyPath: "uuid" });               // visitas ainda não enviadas (ou com problema)
      d.createObjectStore("base", { keyPath: "chave" });              // lista de ovitrampas
    };
    r.onsuccess = () => ok(r.result);
    r.onerror = () => { abertura = null; falha(r.error); };
  }));
  const executar = async (loja, modo, fazer) => {
    const d = await abrir();
    return new Promise((ok, falha) => {
      const t = d.transaction(loja, modo);
      const pedido = fazer(t.objectStore(loja));
      t.oncomplete = () => ok(pedido && pedido.result);
      t.onerror = () => falha(t.error);
      t.onabort = () => falha(t.error);
    });
  };
  return {
    pegar: (loja, chave) => executar(loja, "readonly", s => s.get(chave)),
    todos: loja => executar(loja, "readonly", s => s.getAll()),
    por: (loja, valor) => executar(loja, "readwrite", s => s.put(valor)),
    apagar: (loja, chave) => executar(loja, "readwrite", s => s.delete(chave)),
  };
})();

const normalizarMatricula = m => String(m || "").replace(/\s+/g, "").toUpperCase();
function avisarMudanca() { document.dispatchEvent(new CustomEvent("fila-mudou")); }

// ---------------------------------------------------------------
// Login sem rede
// Depois de entrar COM rede (e já com a senha trocada), o aparelho guarda um "resumo" da senha (PBKDF2 com sal), nunca a senha.
// Sem rede, a senha digitada é conferida contra esse resumo. O primeiro acesso e a troca de senha sempre exigem rede.
// ---------------------------------------------------------------
const Credencial = (() => {
  const b64 = bytes => btoa(String.fromCharCode(...bytes));
  const deB64 = texto => Uint8Array.from(atob(texto), c => c.charCodeAt(0));
  const ITERACOES = 150000;
  async function derivar(senha, sal, iteracoes) {
    const chave = await crypto.subtle.importKey("raw", new TextEncoder().encode(senha), "PBKDF2", false, ["deriveBits"]);
    const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: sal, iterations: iteracoes }, chave, 256);
    return b64(new Uint8Array(bits));
  }
  return {
    disponivel: () => !!(window.crypto && crypto.subtle && window.indexedDB),
    async guardar(usuario, senha) {
      if (!this.disponivel()) return false;
      const sal = crypto.getRandomValues(new Uint8Array(16));
      const hash = await derivar(senha, sal, ITERACOES);
      await bdLocal.por("credenciais", { matricula: normalizarMatricula(usuario.matricula), sal: b64(sal), iteracoes: ITERACOES, hash, usuario, guardada_em: Date.now() });
      return true;
    },
    async temCredencial(matricula) {
      try { return !!(await bdLocal.pegar("credenciais", normalizarMatricula(matricula))); } catch (e) { return false; }
    },
    // devolve o usuário se a senha confere; null se não confere ou não há credencial guardada
    async conferir(matricula, senha) {
      if (!this.disponivel()) return null;
      const c = await bdLocal.pegar("credenciais", normalizarMatricula(matricula));
      if (!c) return null;
      const hash = await derivar(senha, deB64(c.sal), c.iteracoes);
      return hash === c.hash ? c.usuario : null;
    },
  };
})();

// ---------------------------------------------------------------
// Lista de ovitrampas no aparelho
// ---------------------------------------------------------------
const Base = (() => {
  let memoria = null;
  const preparar = reg => { reg.itens.forEach(i => { i.k = chaveId(i.id); }); return reg; };
  return {
    async carregar() {
      if (memoria) return memoria;
      try { const reg = await bdLocal.pegar("base", "ovitrampas"); if (reg) memoria = preparar(reg); } catch (e) { /* sem banco local */ }
      return memoria;
    },
    // Com rede: baixa a lista (só se mudou). Devolve o registro guardado.
    async atualizar() {
      const atual = await this.carregar();
      const r = await http(API + "/base-offline" + (atual ? "?v=" + encodeURIComponent(atual.versao) : ""), "GET", null, { limite: 60000, semRedirecionar: true });
      if (r.igual && atual) return atual;
      const reg = {
        chave: "ovitrampas", versao: r.versao, baixada_em: Date.now(),
        itens: r.ovitrampas.map(a => ({ id: a[0], ds: a[1], bairro: a[2], area: a[3], endereco: a[4], latitude: a[5], longitude: a[6] })),
      };
      await bdLocal.por("base", reg);
      memoria = preparar(reg);
      return memoria;
    },
    // Procura pelo Id digitado (ignora espaços e maiúsculas), só no DS escolhido: primeiro os que começam igual.
    buscar(texto, ds, limite) {
      if (!memoria) return { itens: [], total: 0 };
      const q = texto.toUpperCase().replace(/[^A-Z0-9]/g, "");
      if (!q) return { itens: [], total: 0 };
      const achados = memoria.itens.filter(i => (!ds || i.ds === ds) && i.k.includes(q));
      achados.sort((a, b) => (b.k.startsWith(q) - a.k.startsWith(q)) || (a.id < b.id ? -1 : 1));
      return { itens: achados.slice(0, limite || 12), total: achados.length };
    },
    porId(id) { return memoria ? memoria.itens.find(i => i.k === chaveId(id)) || null : null; },
    _mem: () => memoria,
  };
})();

// ---------------------------------------------------------------
// Fila de visitas
// Estados: pendente (espera rede) · conflito (o servidor recusou: já existe visita) · erro (o servidor recusou por outro motivo)
// Visita enviada com sucesso sai da fila.
// ---------------------------------------------------------------
const Fila = (() => {
  let sincronizando = false;
  const novoCodigo = () => (crypto.randomUUID ? crypto.randomUUID() : "v" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10));
  const paraEnvio = i => ({ uuid: i.uuid, matricula: i.matricula, ano: i.ano, ciclo: i.ciclo, ds: i.ds, id: i.id, observacao: i.observacao,
                            ano_recuperacao: i.ano_recuperacao, data_visita: i.data_visita });
  return {
    async listar(matricula) {
      const m = normalizarMatricula(matricula);
      const todos = await bdLocal.todos("fila");
      return todos.filter(i => i.matricula === m).sort((a, b) => a.criado_em - b.criado_em);
    },
    async adicionar(matricula, dados) {
      const m = normalizarMatricula(matricula);
      const repetida = (await this.listar(m)).find(i => i.ano === dados.ano && i.ciclo === dados.ciclo && chaveId(i.id) === chaveId(dados.id));
      if (repetida) throw new Error("Esta ovitrampa já está na fila para o ciclo " + String(dados.ciclo).padStart(2, "0") + " de " + dados.ano + ".");
      const item = { ...dados, uuid: novoCodigo(), matricula: m, estado: "pendente", mensagem: "", criado_em: Date.now() };
      await bdLocal.por("fila", item);
      avisarMudanca();
      return item;
    },
    async descartar(uuid) { await bdLocal.apagar("fila", uuid); avisarMudanca(); },
    async tentarDeNovo(uuid) {
      const i = await bdLocal.pegar("fila", uuid);
      if (i) { i.estado = "pendente"; i.mensagem = ""; await bdLocal.por("fila", i); avisarMudanca(); }
    },
    async exportar(matricula) {
      const itens = await this.listar(matricula);
      const blob = new Blob([JSON.stringify({ gerado_em: new Date().toISOString(), matricula, visitas: itens }, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "visitas-na-fila-" + new Date().toISOString().slice(0, 10) + ".json";
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    },
    // Envia o que está pendente. Devolve {enviadas, restantes, parou}; parou: "rede" | "sessao" | "outra_conta" | "servidor" | undefined
    async sincronizar() {
      const p = perfil();
      if (!p || sincronizando) return { enviadas: 0, parou: p ? "ocupado" : "sessao" };
      sincronizando = true;
      let enviadas = 0, parou;
      try {
        const pendentes = (await this.listar(p.matricula)).filter(i => i.estado === "pendente");
        for (let n = 0; n < pendentes.length && !parou; n += 50) {
          const lote = pendentes.slice(n, n + 50);
          let r;
          try { r = await http(API + "/visitas/enviar", "POST", { itens: lote.map(paraEnvio) }, { semRedirecionar: true, limite: 40000 }); }
          catch (e) { parou = e.rede ? "rede" : (e.status === 401 ? "sessao" : (e.status === 403 && e.resposta && e.resposta.trocar_senha ? "senha" : "servidor")); break; }
          for (const res of r.resultados) {
            const item = lote.find(i => i.uuid === res.uuid);
            if (!item) continue;
            if (res.estado === "ok" || res.estado === "ja_enviado") { await bdLocal.apagar("fila", item.uuid); enviadas++; }
            else if (res.estado === "outra_conta") parou = "outra_conta";
            else { item.estado = res.estado === "conflito" ? "conflito" : "erro"; item.mensagem = res.mensagem; await bdLocal.por("fila", item); }
          }
        }
      } finally { sincronizando = false; avisarMudanca(); }
      const resultado = { enviadas, parou };
      document.dispatchEvent(new CustomEvent("sync-resultado", { detail: resultado }));   // a página mostra o que aconteceu
      return resultado;
    },
    async contar(matricula) {
      const lista = await this.listar(matricula);
      return { total: lista.length, pendentes: lista.filter(i => i.estado === "pendente").length, com_problema: lista.filter(i => i.estado !== "pendente").length };
    },
  };
})();

// ---------------------------------------------------------------
// Envio automático: ao abrir, quando a rede volta, ao voltar para o aplicativo e de tempos em tempos enquanto houver fila.
// ---------------------------------------------------------------
async function mostrarFilaNoMenu() {
  const p = perfil(), el = document.getElementById("menu-fila");
  if (!p || !el || !p.id_agente) return;
  try {
    const c = await Fila.contar(p.matricula);
    el.textContent = c.total ? c.pendentes + " na fila" + (c.com_problema ? " · " + c.com_problema + " com problema" : "") : "";
  } catch (e) { el.textContent = ""; }
}
document.addEventListener("fila-mudou", mostrarFilaNoMenu);

(function iniciarEnvioAutomatico() {
  const p = perfil();
  if (!p || !p.id_agente) return;
  const tentar = () => { if (navigator.onLine !== false) Fila.sincronizar().catch(() => null); };
  window.addEventListener("online", tentar);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") tentar(); });
  setInterval(async () => { try { if ((await Fila.contar(p.matricula)).pendentes) tentar(); } catch (e) { /* sem banco local */ } }, 45000);
  mostrarFilaNoMenu();
  tentar();
})();
