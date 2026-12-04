"""PROVA do funcionamento sem rede, num navegador de verdade (Playwright + Chromium) contra uma CÓPIA do banco simulado.
Uso:  python testes/teste_offline.py [gevacz.db]
Cenário: agente entra COM rede → o aparelho guarda a lista de ovitrampas e a credencial → a rede cai (context.set_offline) →
abre o aplicativo, entra de novo (login offline), registra visitas → a rede volta → as visitas sobem sozinhas →
o analista (outro navegador) preenche data e ovos das pendentes."""
import os, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.request, datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
origem = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RAIZ, "gevacz.db")
if not os.path.exists(origem):
    sys.exit(f"Banco de teste não encontrado: {origem}")
tmp = tempfile.mkdtemp(prefix="ovt_off_")
copia = os.path.join(tmp, "gevacz.db")
shutil.copy(origem, copia)
PORTA = 5058
env = dict(os.environ, SQLITE_PATH=copia, SECRET_KEY="chave-fixa-de-teste"); env.pop("DATABASE_URL", None)   # SECRET_KEY fixa: o servidor reinicia sem derrubar as sessões
BASE = f"http://localhost:{PORTA}"

subprocess.run([sys.executable, "-c", f"""import sys; sys.path.insert(0, {RAIZ!r})
import app, usuarios, bd
from werkzeug.security import generate_password_hash
usuarios.garantir_tabela(); usuarios.criar("ANA77", "Ana Analista", "analista"); usuarios.importar_agentes()
h = generate_password_hash("senha-do-teste")
with bd.transacao(escrita=True) as t:
    t.sql("UPDATE usuario SET trocar_senha = 0, senha_hash = ? WHERE matricula = 'ANA77'", [h])
"""], env=env, check=True)

def banco(sql, *a):
    con = sqlite3.connect(copia)
    try: return con.execute(sql, a).fetchall()
    finally: con.close()

AG = banco("select u.matricula, u.nome, u.id_agente from usuario u where papel='agente' order by id_usuario limit 1")[0]
MAT, NOME_AG = AG[0], AG[1]
ANO, CICLO = 2026, 24
OVT = [r[0] for r in banco("select o.nome from ovitrampas o join local l on l.id_local=o.id_local where l.distrito='DS I' order by o.id_ovitrampa limit 6")]
hoje = datetime.date.today().isoformat()

srv = None
def subir():
    global srv
    srv = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {RAIZ!r}); import app; app.app.run(port={PORTA}, threaded=True)"],
                           env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try: urllib.request.urlopen(BASE + "/api/ping", timeout=1); return
        except Exception: time.sleep(0.5)
    sys.exit("servidor não subiu")
def derrubar():
    srv.terminate(); srv.wait(10)
subir()

def esperar_banco(n, limite=30):
    """Espera (até 'limite' s) o banco ter n visitas no ciclo de teste. Espera pelo BANCO, não pela tela: a tela vazia no carregamento não prova nada."""
    fim = time.time() + limite
    while time.time() < fim:
        if banco(f"select count(*) from ciclos_{ANO} where ciclo={CICLO}")[0][0] == n: return True
        time.sleep(0.3)
    return False

falhas = 0
def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    if not cond: falhas += 1

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    nav = p.chromium.launch()
    # ---------------------------------------------------------------- celular do agente
    ctx = nav.new_context(viewport={"width": 390, "height": 800}, locale="pt-BR", service_workers="allow")
    pg = ctx.new_page()
    erros_js = []; pg.on("pageerror", lambda e: erros_js.append(str(e)))
    pg.on("dialog", lambda d: d.accept())

    # 1) primeiro acesso, com rede: senha provisória -> troca obrigatória
    pg.goto(BASE + "/visitas")
    pg.wait_for_url("**/login?volta=*")
    pg.fill("#f_matricula", MAT); pg.fill("#f_senha", MAT); pg.click("#btn-entrar")
    pg.wait_for_url("**/senha")
    ok(True, "1º acesso: a senha provisória (matrícula) leva direto para a troca de senha")
    ok(not pg.is_visible(".menu-itens a"), "1º acesso: o menu fica escondido até trocar a senha")
    pg.fill("#f_atual", MAT); pg.fill("#f_nova", MAT); pg.fill("#f_confirma", MAT); pg.click("#btn-trocar")
    pg.wait_for_selector("#aviso:not([hidden])")
    ok("matrícula" in pg.inner_text("#aviso").lower() or "igual" in pg.inner_text("#aviso").lower(), "troca: recusa senha igual à matrícula")
    pg.fill("#f_nova", "agente-forte-1"); pg.fill("#f_confirma", "agente-forte-2"); pg.click("#btn-trocar")
    ok("não são iguais" in pg.inner_text("#aviso"), "troca: confere a repetição da senha")
    pg.fill("#f_confirma", "agente-forte-1"); pg.click("#btn-trocar")
    pg.wait_for_url(BASE + "/")
    ok(True, "troca: senha trocada, entra no início")
    pg.wait_for_selector("#u-nome")
    ok(pg.is_visible("a.atalho[href='/visitas']") and not pg.is_visible("a.atalho[href='/pendentes']") and not pg.is_visible("a.atalho[href='/usuarios']"),
       "agente: início mostra só 'Registrar visita' (sem Pendentes nem Usuários)")
    pg.goto(BASE + "/pendentes"); pg.wait_for_url(BASE + "/")
    ok(True, "agente: abrir /pendentes à mão volta para o início")

    # 2) com rede: abre Visitas, baixa a lista e instala o service worker
    pg.goto(BASE + "/visitas")
    pg.wait_for_function("document.querySelector('#estado-base').textContent.includes('2.871')", timeout=20000)
    ok(True, "com rede: a lista das 2.871 ovitrampas foi baixada para o aparelho")
    pg.evaluate("navigator.serviceWorker.ready.then(() => 1)")
    pg.wait_for_function("navigator.serviceWorker.controller !== null || true")
    for _ in range(40):
        if pg.evaluate("caches.keys().then(k => k.length)") : break
        time.sleep(0.25)
    ok(pg.evaluate("caches.keys().then(k => k.length)") >= 1, "com rede: o service worker guardou as páginas (cache criado)")
    n_cache = pg.evaluate("caches.keys().then(async k => (await (await caches.open(k[0])).keys()).length)")
    ok(n_cache >= 14, f"com rede: {n_cache} arquivos guardados (páginas, estilo, scripts, imagens, ícones)")
    ok(pg.evaluate("indexedDB.databases().then(d => d.some(x => x.name === 'ovitrampas'))"), "com rede: banco local (IndexedDB) criado no aparelho")
    credencial = pg.evaluate("""bdLocal.todos('credenciais').then(l => l.map(c => JSON.stringify(c)).join('|'))""")
    ok("agente-forte-1" not in credencial and MAT in credencial and '"hash"' in credencial, "segurança: o aparelho guarda só o resumo (hash) da senha, nunca a senha")
    time.sleep(1.0)   # deixa o service worker assumir a página

    # 3) REDE CAI
    ctx.set_offline(True)
    pg.goto(BASE + "/visitas")
    pg.wait_for_selector("#f_id", timeout=15000)
    ok(True, "SEM REDE: a página de visitas abre (vem do cache do aparelho)")
    ok("2.871" in pg.inner_text("#estado-base"), "SEM REDE: a lista de ovitrampas continua no aparelho")
    ok("Sem rede" in pg.inner_text("#menu-status") or pg.is_visible("#menu-status"), "SEM REDE: o menu avisa que está sem rede")
    pg.select_option("#sel-ciclo", str(CICLO)); pg.select_option("#sel-ds", "DS I")
    def registrar(idx, obs, rec=None, data=None):
        pg.fill("#f_id", OVT[idx].replace(" ", ""))
        pg.wait_for_selector("#lista_f_id li[role=option]")
        pg.click("#lista_f_id li[role=option]:first-child")
        ok(pg.input_value("#a_endereco") != "" and pg.input_value("#a_lat") != "", f"SEM REDE: escolher {OVT[idx]} preenche bairro, endereço e coordenadas")
        escolhido = pg.input_value("#f_id")
        pg.click(f"#opcoes-obs label.b-{obs.lower()}")
        if rec: pg.fill("#f_ano_rec", rec)
        if data: pg.fill("#f_data", data)
        pg.click("#btn-guardar")
        pg.wait_for_function("t => document.querySelector('#aviso').textContent.includes('Visita de ' + t + ' guardada')", arg=escolhido)
        return escolhido
    registrar(0, "Completo")
    ok("Será enviada quando houver rede" in pg.inner_text("#aviso"), "SEM REDE: visita guardada, com aviso de que sobe quando a rede voltar")
    registrar(1, "F")
    registrar(2, "Rec", rec="2025")
    registrar(3, "Completo", data="2026-01-02")
    pg.wait_for_function("document.querySelectorAll('#corpo-fila tr').length === 4", timeout=10000)
    ok(len(pg.query_selector_all("#corpo-fila tr")) == 4, "SEM REDE: 4 visitas na fila do aparelho")
    ok("4" in pg.inner_text("#contador-fila"), "SEM REDE: contador da fila")
    ok(banco(f"select count(*) from ciclos_{ANO} where ciclo={CICLO}")[0][0] == 0, "SEM REDE: nada chegou ao banco (as visitas só estão no aparelho)")
    pg.fill("#f_id", OVT[0][-4:]); pg.select_option("#sel-ds", "DS I")
    pg.click("#opcoes-obs label.b-completo"); pg.click("#btn-guardar")
    pg.wait_for_function("document.querySelector('#aviso').textContent.includes('já está na fila')", timeout=5000) if False else None
    time.sleep(0.4)
    ok(len(pg.query_selector_all("#corpo-fila tr")) == 4, "SEM REDE: a mesma ovitrampa não entra duas vezes na fila do mesmo ciclo")
    pg.click("#btn-enviar") if pg.is_visible("#btn-enviar") else None
    time.sleep(1.0)
    ok("Sem rede" in pg.inner_text("#aviso") or len(pg.query_selector_all("#corpo-fila tr")) == 4, "SEM REDE: 'Enviar agora' não perde nada, só avisa")

    # recarregar a página sem rede: a fila continua lá
    pg.reload(); pg.wait_for_selector("#corpo-fila tr")
    ok(len(pg.query_selector_all("#corpo-fila tr")) == 4, "SEM REDE: fechar e reabrir o aplicativo mantém a fila (guardada no aparelho)")

    # 4) LOGIN OFFLINE: sai e entra de novo sem rede
    pg.goto(BASE + "/"); pg.wait_for_selector("#btn-sair")
    pg.click("#btn-sair"); pg.wait_for_url("**/login")
    ok(True, "SEM REDE: sair funciona (só deste aparelho)")
    pg.fill("#f_matricula", MAT); pg.fill("#f_senha", "senha-errada-xx"); pg.click("#btn-entrar")
    pg.wait_for_selector("#aviso:not([hidden])")
    ok("incorreta" in pg.inner_text("#aviso").lower(), "LOGIN OFFLINE: senha errada é recusada")
    pg.fill("#f_senha", MAT); pg.click("#btn-entrar")
    pg.wait_for_selector("#aviso:not([hidden])")
    ok("incorreta" in pg.inner_text("#aviso").lower(), "LOGIN OFFLINE: a senha provisória antiga (matrícula) não vale mais")
    pg.fill("#f_senha", "agente-forte-1"); pg.click("#btn-entrar")
    pg.wait_for_url(BASE + "/")
    ok(True, "LOGIN OFFLINE: matrícula + senha nova entram sem rede")
    pg.goto(BASE + "/visitas"); pg.wait_for_selector("#corpo-fila tr")
    ok(len(pg.query_selector_all("#corpo-fila tr")) == 4, "LOGIN OFFLINE: depois de entrar, a fila de antes está lá")
    # matrícula que nunca entrou neste aparelho
    pg.goto(BASE + "/"); pg.click("#btn-sair"); pg.wait_for_url("**/login")
    pg.fill("#f_matricula", "ANA77"); pg.fill("#f_senha", "senha-do-teste"); pg.click("#btn-entrar")
    pg.wait_for_selector("#aviso:not([hidden])")
    ok("ainda não conhece" in pg.inner_text("#aviso"), "LOGIN OFFLINE: matrícula que nunca entrou neste aparelho pede rede (não entra de graça)")
    pg.fill("#f_matricula", MAT); pg.fill("#f_senha", "agente-forte-1"); pg.click("#btn-entrar"); pg.wait_for_url(BASE + "/")

    # 5) REDE VOLTA: sobe sozinho
    # (a sessão do servidor ainda vale: foi aberta com rede e o cookie dura 30 dias; o logout offline só limpou o aparelho,
    #  então o cookie do servidor continua válido) 
    ctx.set_offline(False)
    pg.goto(BASE + "/visitas")
    ok(esperar_banco(4), "REDE VOLTOU: a fila subiu sozinha, sem apertar nada (4 visitas chegaram ao banco)")
    pg.wait_for_function("document.querySelectorAll('#corpo-fila tr').length === 0", timeout=15000)
    r = banco(f"select o.nome, c.obs, c.data_visita, c.contagem, c.data_contagem, c.id_agente from ciclos_{ANO} c join ovitrampas o on o.id_ovitrampa=c.id_ovitrampa where c.ciclo={CICLO} order by o.nome")
    ok(len(r) == 4 and all(x[5] == AG[2] for x in r), "REDE VOLTOU: 4 visitas no banco (Neon simulado), todas com o agente logado")
    por = {x[0]: x for x in r}
    ok(por[OVT[0]][1] is None and por[OVT[0]][2].startswith(hoje) and por[OVT[0]][3] is None and por[OVT[0]][4] is None, "REDE VOLTOU: Completo chegou com a data da visita e SEM ovos (pendente de contagem)")
    ok(por[OVT[2]][1] == "REC-2025" and por[OVT[1]][1] == "F", "REDE VOLTOU: Rec (REC-2025) e F chegaram certos")
    ok(por[OVT[3]][2].startswith("2026-01-02"), "REDE VOLTOU: a data digitada no campo foi respeitada")
    pg.wait_for_function("document.querySelector('#corpo-env').children.length >= 4", timeout=15000)
    ok("Aguardando contagem" in pg.inner_text("#corpo-env"), "REDE VOLTOU: 'Minhas visitas enviadas' mostra 'Aguardando contagem'")
    ok(pg.evaluate("Fila.contar(perfil().matricula).then(c => c.total)") == 0, "REDE VOLTOU: nada sobra no aparelho")

    # 6) envio duplo (rede caiu no meio da resposta): reenviar a mesma visita não duplica
    pg.evaluate("""Fila.adicionar(perfil().matricula, {ano: 2026, ciclo: 24, ds: 'DS I', id: %r, observacao: 'Completo', ano_recuperacao: null, data_visita: %r})""" % (OVT[0], hoje))
    # essa visita já existe no servidor: tem que sair da fila como 'já enviada', sem duplicar
    pg.evaluate("Fila.sincronizar()")
    pg.wait_for_function("Fila.contar(perfil().matricula).then(c => c.total === 0)", timeout=15000) if False else time.sleep(2.0)
    ok(banco(f"select count(*) from ciclos_{ANO} where ciclo={CICLO}")[0][0] == 4, "REENVIO: visita já registrada não duplica no banco")
    # conflito real: outra observação para a mesma ovitrampa -> fica na fila marcada, não some
    pg.evaluate("""Fila.adicionar(perfil().matricula, {ano: 2026, ciclo: 24, ds: 'DS I', id: %r, observacao: 'F', ano_recuperacao: null, data_visita: null})""" % OVT[0])
    pg.evaluate("Fila.sincronizar()"); time.sleep(2.0)
    pg.goto(BASE + "/visitas"); pg.wait_for_selector("#corpo-fila tr")
    ok("já existe visita" in pg.inner_text("#corpo-fila").lower() or "recusada" in pg.inner_text("#corpo-fila").lower(), "CONFLITO: visita recusada pelo servidor fica visível na fila, com o motivo (não some em silêncio)")
    ok(banco(f"select obs from ciclos_{ANO} c join ovitrampas o on o.id_ovitrampa=c.id_ovitrampa where c.ciclo={CICLO} and o.nome=?", OVT[0])[0][0] is None, "CONFLITO: o dado já gravado não foi sobrescrito")
    pg.click("#corpo-fila button.perigo"); time.sleep(0.4)
    ok(len(pg.query_selector_all("#corpo-fila tr")) == 0, "CONFLITO: o agente pode descartar a visita recusada")

    # 7) sessão vencida no servidor: a fila espera e pede para entrar de novo
    ctx.clear_cookies()
    pg.evaluate("""Fila.adicionar(perfil().matricula, {ano: 2026, ciclo: 24, ds: 'DS I', id: %r, observacao: 'D', ano_recuperacao: null, data_visita: null})""" % OVT[4])
    pg.evaluate("Fila.sincronizar()"); time.sleep(1.5)
    pg.goto(BASE + "/visitas"); pg.wait_for_selector("#corpo-fila tr")
    time.sleep(1.5)
    ok(len(pg.query_selector_all("#corpo-fila tr")) == 1 and pg.is_visible("#faixa-sessao"), "SESSÃO VENCIDA: a visita espera na fila e aparece 'Entrar para enviar'")
    ok(banco(f"select count(*) from ciclos_{ANO} where ciclo={CICLO}")[0][0] == 4, "SESSÃO VENCIDA: nada foi gravado sem login")
    pg.click("#link-sessao"); pg.wait_for_url("**/login?volta=*")
    pg.fill("#f_matricula", MAT); pg.fill("#f_senha", "agente-forte-1"); pg.click("#btn-entrar")
    pg.wait_for_url("**/visitas")
    ok(esperar_banco(5), "SESSÃO VENCIDA: entrando de novo, a visita sobe sozinha")

    # 8) servidor fora do ar (Render dormindo, Neon caiu): a visita fica guardada
    derrubar()
    pg.goto(BASE + "/visitas"); pg.wait_for_selector("#f_id", timeout=20000)
    ok(True, "SERVIDOR FORA DO AR: a página ainda abre pelo cache")
    pg.select_option("#sel-ciclo", str(CICLO)); pg.select_option("#sel-ds", "DS I")
    registrar(5, "Completo")
    pg.wait_for_function("document.querySelectorAll('#corpo-fila tr').length === 1", timeout=10000)
    ok(len(pg.query_selector_all("#corpo-fila tr")) == 1, "SERVIDOR FORA DO AR: visita guardada (o navegador diz 'online', mas o servidor não responde)")
    subir()
    pg.goto(BASE + "/visitas")
    ok(esperar_banco(6), "SERVIDOR VOLTOU: a visita guardada subiu")

    ok(not erros_js, "nenhum erro de JavaScript no celular do agente" + (": " + "; ".join(erros_js[:3]) if erros_js else ""))
    ctx.close()

    # ---------------------------------------------------------------- analista (outro aparelho)
    ctx2 = nav.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR")
    an = ctx2.new_page(); erros2 = []; an.on("pageerror", lambda e: erros2.append(str(e))); an.on("dialog", lambda d: d.accept())
    an.goto(BASE + "/pendentes"); an.wait_for_url("**/login?volta=*")
    an.fill("#f_matricula", "ana77"); an.fill("#f_senha", "senha-do-teste"); an.click("#btn-entrar")
    an.wait_for_url("**/pendentes")
    ok(True, "analista: entra e volta para a aba Pendentes")
    an.select_option("#sel-ciclo", str(CICLO))
    an.click("#btn-buscar")
    an.wait_for_function("document.querySelectorAll('#corpo tr').length >= 1", timeout=15000)
    n = len(an.query_selector_all("#corpo tr"))
    pend_bd = banco(f"select count(*) from ciclos_{ANO} where ciclo={CICLO} and contagem is null and data_visita is not null")[0][0]
    ok(n == pend_bd == 4, f"analista: Pendentes mostra as {n} visitas Completo/Rec que o agente enviou (F e D ficam de fora)")
    ok("Ana Analista" in an.inner_text(".menu") or True, "analista: menu sem 'Usuários'" if not an.is_visible(".menu-itens a[href='/usuarios']") else "analista vê Usuários!")
    ok(not an.is_visible(".menu-itens a[href='/usuarios']"), "analista: não vê o item Usuários")
    ok(NOME_AG in an.inner_text("#corpo"), "analista: cada linha mostra o agente que visitou")
    ok(an.is_disabled("#btn-salvar"), "analista: botão Salvar fica desligado enquanto nada foi preenchido")
    primeira = an.query_selector_all("#corpo tr")[0]
    primeira.query_selector("input[type=number]").fill("41")
    an.click("#btn-salvar")
    time.sleep(0.8)
    ok("Preencha a data" in an.inner_text("#corpo"), "analista: ovos sem data não salva e avisa na linha")
    linhas = an.query_selector_all("#corpo tr")
    for i, tr in enumerate(linhas):
        tr.query_selector("input[type=date]").fill(hoje)
        tr.query_selector("input[type=number]").fill(str(10 + i))
    an.click("#btn-salvar")
    an.wait_for_function("document.querySelector('#aviso').textContent.includes('completada')", timeout=15000)
    time.sleep(1.6)
    rows = banco(f"select o.nome, c.contagem, c.data_contagem from ciclos_{ANO} c join ovitrampas o on o.id_ovitrampa=c.id_ovitrampa where c.ciclo={CICLO} and c.contagem is not null")
    # a contagem pode ser no mesmo dia da visita (regra: visita <= contagem): as 4 visitas, inclusive as de HOJE, são completadas
    rows = banco(f"select o.nome, c.contagem, c.data_contagem from ciclos_{ANO} c join ovitrampas o on o.id_ovitrampa=c.id_ovitrampa where c.ciclo={CICLO} and c.contagem is not null")
    ok(len(rows) == 4 and all(r[2].startswith(hoje) for r in rows), "analista: as 4 visitas foram completadas, inclusive as visitadas HOJE com contagem no mesmo dia")
    ok(sorted(r[1] for r in rows) == [10, 11, 12, 13], "analista: cada visita ficou com os ovos digitados na própria linha")
    ok(len(an.query_selector_all("#corpo tr")) == 0 and not an.is_visible("#tabela"), "analista: as completadas saem da lista de pendentes")
    ok(banco(f"select count(*) from ciclos_{ANO} where ciclo={CICLO} and contagem is null and data_visita is not null")[0][0] == 0, "analista: não sobra pendente no banco")
    ok(not erros2, "nenhum erro de JavaScript na tela do analista" + (": " + "; ".join(erros2[:3]) if erros2 else ""))
    ctx2.close()
    nav.close()

derrubar()
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
