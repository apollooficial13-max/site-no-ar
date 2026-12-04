// Funções compartilhadas pelas páginas.
const API = "/api";
const $ = id => document.getElementById(id);
const semAcento = t => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toUpperCase();
const chaveAgente = t => t.trim().replace(/\s+/g, " ").toUpperCase();
const chaveId = t => t.replace(/\s+/g, "").toUpperCase();

function mensagem(el, texto, tipo) { el.textContent = texto; el.className = tipo || ""; }

// ---- Quem está usando (guardado no aparelho para funcionar sem rede) ----
const CHAVE_PERFIL = "ovt_perfil";
let _perfilMemoria = null;
function perfil() {
  try { const v = localStorage.getItem(CHAVE_PERFIL); if (v) return JSON.parse(v); } catch (e) { /* sem armazenamento */ }
  return _perfilMemoria;
}
function guardarPerfil(p) {
  _perfilMemoria = p;
  try { localStorage.setItem(CHAVE_PERFIL, JSON.stringify(p)); } catch (e) { /* segue só em memória */ }
}
function limparPerfil() {
  _perfilMemoria = null;
  try { localStorage.removeItem(CHAVE_PERFIL); } catch (e) { /* nada */ }
}
// Páginas protegidas chamam isto no começo: sem login vai para /login; papel errado volta para o início. Devolve o perfil ou null.
function exigirLogin(papeis) {
  const p = perfil();
  if (!p) { location.replace("/login?volta=" + encodeURIComponent(location.pathname + location.search)); return null; }
  if (papeis && !papeis.includes(p.papel)) { location.replace("/"); return null; }
  return p;
}
// Elementos com data-papeis="analista admin" só aparecem para esses papéis.
function aplicarPapeis() {
  const p = perfil();
  document.querySelectorAll("[data-papeis]").forEach(el => {
    el.hidden = !(p && el.dataset.papeis.split(" ").includes(p.papel));
  });
}

// ---- Chamadas à API ----
// Erros trazem: .rede (sem conexão ou servidor fora do ar), .status, .resposta. Sessão vencida leva ao /login,
// a não ser que a chamada peça opcoes.semRedirecionar.
async function http(url, metodo, corpo, opcoes) {
  opcoes = opcoes || {};
  const ctl = new AbortController();
  const limite = setTimeout(() => ctl.abort(), opcoes.limite || 20000);
  let r;
  try {
    r = await fetch(url, {
      method: metodo,
      headers: { "Content-Type": "application/json", "X-Requested-With": "ovitrampas" },
      body: corpo ? JSON.stringify(corpo) : undefined,
      credentials: "same-origin",
      signal: ctl.signal,
    });
  } catch (e) {
    const err = new Error("Sem conexão com o servidor.");
    err.rede = true;
    throw err;
  } finally {
    clearTimeout(limite);
  }
  const resposta = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(resposta.erro || "Não foi possível falar com o servidor.");
    err.status = r.status; err.resposta = resposta;
    if ([502, 503, 504].includes(r.status) && !resposta.erro) { err.rede = true; err.message = "O servidor está indisponível agora."; }
    if (r.status === 401 && resposta.sessao === false && !opcoes.semRedirecionar) {
      limparPerfil();
      location.replace("/login?volta=" + encodeURIComponent(location.pathname + location.search));
    }
    if (r.status === 403 && resposta.trocar_senha && location.pathname !== "/senha") location.replace("/senha");
    throw err;
  }
  return resposta;
}


// ---- Ícones (desenhos simples, só com traços) ----
const ICONES = {
  inicio: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
  ovitrampa: '<path d="M4 7h16"/><path d="M6 7l1.5 13h9L18 7"/><path d="M9 4h6"/>',
  visitas: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>',
  pessoas: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.5 3-6 6.5-6s6.5 2.5 6.5 6"/><path d="M16 4.5a3.5 3.5 0 010 7M18 14.5c2 .7 3.5 2.7 3.5 5.5"/>',
  calendario: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  seta: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  banco: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  gota: '<path d="M12 3c4 4.5 6 7.5 6 10.5a6 6 0 01-12 0C6 10.5 8 7.5 12 3z"/>',
  mais: '<path d="M12 5v14M5 12h14"/>',
  tag: '<path d="M3 3h8.5l9 9a2 2 0 010 2.8l-5.7 5.7a2 2 0 01-2.8 0l-9-9V3z"/><circle cx="7.5" cy="7.5" r="1.3"/>',
  pin: '<path d="M12 21s7-5.6 7-11a7 7 0 10-14 0c0 5.4 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
  prancheta: '<path d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2"/><rect x="9" y="3" width="6" height="4" rx="1"/><path d="M9 12h.01M12.5 12H16M9 16h.01M12.5 16H16"/>',
  alvo: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.3"/>',
  calendario_vazio: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M9.5 15.5h5"/>',
  lupa: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
  relogio: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  sair: '<path d="M9 4H6a2 2 0 00-2 2v12a2 2 0 002 2h3M16 8l4 4-4 4M20 12H9"/>',
  nuvem: '<path d="M7 18a4 4 0 01-.5-7.97A6 6 0 0118 9.5 4.25 4.25 0 0117.5 18H7z"/>',
  chave: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',
};
function icone(nome) {
  return '<svg class="i" viewBox="0 0 24 24" aria-hidden="true">' + (ICONES[nome] || "") + "</svg>";
}
// Elementos com data-icone="nome" ganham o desenho correspondente.
function aplicarIcones() {
  document.querySelectorAll("[data-icone]").forEach(el => { el.innerHTML = icone(el.dataset.icone.replace(/-/g, "_")); });
}

// ---- Menu lateral (no celular vira a barra de baixo), de acordo com o papel de quem entrou ----
const PAGINAS_POR_PAPEL = {
  agente: [["/", "Início", "inicio"], ["/visitas", "Visitas", "visitas"]],
  analista: [["/", "Início", "inicio"], ["/pendentes", "Pendentes", "relogio"], ["/coleta", "Ciclos", "visitas"], ["/cadastro", "Ovitrampas", "ovitrampa"]],
  admin: [["/", "Início", "inicio"], ["/pendentes", "Pendentes", "relogio"], ["/coleta", "Ciclos", "visitas"], ["/cadastro", "Ovitrampas", "ovitrampa"], ["/usuarios", "Usuários", "pessoas"]],
};
function montarMenu() {
  const menu = $("menu");
  if (!menu) return;
  const p = perfil();
  const paginas = PAGINAS_POR_PAPEL[p && p.papel] || [];
  const atual = location.pathname.replace(/\/$/, "") || "/";
  menu.innerHTML = '<a class="marca" href="/"><span class="logo"><img src="/img/logo-pino.webp" alt="Logotipo: pino sobre um mapa" width="44" height="44"></span><span><strong>Ovitrampas</strong>'
    + '<small>Controle do Aedes aegypti</small></span></a>'
    + '<nav class="menu-itens" aria-label="Páginas">'
    + paginas.map(([rota, nome, ic]) => '<a href="' + rota + '"' + (rota === atual ? ' aria-current="page"' : "") + ">"
        + icone(ic) + "<span>" + nome + "</span></a>").join("")
    + '</nav><div class="menu-rodape"><span class="ponto" id="menu-ponto"></span><span><span id="menu-status">Verificando...</span>'
    + '<small id="menu-fila" class="menu-fila"></small></span></div>';
}

// Mostra no menu se há rede (o servidor responde) e, no cartão da página principal (#card-banco) e num alerta (#alerta-status), o estado do banco.
async function verificarServidor() {
  let online = false;
  try { await http(API + "/ping", "GET", null, { limite: 6000 }); online = true; } catch (e) { /* sem rede */ }
  if ($("menu-status")) {
    $("menu-status").textContent = online ? "Online" : "Sem rede";
    $("menu-ponto").className = "ponto " + (online ? "ok" : "erro");
  }
  let st = null, falha = "";
  if (online && ($("card-banco") || $("alerta-status"))) {
    try { st = await http(API + "/status", "GET"); } catch (e) { falha = e.message; }
  } else if (!online) {
    falha = "Sem rede: o banco de dados só responde quando há conexão.";
  }
  const ok = !!(st && st.ok);
  const card = $("card-banco");
  if (card) {
    card.className = "status-card " + (ok ? "ok" : "erro");
    card.querySelector(".ponto").className = "ponto " + (ok ? "ok" : "erro");
    card.querySelector("strong").textContent = ok ? st.banco : "Banco de dados";
    card.querySelector("small").textContent = ok ? "Conectado" : ((st && st.erro) || falha);
  }
  const alerta = $("alerta-status");
  if (alerta) {
    alerta.hidden = ok;
    alerta.textContent = ok ? "" : ((st && st.erro) || falha);
  }
  return st;
}

montarMenu();
aplicarIcones();
aplicarPapeis();

// ---- Campo de busca com lista de sugestões (usado no Id da ovitrampa e no agente) ----
// opcoes: buscar(texto) -> {itens, total}; rotulo(item); texto(item); escolheu(item); digitou(); saiu()
function criarBusca(input, opcoes) {
  const wrap = document.createElement("div");
  wrap.className = "busca";
  const lista = document.createElement("ul");
  lista.className = "sugestoes"; lista.id = "lista_" + input.id; lista.hidden = true;
  lista.setAttribute("role", "listbox"); lista.setAttribute("aria-label", opcoes.titulo);
  input.type = "text"; input.autocomplete = "off"; input.spellcheck = false;
  input.setAttribute("role", "combobox"); input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", lista.id); input.setAttribute("aria-expanded", "false");
  wrap.append(input, lista);

  let itens = [], ativo = -1, pedido = 0, espera = null;

  const fechar = () => {
    lista.hidden = true; ativo = -1;
    input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
  };
  const marcar = i => {
    ativo = i;
    [...lista.children].forEach((li, n) => li.setAttribute("aria-selected", n === i ? "true" : "false"));
    if (i >= 0) { input.setAttribute("aria-activedescendant", lista.id + "_" + i); lista.children[i].scrollIntoView({ block: "nearest" }); }
  };
  const escolher = i => {
    if (!itens[i]) return;
    input.value = opcoes.texto(itens[i]);
    fechar();
    opcoes.escolheu(itens[i]);
  };
  const aviso = texto => {
    lista.replaceChildren();
    const li = document.createElement("li");
    li.className = "nada"; li.textContent = texto;
    lista.append(li);
    lista.hidden = false;
    input.setAttribute("aria-expanded", "true");
  };
  function desenhar(total) {
    if (!itens.length) { aviso(opcoes.vazio); return; }
    lista.replaceChildren();
    itens.forEach((item, i) => {
      const li = document.createElement("li");
      li.id = lista.id + "_" + i; li.setAttribute("role", "option"); li.setAttribute("aria-selected", "false");
      li.textContent = opcoes.rotulo(item);
      li.addEventListener("pointerdown", ev => { ev.preventDefault(); escolher(i); });  // antes do campo perder o foco
      lista.append(li);
    });
    if (total > itens.length) {
      const li = document.createElement("li");
      li.className = "nada"; li.textContent = "Mostrando " + itens.length + " de " + total + ". Digite mais para refinar.";
      lista.append(li);
    }
    lista.hidden = false; ativo = -1;
    input.setAttribute("aria-expanded", "true");
  }
  async function pesquisar() {
    const texto = input.value.trim();
    const meu = ++pedido;
    if (!texto) { itens = []; fechar(); return; }
    let r;
    try { r = await opcoes.buscar(texto); }
    catch (e) { if (meu === pedido) aviso(e.message); return; }
    if (meu !== pedido || document.activeElement !== input) return;   // resposta antiga, ou a pessoa já saiu do campo
    itens = r.itens;
    desenhar(r.total ?? r.itens.length);
  }

  input.addEventListener("input", () => {
    opcoes.digitou();
    clearTimeout(espera);
    espera = setTimeout(pesquisar, opcoes.espera);
  });
  input.addEventListener("focus", () => { if (input.value.trim() && lista.hidden) pesquisar(); });
  input.addEventListener("keydown", ev => {
    const aberta = !lista.hidden && itens.length > 0;
    if (ev.key === "ArrowDown") { ev.preventDefault(); if (!aberta) pesquisar(); else marcar((ativo + 1) % itens.length); }
    else if (ev.key === "ArrowUp" && aberta) { ev.preventDefault(); marcar((ativo - 1 + itens.length) % itens.length); }
    else if (ev.key === "Enter" && aberta && (ativo >= 0 || itens.length === 1)) { ev.preventDefault(); escolher(ativo >= 0 ? ativo : 0); }
    else if (ev.key === "Escape" && !lista.hidden) { ev.preventDefault(); fechar(); }
  });
  input.addEventListener("blur", () => { clearTimeout(espera); fechar(); pedido++; opcoes.saiu(); });
  return wrap;
}
