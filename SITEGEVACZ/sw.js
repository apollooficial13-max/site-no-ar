/* Service worker: guarda as páginas e imagens do aplicativo no celular para abrir sem rede.
   A API (/api/) nunca passa por aqui: os dados ficam no banco local do aparelho (IndexedDB), geridos pelo offline.js.
   __VERSAO__ e __LISTA__ são preenchidos pelo servidor; a cada mudança nos arquivos a versão muda e o cache antigo é apagado. */
const CACHE = "ovt-__VERSAO__";
const LISTA = __LISTA__;

self.addEventListener("install", evento => {
  evento.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // um arquivo que falhe não impede os outros
    await Promise.all(LISTA.map(url => cache.add(new Request(url, { cache: "reload" })).catch(() => null)));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", evento => {
  evento.waitUntil((async () => {
    for (const nome of await caches.keys()) if (nome.startsWith("ovt-") && nome !== CACHE) await caches.delete(nome);
    await self.clients.claim();
  })());
});

// Rede primeiro (para pegar a versão nova quando há conexão); se demorar mais de 4 s ou falhar, usa a cópia guardada.
async function redeOuCopia(pedido) {
  const cache = await caches.open(CACHE);
  const rede = fetch(pedido).then(resposta => { if (resposta.ok) cache.put(pedido, resposta.clone()); return resposta; });
  rede.catch(() => null);
  try {
    return await Promise.race([rede, new Promise((_, rejeitar) => setTimeout(() => rejeitar(new Error("lento")), 4000))]);
  } catch (e) {
    const guardada = await cache.match(pedido, { ignoreSearch: true });
    return guardada || rede;
  }
}

self.addEventListener("fetch", evento => {
  const pedido = evento.request;
  const url = new URL(pedido.url);
  if (pedido.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname === "/sw.js") return;
  evento.respondWith(redeOuCopia(pedido));
});
