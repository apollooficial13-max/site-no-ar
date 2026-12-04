"""Testes das telas no navegador (Playwright + Chromium) contra uma CÓPIA do banco simulado.
Uso:  python testes/teste_telas.py [caminho/gevacz.db]      (precisa: pip install playwright && playwright install chromium)
O site não pede nada à internet: o teste falha se alguma página chamar um endereço externo."""
import os, re, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
origem = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RAIZ, "gevacz.db")
if not os.path.exists(origem):
    sys.exit(f"Banco de teste não encontrado: {origem}")
tmp = tempfile.mkdtemp(prefix="ovt_ui_")
copia = os.path.join(tmp, "gevacz.db")
shutil.copy(origem, copia)
PORTA = 5057
env = dict(os.environ, SQLITE_PATH=copia)
env.pop("DATABASE_URL", None)
# administrador de teste, já com senha própria
subprocess.run([sys.executable, "-c", f"""import sys; sys.path.insert(0, {RAIZ!r})
import app, usuarios, bd
from werkzeug.security import generate_password_hash
usuarios.garantir_tabela(); usuarios.criar("ADM1", "Administrador de Teste", "admin")
with bd.transacao(escrita=True) as t:
    t.sql("UPDATE usuario SET trocar_senha = 0, senha_hash = ? WHERE matricula = 'ADM1'", [generate_password_hash("senha-do-teste")])
"""], env=env, check=True)
srv = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {RAIZ!r}); import app; app.app.run(port={PORTA}, threaded=True)"],
                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
BASE = f"http://localhost:{PORTA}"
for _ in range(60):
    try: urllib.request.urlopen(BASE + "/api/config", timeout=1); break
    except Exception: time.sleep(0.5)

def banco(sql, *a):
    con = sqlite3.connect(copia)
    try: return con.execute(sql, a).fetchall()
    finally: con.close()

falhas = 0
def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    if not cond: falhas += 1

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    nav = p.chromium.launch()
    ctx = nav.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR")
    externos = []   # qualquer pedido que não vá para o próprio site
    ctx.on("request", lambda r: externos.append(r.url) if not r.url.startswith(("http://127.0.0.1", "http://localhost", "data:", "blob:")) else None)
    pg = ctx.new_page()
    erros_js = []
    pg.on("pageerror", lambda e: erros_js.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    if os.environ.get("TESTE_DEBUG"):
        pg.on("request", lambda r: print("REQ", r.method, r.url, r.post_data) if r.method != "GET" else None)
        pg.on("response", lambda r: print("RESP", r.status, r.url) if r.request.method != "GET" else None)

    # ---------------- entrada
    pg.goto(BASE + "/cadastro")
    pg.wait_for_url("**/login?volta=*")
    ok("%2Fcadastro" in pg.url, "login: página protegida manda para /login guardando para onde voltar")
    pg.fill("#f_matricula", "adm1"); pg.fill("#f_senha", "errada"); pg.click("#btn-entrar")
    pg.wait_for_selector("#aviso:not([hidden])")
    ok("incorret" in pg.inner_text("#aviso").lower() or "matrícula" in pg.inner_text("#aviso").lower(), "login: senha errada mostra aviso")
    pg.fill("#f_senha", "senha-do-teste"); pg.click("#btn-entrar")
    pg.wait_for_url("**/cadastro")
    ok(True, "login: entra e volta para a página que queria")
    pg.goto(BASE + "/")
    pg.wait_for_selector("#u-nome")
    ok("Administrador de Teste" in pg.inner_text("#u-nome"), "início: mostra quem entrou")
    ok(pg.is_visible("a[href='/usuarios']") and pg.is_visible("a[href='/pendentes']"), "início: admin vê Usuários e Pendentes")
    ok(not pg.is_visible("a.atalho[href='/visitas']"), "início: admin não vê 'Registrar visita' (é do agente)")

    # ---------------- início
    pg.goto(BASE + "/")
    pg.wait_for_function("document.querySelector('#kpi-ovitrampas').textContent.trim() !== '—'")
    ok(pg.inner_text("#kpi-ovitrampas") == "2.871" and pg.inner_text("#kpi-agentes") == "726", "início: indicadores (2.871 ovitrampas, 726 agentes)")
    ok("SQLite" in pg.inner_text("#card-banco") and "Conectado" in pg.inner_text("#card-banco"), "início: cartão do banco mostra conectado")
    ok(pg.inner_text("#kpi-visitas") not in ("—", ""), "início: visitas do último ciclo com dados")
    ok(len(pg.query_selector_all("#sel-ano option")) >= 3, "início: anos com dados no seletor")
    ok("/coleta?ano=" in pg.get_attribute("#atalho-coleta", "href"), "início: atalho leva ano e ciclo para as visitas")

    # ---------------- cadastro
    pg.goto(BASE + "/cadastro")
    pg.wait_for_function("document.querySelectorAll('#f_ds option').length > 8")
    ok(pg.is_disabled("#f_local"), "cadastro: bairro desabilitado até escolher o DS")
    pg.select_option("#f_ds", "DS III")
    ok(not pg.is_disabled("#f_local") and len(pg.query_selector_all("#f_local option")) == 18, "cadastro: bairros do DS III (17 + 'Selecione')")
    pg.fill("#f_id", "qwe1234")
    ok(pg.input_value("#f_id") == "QWE1234", "cadastro: letras do Id viram maiúsculas")
    pg.fill("#f_id", "rec1001"); pg.press("#f_id", "Tab")
    pg.wait_for_function("document.querySelector('#dica_id').textContent.includes('já está cadastrado')")
    ok("DS I" in pg.inner_text("#dica_id"), "cadastro: avisa que REC1001 já existe (e onde)")
    pg.fill("#f_id", "AB12"); pg.press("#f_id", "Tab")
    ok("3 letras e 4 números" in pg.inner_text("#dica_id") and "dica erro" in pg.get_attribute("#dica_id", "class"), "cadastro: formato errado avisa")
    pg.fill("#f_id", "QWE1234"); pg.press("#f_id", "Tab")
    pg.wait_for_function("document.querySelector('#dica_id').textContent.includes('disponível')")
    ok(True, "cadastro: Id livre aparece como disponível")
    pg.fill("#f_latitude", "-9.5"); pg.press("#f_latitude", "Tab")
    ok("fora da região" in pg.inner_text("#dica_latitude"), "cadastro: latitude fora do Recife avisa na hora")
    pg.fill("#f_longitude", "-34.5"); pg.press("#f_longitude", "Tab")
    ok("fora da região" in pg.inner_text("#dica_longitude"), "cadastro: longitude fora do Recife avisa na hora")
    pg.click("#btn-cadastrar")
    pg.wait_for_selector("#aviso.erro:not([hidden])")
    ok("bairro" in pg.inner_text("#aviso").lower() or "região" in pg.inner_text("#aviso"), "cadastro: faltando o bairro/dados -> erro do servidor em português")
    pg.wait_for_function("!document.querySelector('#btn-cadastrar').disabled")
    pg.select_option("#f_local", index=1)
    pg.fill("#f_endereco", "rua do teste, 1"); pg.fill("#f_latitude", "-8,06"); pg.fill("#f_longitude", "-34,89")
    pg.wait_for_timeout(600)   # o aviso rola a página suavemente; espera parar
    pg.click("#btn-cadastrar")
    try:
        pg.wait_for_selector("#aviso.ok:not([hidden])", timeout=8000)
    except Exception:
        print("DEBUG aviso:", pg.inner_text("#aviso"), "| local:", pg.input_value("#f_local"), "| ds:", pg.input_value("#f_ds"), "| erros_js:", erros_js, "| btn disabled:", pg.is_disabled("#btn-cadastrar"), "| id:", pg.input_value("#f_id"), "| lat:", pg.input_value("#f_latitude"))
        pg.on("console", lambda m: print("CONSOLE", m.text))
        print("ativo:", pg.evaluate("document.activeElement.id"), "| botao:", pg.evaluate("JSON.stringify(document.getElementById('btn-cadastrar').getBoundingClientRect())"),
              "| no ponto:", pg.evaluate("(() => { const r = document.getElementById('btn-cadastrar').getBoundingClientRect(); const e = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2); return e && (e.id || e.tagName + '.' + e.className); })()"),
              "| scrollY:", pg.evaluate("scrollY"), "| dlg:", pg.evaluate("document.querySelectorAll('dialog[open]').length"))
        pg.evaluate("document.getElementById('form-cadastro').requestSubmit()"); pg.wait_for_timeout(1500); print("depois do requestSubmit:", pg.inner_text("#aviso")); raise
    ok("QWE1234 cadastrada" in pg.inner_text("#aviso") and "DS III" in pg.inner_text("#aviso"), "cadastro: mensagem de sucesso mostra o Id e o DS")
    ok(pg.input_value("#f_ds") == "DS III" and pg.input_value("#f_local") != "" and pg.input_value("#f_id") == "" and pg.input_value("#f_endereco") == "", "cadastro: mantém DS/bairro e limpa o resto")
    ok(banco("select count(*) from ovitrampas where nome='QWE1234' and latitude=-8.06 and longitude=-34.89")[0][0] == 1, "cadastro: gravado no banco")
    pg.fill("#f_id", "QWE1235"); pg.fill("#f_endereco", "outra rua"); pg.fill("#f_latitude", "-8,06"); pg.fill("#f_longitude", "-34,89")
    pg.wait_for_function("!document.querySelector('#btn-cadastrar').disabled")
    pg.click("#btn-cadastrar"); pg.wait_for_function("document.querySelector('#aviso').textContent.includes('coordenada')")
    ok("coordenada" in pg.inner_text("#aviso"), "cadastro: coordenada repetida recusada")

    # ---------------- visitas
    pg.goto(BASE + "/coleta")
    pg.wait_for_function("document.querySelectorAll('#sel-ds option').length > 8")
    pg.click("#btn-consultar")
    ok("Escolha o ano" in pg.inner_text("#aviso-periodo"), "visitas: abrir sem escolher pede ano, ciclo e DS")
    pg.click("#f_ano"); pg.click(".ano-btn:text-is('2026')")
    pg.select_option("#sel-ciclo", "21"); pg.select_option("#sel-ds", "DS I")
    pg.click("#btn-consultar")
    pg.wait_for_selector("#sec-editor:not([hidden])")
    ok("Ciclo 21 de 2026 · DS I" in pg.inner_text("#t-editor") and "Ainda não há visitas" in pg.inner_text("#info-periodo"), "visitas: ciclo novo aberto (2026, ciclo 21, DS I)")
    ok(pg.is_disabled("#f_ovos"), "visitas: ovos bloqueado no começo")
    ok("o Id da ovitrampa" in pg.inner_text("#dica_ovos") and "o agente" in pg.inner_text("#dica_ovos"), "visitas: a dica diz o que falta para liberar os ovos")

    # Id só do DS escolhido
    pg.fill("#f_id", "rec4"); pg.wait_for_selector("#lista_f_id:not([hidden])")
    ok(all(" · " in t for t in pg.locator("#lista_f_id li[role=option]").all_inner_texts()), "visitas: sugestões de Id")
    pg.fill("#f_id", "ZZZ9999"); pg.wait_for_selector("#lista_f_id .nada")
    ok("Nenhuma ovitrampa" in pg.inner_text("#lista_f_id"), "visitas: Id inexistente -> sem sugestões")
    outro_ds = banco("select o.nome from ovitrampas o join local l using(id_local) where l.distrito='DS II' limit 1")[0][0]
    pg.fill("#f_id", outro_ds); pg.wait_for_selector("#lista_f_id .nada")
    ok("Nenhuma ovitrampa" in pg.inner_text("#lista_f_id"), f"visitas: ovitrampa de outro DS ({outro_ds}) não aparece no DS I")

    def escolher_id(texto):
        pg.fill("#f_id", texto)
        pg.wait_for_selector("#lista_f_id li[role=option]")
        pg.click("#lista_f_id li[role=option] >> nth=0")
    escolher_id("REC1002")
    ok(pg.input_value("#f_id") == "REC 1002", "visitas: escolher a sugestão preenche o Id")
    ok("AV. MARTIN LUTHER KING" in pg.input_value("#f_endereco") and pg.input_value("#f_latitude") == "-8.0534927" and pg.input_value("#f_longitude") == "-34.872595" and pg.input_value("#f_bairro") != "", "visitas: endereço, bairro, latitude e longitude vêm do banco")
    ok(pg.locator("#mapa, #painel-mapa").count() == 0, "visitas: sem mapa (o site roda offline)")
    ok(pg.is_disabled("#f_ovos"), "visitas: ovos ainda bloqueado (faltam agente, observação e datas)")

    # agente
    pg.fill("#f_agente", "alziane"); pg.wait_for_selector("#lista_f_agente li[role=option]")
    textos = pg.locator("#lista_f_agente li[role=option]").all_inner_texts()
    ok(len(textos) == 9 and all(t.startswith("ALZIANE (") for t in textos) and sum("(mat." in t for t in textos) == 8,
       "visitas: agentes com o mesmo nome aparecem com a matrícula (ou o código, se não tiverem matrícula)")
    pg.fill("#f_agente", "abia lau"); pg.wait_for_selector("#lista_f_agente li[role=option]")
    textos = pg.locator("#lista_f_agente li[role=option]").all_inner_texts()
    ok(textos[0] == "ABIA LAURINDO DE SOUZA", "visitas: agente único aparece só com o nome (e vem antes de quem só contém as palavras)")
    pg.click("#lista_f_agente li[role=option]")
    ok(pg.input_value("#f_agente") == "ABIA LAURINDO DE SOUZA", "visitas: escolher o agente")
    ok(pg.is_disabled("#f_ovos") and "a observação" in pg.inner_text("#dica_ovos"), "visitas: ainda falta a observação")

    # observação e datas
    pg.click("#opcoes-obs label:has-text('Completo')")
    ok(not pg.is_visible("#c-rec") and pg.is_visible("#c-visita") and pg.is_visible("#c-contagem"), "visitas: Completo mostra as duas datas")
    ok("data da visita" in pg.inner_text("#dica_ovos"), "visitas: falta a data da visita")
    pg.fill("#f_data_visita", "2026-11-03")
    ok(pg.is_disabled("#f_ovos") and "data da contagem" in pg.inner_text("#dica_ovos"), "visitas: em 2026 a data da contagem também é necessária")
    pg.fill("#f_data_contagem", "2026-11-02")
    ok(pg.is_disabled("#f_ovos") and "não seja anterior à visita" in pg.inner_text("#dica_ovos"), "visitas: contagem ANTES da visita não libera os ovos")
    pg.fill("#f_data_contagem", "2026-11-03")
    ok(not pg.is_disabled("#f_ovos"), "visitas: contagem no MESMO DIA da visita libera os ovos")
    pg.fill("#f_data_contagem", "2026-11-10")
    ok(not pg.is_disabled("#f_ovos"), "visitas: tudo preenchido libera a quantidade de ovos")
    pg.fill("#f_ovos", "37")
    pg.click("#btn-add")
    pg.wait_for_selector("#tabela tbody tr")
    ok("Visita adicionada" in pg.inner_text("#aviso-visita") and pg.locator("#tabela tbody tr").count() == 1, "visitas: primeira visita adicionada à tabela")
    linha = pg.inner_text("#tabela tbody tr")
    ok("REC 1002" in linha and "03/11/2026" in linha and "10/11/2026" in linha and "37" in linha and "ABIA" in linha, "visitas: linha mostra Id, datas, agente e ovos")
    ok(pg.input_value("#f_id") == "" and pg.is_disabled("#f_ovos"), "visitas: formulário limpo para a próxima")
    ok("Alterações não salvas" in pg.inner_text("#estado-texto"), "visitas: marca como não salvo")

    # F: sem datas e sem ovos
    escolher_id("REC1003")
    pg.fill("#f_agente", "abia lau"); pg.wait_for_selector("#lista_f_agente li[role=option]"); pg.click("#lista_f_agente li[role=option]")
    pg.fill("#f_data_visita", "2026-11-03")
    pg.click("#opcoes-obs label:has-text('F · Fechado')")
    ok(not pg.is_visible("#c-visita") and not pg.is_visible("#c-contagem") and not pg.is_visible("#c-ovos"), "visitas: F esconde datas e ovos")
    ok(pg.input_value("#f_data_visita") == "", "visitas: F limpa a data que já tinha sido digitada")
    pg.click("#btn-add")
    pg.wait_for_function("document.querySelectorAll('#tabela tbody tr').length === 2")
    ok(pg.locator("#tabela tbody tr").nth(1).inner_text().count("—") >= 3, "visitas: F entra sem datas e sem ovos")

    # Rec com ano
    escolher_id("REC1004")
    pg.fill("#f_agente", "abia lau"); pg.wait_for_selector("#lista_f_agente li[role=option]"); pg.click("#lista_f_agente li[role=option]")
    pg.click("#opcoes-obs label:has-text('Rec · Recuperada')")
    ok(pg.is_visible("#c-rec") and pg.input_value("#f_ano_rec") == "2026", "visitas: Rec mostra o ano da recuperação (padrão = ano do ciclo)")
    pg.fill("#f_ano_rec", "2025"); pg.fill("#f_data_visita", "2026-11-04"); pg.fill("#f_data_contagem", "2026-11-12")
    ok(not pg.is_disabled("#f_ovos"), "visitas: Rec também libera ovos")
    pg.fill("#f_ovos", "0"); pg.click("#btn-add")
    pg.wait_for_function("document.querySelectorAll('#tabela tbody tr').length === 3")
    ok("Rec · Recuperada (2025)" in pg.locator("#tabela tbody tr").nth(2).inner_text(), "visitas: tabela mostra Rec · Recuperada (2025)")

    # duplicada
    escolher_id("REC1002")
    pg.fill("#f_agente", "abia lau"); pg.wait_for_selector("#lista_f_agente li[role=option]"); pg.click("#lista_f_agente li[role=option]")
    pg.click("#opcoes-obs label:has-text('E · Extraviado')")
    pg.click("#btn-add")
    pg.wait_for_selector("#aviso-visita.erro")
    ok("já está na lista" in pg.inner_text("#aviso-visita") and pg.locator("#tabela tbody tr").count() == 3, "visitas: ovitrampa repetida no ciclo recusada")
    pg.click("#btn-limpar-visita")
    ok(pg.input_value("#f_id") == "", "visitas: Limpar zera o formulário")

    # agente digitado e não escolhido
    pg.fill("#f_agente", "zzzz nao existe"); pg.press("#f_agente", "Tab")
    ok("Escolha um agente" in pg.inner_text("#dica_agente"), "visitas: texto que não é agente da lista avisa")

    # salvar
    pg.click("#btn-salvar")
    pg.wait_for_selector("#aviso-salvar.ok")
    ok("Ciclo criado: 3 visitas" in pg.inner_text("#aviso-salvar"), "salvar: ciclo criado com 3 visitas")
    ok("Salvo às" in pg.inner_text("#estado-texto"), "salvar: estado vira 'Salvo'")
    linhas = banco("select o.nome, c.obs, c.contagem, c.data_visita, c.data_contagem from ciclos_2026 c join ovitrampas o using(id_ovitrampa) where ciclo=21 order by c.id_ciclo")
    ok(linhas == [("REC 1002", None, 37, "2026-11-03 00:00:00", "2026-11-10 00:00:00"), ("REC 1003", "F", None, None, None),
                  ("REC 1004", "REC-2025", 0, "2026-11-04 00:00:00", "2026-11-12 00:00:00")], "salvar: banco com Completo=vazio, F e REC-2025")
    ok("Situação" in pg.inner_text("#tabela thead"), "salvar: com ciclo existente aparece a coluna Situação")

    # editar e salvar de novo
    pg.locator("#tabela tbody tr").nth(0).locator("button:has-text('Editar')").click()
    ok(pg.input_value("#f_id") == "REC 1002" and pg.input_value("#f_ovos") == "37" and pg.input_value("#f_data_contagem") == "2026-11-10", "editar: formulário volta com os dados da visita")
    ok("Editando a visita 1" in pg.inner_text("#t-visita"), "editar: título mostra a visita em edição")
    pg.fill("#f_ovos", "55"); pg.click("#btn-add")
    pg.wait_for_selector("#aviso-visita.ok")
    ok("Alterada" in pg.locator("#tabela tbody tr").nth(0).inner_text(), "editar: linha marcada como Alterada")
    pg.locator("#tabela tbody tr").nth(1).locator("button:has-text('Remover')").click()
    pg.click("#btn-salvar")
    pg.wait_for_selector("#dlg[open]")
    ok("Adicionadas: 0. Alteradas: 1. Removidas: 1." in pg.inner_text("#dlg-texto"), "salvar: confirmação com as contagens")
    pg.click("#dlg-sim")
    pg.wait_for_function("document.querySelector('#aviso-salvar').textContent.includes('Alterações salvas')")
    ok("0 adicionadas, 1 alteradas, 1 removidas" in pg.inner_text("#aviso-salvar"), "salvar: resultado das diferenças")
    ok(banco("select contagem from ciclos_2026 c join ovitrampas o using(id_ovitrampa) where ciclo=21 and o.nome='REC 1002'")[0][0] == 55 and
       banco("select count(*) from ciclos_2026 where ciclo=21")[0][0] == 2, "salvar: banco com 55 ovos e 2 visitas")

    # ciclo existente (dados reais da base) pela URL
    pg.goto(BASE + "/coleta?ano=2026&ciclo=1&ds=DS I")
    pg.wait_for_selector("#sec-editor:not([hidden])")
    ok("Já existem" in pg.inner_text("#info-periodo") and pg.locator("#tabela tbody tr").count() > 100, "existente: 2026 ciclo 1 DS I abre direto pela URL com as visitas")
    ok(pg.locator("#tabela tbody tr").first.inner_text().count("—") < 3, "existente: linha com dados reais")
    ok(pg.is_disabled("#f_ano") and pg.inner_text("#btn-consultar") == "Trocar ciclo", "existente: período travado (botão Trocar ciclo)")
    pg.click("#btn-salvar"); pg.wait_for_selector("#aviso-salvar.erro")
    ok("Não há alterações" in pg.inner_text("#aviso-salvar"), "existente: salvar sem mexer em nada é recusado")
    pg.click("#btn-consultar")
    ok(pg.is_hidden("#sec-editor"), "existente: Trocar ciclo fecha o editor")
    # ano antigo: data da contagem opcional
    pg.goto(BASE + "/coleta?ano=2025&ciclo=3&ds=DS I")
    pg.wait_for_selector("#sec-editor:not([hidden])")
    ok("opcional" in pg.inner_text("#obrig-contagem"), "2025: data da contagem marcada como opcional")


    # ---------------- visual (redesign)
    def css(sel, prop):
        return pg.evaluate("([s, p]) => getComputedStyle(document.querySelector(s))[p]", [sel, prop])
    pg.set_viewport_size({"width": 1280, "height": 900})
    pg.goto(BASE + "/")
    pg.wait_for_function("document.querySelector('#kpi-ovitrampas').textContent.trim() !== '—'")
    ok(css(".hero-img", "display") != "none" and pg.evaluate("document.querySelector('.hero-img').getBoundingClientRect().width") == 300
       and css(".hero-img", "opacity") == "0.9" and css(".hero-img", "position") == "absolute", "visual: ilustração do topo (300px, opacidade 0,9, canto direito)")
    ok(pg.evaluate("[...document.images].every(i => i.complete && i.naturalWidth > 0 && i.alt.trim().length > 5)"), "visual: todas as imagens carregam e têm alt descritivo")
    ok("padrao-formal.svg" in css("a.atalho", "backgroundImage") and css("a.atalho", "backgroundColor") != "rgba(0, 0, 0, 0)", "visual: padrão geométrico nos cartões de ação, com fundo sólido")
    ok(urllib.request.urlopen(BASE + "/img/padrao-formal.svg").status == 200 and "7c3aed" in urllib.request.urlopen(BASE + "/img/padrao-formal.svg").read().decode(), "visual: padrão em roxo #7c3aed servido")
    try: urllib.request.urlopen(BASE + "/img/app.py"); aberto = True
    except Exception: aberto = False
    ok(not aberto, "visual: /img só serve imagens")
    ok(pg.evaluate("[...document.querySelectorAll('.kpi .icone')].every(e => e.offsetWidth === 48 && e.offsetHeight === 48)"), "visual: ícones das métricas com 48x48")
    ok(css(".kpi .icone", "boxShadow") != "none" and css(".kpi .icone.lilas", "color") == "rgb(167, 139, 250)" and css(".kpi .icone", "color") == "rgb(190, 242, 100)",
       "visual: ícones das métricas com brilho, lima e lilás")
    pg.set_viewport_size({"width": 700, "height": 900}); pg.wait_for_timeout(150)
    ok(css(".hero-img", "display") == "none", "visual: ilustração some abaixo de 768px")
    pg.set_viewport_size({"width": 1000, "height": 900}); pg.wait_for_timeout(150)
    ok(len(css(".atalhos", "gridTemplateColumns").split()) == 1 and len(css(".kpis", "gridTemplateColumns").split()) == 1, "visual: cartões empilham abaixo de 1024px")
    pg.set_viewport_size({"width": 1280, "height": 900})

    pg.goto(BASE + "/cadastro"); pg.wait_for_selector("#f_ds option:nth-child(2)", state="attached")
    ok(pg.locator("legend svg.i").count() == 2 and css("legend svg.i", "width") == "20px" and css("legend .ic-leg", "color") == "rgb(167, 139, 250)"
       and css("legend .ic-leg", "marginRight") == "8px", "visual: legendas Identificação e Localização com ícone 20px lilás")
    ok(css("#btn-cadastrar", "backgroundColor") == "rgb(190, 242, 100)" and css("#btn-cadastrar", "color") == "rgb(15, 23, 42)" and css("#btn-cadastrar", "borderRadius") == "8px"
       and css("#btn-cadastrar", "fontWeight") == "700" and css("#btn-cadastrar", "cursor") == "pointer", "visual: botão primário lima")
    ok(css("#btn-limpar", "backgroundColor") == "rgba(0, 0, 0, 0)" and css("#btn-limpar", "borderTopColor") == "rgb(71, 85, 105)" and css("#btn-limpar", "color") == "rgb(203, 213, 225)",
       "visual: botão secundário transparente")
    pg.hover("#btn-cadastrar"); pg.wait_for_timeout(350)
    ok(css("#btn-cadastrar", "backgroundColor") == "rgb(163, 230, 53)", "visual: hover do botão primário (#a3e635)")

    pg.goto(BASE + "/coleta?ano=2026&ciclo=24&ds=DS I"); pg.wait_for_selector("#sec-editor:not([hidden])")   # ciclo ainda sem visitas
    pg.mouse.move(5, 5); pg.wait_for_timeout(400)   # tira o mouse de cima dos botões e espera as transições
    ok(pg.locator("legend svg.i").count() == 2 and css("#btn-add", "backgroundColor") == "rgb(190, 242, 100)", "visual: legendas Ovitrampa e Visita com ícone; Adicionar é primário (lima)")
    ok(css("#btn-consultar", "backgroundColor") == "rgb(124, 58, 237)" and css("#btn-consultar", "color") == "rgb(255, 255, 255)", "visual: Trocar ciclo em roxo de destaque")
    ok("estado-vazio" in pg.get_attribute("#info-periodo", "class") and css("#info-periodo", "borderTopStyle") == "dashed" and css("#info-periodo", "display") == "flex"
       and css("#info-periodo", "paddingTop") == "16px" and css("#info-periodo", "columnGap") == "12px"
       and pg.evaluate("document.querySelector('#info-periodo .ilustra svg').getBoundingClientRect().width") == 48, "visual: aviso de ciclo vazio com ilustração 48px, tracejado e padding 16px")
    # badges: as seis cores pedidas
    cores = pg.evaluate("""() => Object.fromEntries(['completo','f','e','r','d','rec'].map(k => {
        const b = document.createElement('span'); b.className = 'badge b-' + k; b.textContent = k; document.body.append(b);
        const c = getComputedStyle(b), r = [c.backgroundColor, c.color, c.borderRadius, c.paddingTop + ' ' + c.paddingRight, c.fontSize, c.fontWeight, c.borderTopWidth]; b.remove(); return [k, r]; }))""")
    esperado = {"completo": ("rgb(22, 101, 52)", "rgb(134, 239, 172)"), "f": ("rgb(127, 29, 29)", "rgb(252, 165, 165)"), "e": ("rgb(30, 58, 138)", "rgb(147, 197, 253)"),
                "r": ("rgb(120, 53, 15)", "rgb(253, 186, 116)"), "d": ("rgb(55, 65, 81)", "rgb(209, 213, 219)"), "rec": ("rgb(76, 29, 149)", "rgb(196, 181, 253)")}
    ok(all(tuple(cores[k][:2]) == v for k, v in esperado.items()), "visual: cores das seis badges de observação")
    ok(all(c[2] == "9999px" and c[3] == "4px 12px" and c[4] == "12px" and c[5] == "600" and c[6] == "1px" for c in cores.values()), "visual: badges em pílula (4px 12px, 12px, 600, borda 1px)")
    pg.goto(BASE + "/coleta?ano=2026&ciclo=1&ds=DS I"); pg.wait_for_selector("#tabela tbody tr")
    ok(pg.locator("#tabela td.obs .badge").count() == pg.locator("#tabela tbody tr").count(), "visual: toda linha da tabela mostra a observação como badge")
    ok(css("#tabela button.editar", "borderTopColor") == "rgb(124, 58, 237)" and css("#tabela button.editar", "color") == "rgb(167, 139, 250)"
       and css("#tabela button.perigo", "borderTopColor") == "rgb(239, 68, 68)" and css("#tabela button.perigo", "color") == "rgb(252, 165, 165)", "visual: Editar (roxo) e Remover (vermelho) em contorno")
    pg.hover("#tabela button.editar"); pg.wait_for_timeout(350)
    ok(css("#tabela button.editar", "backgroundColor") == "rgb(124, 58, 237)" and css("#tabela button.editar", "color") == "rgb(255, 255, 255)", "visual: hover do Editar vira roxo cheio")
    pg.hover("#tabela button.perigo"); pg.wait_for_timeout(350)
    ok(css("#tabela button.perigo", "backgroundColor") == "rgb(220, 38, 38)", "visual: hover do Remover vira vermelho cheio")
    pg.wait_for_timeout(100)

    # celular
    pg2 = ctx.new_page(); pg2.set_viewport_size({"width": 390, "height": 800})
    for rota in ("/", "/cadastro", "/coleta"):
        pg2.goto(BASE + rota); pg2.wait_for_timeout(300)
        ok(pg2.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"celular: {rota} sem rolagem horizontal")
    ok(not erros_js, f"nenhum erro de JavaScript ({erros_js[:2]})")
    ok(not externos, f"nenhum pedido à internet: o site roda offline ({externos[:3]})")
    nav.close()

srv.terminate()
shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{'TUDO CERTO' if not falhas else str(falhas) + ' FALHA(S)'}")
sys.exit(1 if falhas else 0)
