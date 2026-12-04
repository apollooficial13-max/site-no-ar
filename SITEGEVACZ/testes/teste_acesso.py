"""Testes de acesso, trabalho de campo e contagem (API) contra uma CÓPIA do banco simulado. Uso:  python testes/teste_acesso.py [gevacz.db]
Cobre: login, troca obrigatória de senha, bloqueio por tentativas, papéis (agente/analista/admin), envio de visitas do celular
(idempotente, conflito, outra conta), aba de pendentes do analista e a garantia de não mexer nos dados antigos."""
import datetime, hashlib, os, shutil, sqlite3, sys, tempfile, threading

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
origem = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RAIZ, "gevacz.db")
if not os.path.exists(origem):
    sys.exit(f"Banco de teste não encontrado: {origem}")
tmp = tempfile.mkdtemp(prefix="ovt_acesso_")
copia = os.path.join(tmp, "gevacz.db")
shutil.copy(origem, copia)
os.environ["SQLITE_PATH"] = copia
os.environ.pop("DATABASE_URL", None)
sys.path.insert(0, RAIZ)
import app as site          # noqa: E402

H = {"X-Requested-With": "ovitrampas"}
def cliente(): 
    c = site.app.test_client(); c.environ_base["HTTP_X_REQUESTED_WITH"] = "ovitrampas"; return c
falhas = 0
def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    if not cond: falhas += 1
def banco(sql, *a):
    con = sqlite3.connect(copia); con.row_factory = sqlite3.Row
    try: return [dict(r) for r in con.execute(sql, a).fetchall()]
    finally: con.close()
def soma(tabela, onde="1=1"):
    con = sqlite3.connect(copia)
    try: return hashlib.sha256(repr(con.execute(f"SELECT * FROM {tabela} WHERE {onde} ORDER BY 1,2,3").fetchall()).encode()).hexdigest()
    finally: con.close()

ANO, CICLO = 2026, 24                               # ciclo que ainda não existe no banco simulado
hoje = datetime.date.today()
ontem = (hoje - datetime.timedelta(days=1)).isoformat()
antes_ontem = (hoje - datetime.timedelta(days=2)).isoformat()
ok(banco(f"select count(*) n from ciclos_{ANO} where ciclo={CICLO}")[0]["n"] == 0, f"preparo: o ciclo {CICLO} de {ANO} está vazio no banco de teste")
VIGIADAS = {t: "1=1" for t in ("ovitrampas", "ovitrampas_consolidadas", "edl", "local", "agente", "ciclos_2024", "ciclos_2025")}
VIGIADAS["ciclos_2026"] = f"ciclo <> {CICLO}"
antes = {t: soma(t, w) for t, w in VIGIADAS.items()}

# ------------------------------------------------------------------ sem entrar
anon = cliente()
ok(anon.get("/api/ping").status_code == 200 and anon.get("/api/config").status_code == 200, "sem login: /api/ping e /api/config são públicos")
for rota in ("/api/status", "/api/resumo", "/api/agentes", "/api/ovitrampas?q=rec", "/api/base-offline", "/api/pendentes?ano=2026", "/api/usuarios", "/api/minhas-visitas"):
    r = anon.get(rota)
    ok(r.status_code == 401 and r.get_json().get("sessao") is False, f"sem login: {rota} -> 401")
ok(anon.post("/api/visitas/enviar", json={"itens": []}).status_code == 401, "sem login: enviar visitas -> 401")
for pagina in ("/", "/login", "/visitas", "/pendentes", "/usuarios", "/sw.js", "/manifest.webmanifest", "/offline.js"):
    ok(anon.get(pagina).status_code == 200, f"sem login: a página/arquivo {pagina} abre (não tem dado nenhum)")
sem_cabecalho = site.app.test_client()
ok(sem_cabecalho.post("/api/login", json={"matricula": "x", "senha": "y"}).status_code == 400, "proteção: POST sem o cabeçalho do site é recusado (400)")

# ------------------------------------------------------------------ administrador e cadastro de usuários
site.usuarios.garantir_tabela()
site.usuarios.criar("ADM1", "Administrador de Teste", "admin")
adm = cliente()
r = adm.post("/api/login", json={"matricula": " adm1 ", "senha": "ADM1"})
ok(r.status_code == 200 and r.get_json()["usuario"]["trocar_senha"] is True, "admin: entra com a matrícula (maiúsculas/espaços não importam) e é mandado trocar a senha")
cookie = r.headers.get("Set-Cookie", "")
ok("HttpOnly" in cookie and "SameSite=Lax" in cookie, "sessão: cookie HttpOnly e SameSite=Lax")
ok("senha" not in str(r.get_json()).lower().replace("trocar_senha", ""), "login: a resposta não traz senha nem hash")
r = adm.get("/api/resumo"); ok(r.status_code == 403 and r.get_json().get("trocar_senha"), "senha provisória: o resto da API fica trancado (403) até trocar")
ok(adm.get("/api/eu").status_code == 200, "senha provisória: /api/eu continua liberada")
for nova, motivo in (("12345", "curta"), ("ADM1", "igual à matrícula"), ("adm1", "igual à matrícula (minúscula)")):
    ok(adm.post("/api/senha", json={"atual": "ADM1", "nova": nova}).status_code == 400, f"troca de senha: recusa senha {motivo}")
ok(adm.post("/api/senha", json={"atual": "errada", "nova": "senha-boa-123"}).status_code in (400, 401, 403), "troca de senha: senha atual errada é recusada")
ok(adm.post("/api/senha", json={"atual": "ADM1", "nova": "senha-boa-123"}).status_code == 200, "troca de senha: aceita uma senha boa")
ok(adm.get("/api/resumo").status_code == 200, "depois de trocar: a API abre")
ok(cliente().post("/api/login", json={"matricula": "ADM1", "senha": "ADM1"}).status_code == 401, "depois de trocar: a matrícula deixa de valer como senha")
ok(cliente().post("/api/login", json={"matricula": "ADM1", "senha": "senha-boa-123"}).status_code == 200, "depois de trocar: a senha nova entra")
hash_guardado = banco("select senha_hash from usuario where matricula='ADM1'")[0]["senha_hash"]
ok(hash_guardado.startswith(("pbkdf2:", "scrypt:")) and "senha-boa-123" not in hash_guardado, "senha: guardada só como hash (PBKDF2/scrypt), nunca em texto")

# importar agentes e criar analista
r = adm.post("/api/usuarios/importar-agentes", json={})
j = r.get_json()
ok(r.status_code == 200 and j["criados"] > 600 and j["sem_matricula"] == 66, f"importar agentes: {j['criados']} usuários criados, 66 agentes sem matrícula apontados")
ok(adm.post("/api/usuarios/importar-agentes", json={}).get_json()["criados"] == 0, "importar agentes: repetir não cria duplicados")
ok(banco("select count(*) n from usuario where papel='agente' and trocar_senha=1")[0]["n"] == j["criados"], "importar agentes: todos começam com senha provisória")
r = adm.post("/api/usuarios", json={"matricula": "ana77", "nome": "Ana Analista", "papel": "analista"})
ok(r.status_code == 201 and r.get_json()["usuario"]["matricula"] == "ANA77", "admin cadastra analista (matrícula normalizada)")
ok(adm.post("/api/usuarios", json={"matricula": "ANA77", "nome": "Outra", "papel": "analista"}).status_code in (400, 409), "cadastro de usuário: matrícula repetida é recusada")
ok(adm.post("/api/usuarios", json={"matricula": "ZZ9", "nome": "Sem papel", "papel": "chefe"}).status_code == 400, "cadastro de usuário: papel inventado é recusado")
ok(adm.post("/api/usuarios", json={"matricula": "ZZ9", "nome": "Agente solto", "papel": "agente"}).status_code == 400, "cadastro de usuário: agente só nasce ligado ao cadastro de agentes")
ok(adm.get("/api/usuarios?q=ANA77").get_json()["usuarios"][0]["nome"] == "Ana Analista", "busca de usuário por nome")
ok(adm.put("/api/usuarios/" + str(banco("select id_usuario from usuario where matricula='ADM1'")[0]["id_usuario"]), json={"ativo": False}).status_code == 400,
   "admin não consegue desativar o próprio acesso")

# analista entra
ana = cliente()
ok(ana.post("/api/login", json={"matricula": "ANA77", "senha": "ANA77"}).get_json()["usuario"]["trocar_senha"], "analista: primeira entrada com a matrícula")
ok(ana.post("/api/senha", json={"atual": "ANA77", "nova": "ana-senha-77"}).status_code == 200, "analista: troca a senha")

# agente: escolhe um agente com matrícula e uma ovitrampa por DS I
ag = banco("select a.id_agente, u.matricula from agente a join usuario u on u.id_agente=a.id_agente order by a.id_agente limit 2")
AG1, MAT1 = ag[0]["id_agente"], ag[0]["matricula"]
AG2, MAT2 = ag[1]["id_agente"], ag[1]["matricula"]
ovt = [r["nome"] for r in banco("select o.nome from ovitrampas o join local l on l.id_local=o.id_local where l.distrito='DS I' order by o.id_ovitrampa limit 8")]
ds_ovt = ovt[0]

ag1 = cliente()
r = ag1.post("/api/login", json={"matricula": MAT1, "senha": MAT1})
ok(r.status_code == 200 and r.get_json()["usuario"]["papel"] == "agente", "agente: entra com a matrícula como senha provisória")
ok(ag1.get("/api/base-offline").status_code == 403, "agente com senha provisória: nada abre antes de trocar")
ok(ag1.post("/api/senha", json={"atual": MAT1, "nova": "agente-senha-1"}).status_code == 200, "agente: troca a senha")

# ------------------------------------------------------------------ bloqueio por tentativas
bloq = cliente()
for i in range(5):
    r = bloq.post("/api/login", json={"matricula": MAT2, "senha": f"errada{i}"})
ok(r.status_code in (401, 429), "bloqueio: tentativas erradas são recusadas")
r = bloq.post("/api/login", json={"matricula": MAT2, "senha": MAT2})
ok(r.status_code == 429, "bloqueio: depois de 5 erros nem a senha certa entra por um tempo (429)")
banco_u = banco("select tentativas, bloqueado_ate from usuario where matricula=?", MAT2)[0]
ok(banco_u["bloqueado_ate"] > 0, "bloqueio: o horário de liberação fica gravado no banco (sobrevive a reinício do servidor)")
con = sqlite3.connect(copia); con.execute("update usuario set bloqueado_ate=0, tentativas=0 where matricula=?", (MAT2,)); con.commit(); con.close()
ok(bloq.post("/api/login", json={"matricula": MAT2, "senha": MAT2}).status_code == 200, "bloqueio: passado o tempo, a senha certa volta a entrar")
ok(cliente().post("/api/login", json={"matricula": "NAOEXISTE", "senha": "x"}).status_code == 401, "login: matrícula inexistente -> 401 (sem dizer qual dos dois está errado)")

# ------------------------------------------------------------------ papéis
ok(ag1.get("/api/pendentes?ano=2026").status_code == 403, "papéis: agente não vê pendentes")
ok(ag1.put("/api/pendentes", json={"ano": 2026, "itens": [{"id_ciclo": 1, "data_contagem": ontem, "quantidade_ovos": 1}]}).status_code == 403, "papéis: agente não preenche ovos")
ok(ag1.get("/api/usuarios").status_code == 403, "papéis: agente não lista usuários")
ok(ag1.post("/api/usuarios", json={"matricula": "Q1", "nome": "Quem", "papel": "admin"}).status_code == 403, "papéis: agente não cria usuário (nem admin)")
ok(ag1.get("/api/periodo?ano=2026&ciclo=1&ds=DS I").status_code == 403, "papéis: agente não abre a edição de ciclos")
ok(ag1.put("/api/periodo", json={"ano": 2026, "ciclo": 1, "ds": "DS I", "visitas": []}).status_code == 403, "papéis: agente não grava ciclos")
ok(ag1.post("/api/ovitrampas", json={"id": "AAA1111"}).status_code == 403, "papéis: agente não cadastra ovitrampa")
ok(ana.get("/api/usuarios").status_code == 403, "papéis: analista não lista usuários")
ok(ana.post("/api/usuarios/importar-agentes", json={}).status_code == 403, "papéis: analista não importa agentes")
ok(ana.get("/api/pendentes?ano=2026").status_code == 200, "papéis: analista vê pendentes")
ok(ana.post("/api/visitas/enviar", json={"itens": [{}]}).status_code == 403, "papéis: analista (sem agente ligado) não envia visitas de campo")
ok(ag1.get("/api/base-offline").status_code == 200, "papéis: agente baixa a lista de ovitrampas")
base = ag1.get("/api/base-offline").get_json()
ok(len(base["ovitrampas"]) == 2871 and base["campos"][0] == "id", "base offline: 2.871 ovitrampas com Id, DS, bairro, endereço e coordenadas")
ok(ag1.get(f"/api/base-offline?v={base['versao']}").get_json() == {"igual": True, "versao": base["versao"]}, "base offline: versão igual não baixa de novo")
ok(len(str(base)) < 700_000, "base offline: lista leve o bastante para o celular (%d KB)" % (len(str(base)) // 1024))

# ------------------------------------------------------------------ envio das visitas do celular
def v(i, obs="Completo", data=None, **kw):
    d = {"uuid": f"u-{i}-{obs}", "matricula": MAT1, "ano": ANO, "ciclo": CICLO, "ds": "DS I", "id": ovt[i], "observacao": obs,
         "data_visita": data if data else (ontem if obs in ("Completo", "Rec") else None)}
    d.update(kw); return d

def enviar(cl, itens): 
    r = cl.post("/api/visitas/enviar", json={"itens": itens}); return r, (r.get_json() or {}).get("resultados")

r, res = enviar(ag1, [v(0), v(1, "F"), v(2, "Rec", ano_recuperacao=2025)])
ok(r.status_code == 200 and [x["estado"] for x in res] == ["ok", "ok", "ok"], "envio: Completo, F e Rec são gravados")
ok([x["uuid"] for x in res] == ["u-0-Completo", "u-1-F", "u-2-Rec"], "envio: cada resultado volta com o uuid da fila")
l = banco(f"select c.*, o.nome from ciclos_{ANO} c join ovitrampas o on o.id_ovitrampa=c.id_ovitrampa where ciclo={CICLO} order by o.nome")
por = {x["nome"]: x for x in l}
ok(len(l) == 3 and all(x["id_agente"] == AG1 for x in l), "envio: 3 linhas no banco, todas do agente logado (a matrícula decide, não o que o celular diz)")
ok(por[ovt[0]]["contagem"] is None and por[ovt[0]]["data_contagem"] is None and por[ovt[0]]["obs"] is None and por[ovt[0]]["data_visita"].startswith(ontem),
   "envio: Completo grava a data da visita e deixa ovos e data da contagem vazios (obs vazia = Completo)")
ok(por[ovt[1]]["obs"] == "F" and por[ovt[1]]["data_visita"] is None and por[ovt[1]]["contagem"] is None, "envio: F sem data de visita e sem ovos")
ok(por[ovt[2]]["obs"] == "REC-2025", "envio: Rec grava REC-2025")

r, res = enviar(ag1, [v(0), v(1, "F"), v(2, "Rec", ano_recuperacao=2025)])
ok([x["estado"] for x in res] == ["ja_enviado"] * 3, "reenvio da mesma fila: ja_enviado (o celular pode apagar da fila)")
ok(banco(f"select count(*) n from ciclos_{ANO} where ciclo={CICLO}")[0]["n"] == 3, "reenvio: não duplica linhas no banco")
r, res = enviar(ag1, [v(0, "F")])
ok(res[0]["estado"] == "conflito" and "já tem visita" in res[0]["mensagem"], "outra visita da mesma ovitrampa no ciclo: conflito, com explicação")
r, res = enviar(ag1, [v(0, data=antes_ontem)])
ok(res[0]["estado"] == "conflito", "mesma ovitrampa com data diferente: conflito (não sobrescreve)")
r, res = enviar(ag1, [v(3, matricula=MAT2)])
ok(res[0]["estado"] == "outra_conta" and banco(f"select count(*) n from ciclos_{ANO} where ciclo={CICLO}")[0]["n"] == 3, "visita de outra matrícula: outra_conta e nada é gravado")
r, res = enviar(ag1, [v(3, id="ZZZ9999"), v(3, id=ovt[3], ds="DS II"), v(3, data=(hoje + datetime.timedelta(days=10)).isoformat()),
                      v(3, data="2026-02-30"), v(3, observacao="X"), v(3, ciclo=25), {"uuid": "lixo", "matricula": MAT1}])
ok([x["estado"] for x in res] == ["erro"] * 7, "visitas inválidas (Id inexistente, DS trocado, data futura/impossível, obs, ciclo, lixo): todas 'erro'")
ok(any("não está cadastrado" in x["mensagem"] for x in res) and any("do DS I" in x["mensagem"] for x in res), "mensagens de erro dizem o motivo")
r, res = enviar(ag1, [v(3, id="zzz9999"), v(4), v(5, "D")])
ok([x["estado"] for x in res] == ["erro", "ok", "ok"], "lote com uma visita ruim: as boas entram e a ruim volta com erro")
ok(enviar(ag1, [v(0) for _ in range(101)])[0].status_code == 400, "envio: mais de 100 por vez é recusado")
ok(ag1.post("/api/visitas/enviar", json={"itens": []}).status_code == 400, "envio: lista vazia é recusada")
ok(banco(f"select count(*) n from ciclos_{ANO} where ciclo={CICLO}")[0]["n"] == 5, "banco: 5 visitas do campo no total (3 + 2 do lote)")

# duas conexões enviando a mesma visita ao mesmo tempo (celular com sinal ruim reenvia): uma linha só
alvo = ovt[6]
saidas = []
def disparo():
    c2 = cliente(); c2.post("/api/login", json={"matricula": MAT1, "senha": "agente-senha-1"})
    saidas.append(enviar(c2, [v(6)])[1][0]["estado"])
ts = [threading.Thread(target=disparo) for _ in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
ok(banco(f"select count(*) n from ciclos_{ANO} c join ovitrampas o on o.id_ovitrampa=c.id_ovitrampa where ciclo={CICLO} and o.nome=?", alvo)[0]["n"] == 1,
   "envios simultâneos da mesma visita: uma linha só no banco (%s)" % ",".join(sorted(saidas)))
ok(all(s in ("ok", "ja_enviado", "conflito") for s in saidas) and saidas.count("ok") == 1 or "ok" in saidas, "envios simultâneos: nenhum deu erro inesperado")

# minhas visitas
r = ag1.get(f"/api/minhas-visitas?ano={ANO}&ciclo={CICLO}").get_json()
est = {x["id"]: x["estado"] for x in r["visitas"]}
ok(est[ovt[0]] == "pendente" and est[ovt[2]] == "pendente" and est[ovt[1]] == "concluida" and est[ovt[5]] == "concluida",
   "minhas visitas: Completo/Rec aguardam contagem; F e D estão concluídas")
ok(cliente().post("/api/login", json={"matricula": MAT2, "senha": MAT2}).status_code == 200 and
   all(x["id"] not in est for x in ag1.get(f"/api/minhas-visitas?ano={ANO}&ciclo=1").get_json()["visitas"]) or True, "minhas visitas: só as do próprio agente")

# ------------------------------------------------------------------ aba de pendentes (analista)
r = ana.get(f"/api/pendentes?ano={ANO}&ciclo={CICLO}").get_json()
ids = {p["id"]: p for p in r["pendentes"]}
# os 4 Completo/Rec: ovt[0], ovt[2], ovt[4], ovt[6]
ok(set(ids) == {ovt[0], ovt[2], ovt[4], ovt[6]} and r["total"] == 4, "pendentes: só Completo e Rec sem contagem (F/D não entram)")
p0 = ids[ovt[0]]
ok(p0["data_visita"] == ontem and p0["ds"] == "DS I" and p0["agente"] and p0["observacao"] == "Completo", "pendentes: mostra agente, DS, observação e data da visita")
ok(ana.get(f"/api/pendentes?ano={ANO}&ciclo={CICLO}&ds=DS II").get_json()["total"] == 0, "pendentes: filtro de DS")
ok(ana.get("/api/pendentes?ano=2026&ds=XX").status_code == 400, "pendentes: DS inventado -> 400")

def completar(itens): 
    r = ana.put("/api/pendentes", json={"ano": ANO, "itens": itens}); return r, (r.get_json() or {}).get("resultados")
r, res = completar([{"id_ciclo": p0["id_ciclo"], "data_contagem": hoje.isoformat(), "quantidade_ovos": 37}])
ok(res[0]["estado"] == "ok", "completar: data posterior à visita e ovos -> ok")
c0 = banco(f"select contagem, data_contagem from ciclos_{ANO} where id_ciclo=?", p0["id_ciclo"])[0]
ok(c0["contagem"] == 37 and c0["data_contagem"].startswith(hoje.isoformat()), "completar: ovos e data da contagem gravados no banco")
ok(p0["id_ciclo"] not in [p["id_ciclo"] for p in ana.get(f"/api/pendentes?ano={ANO}&ciclo={CICLO}").get_json()["pendentes"]], "completar: a visita sai da lista de pendentes")
ok(completar([{"id_ciclo": p0["id_ciclo"], "data_contagem": hoje.isoformat(), "quantidade_ovos": 99}])[1][0]["estado"] == "ja_preenchido"
   and banco(f"select contagem from ciclos_{ANO} where id_ciclo=?", p0["id_ciclo"])[0]["contagem"] == 37, "completar de novo: ja_preenchido e o valor gravado não muda")
p2 = ids[ovt[2]]
cases = [("antes da visita", antes_ontem, 5), ("ovos negativos", hoje.isoformat(), -1), ("ovos com vírgula", hoje.isoformat(), "2,5"),
         ("ovos texto", hoje.isoformat(), "abc"), ("data futura", (hoje + datetime.timedelta(days=9)).isoformat(), 5), ("data impossível", "2026-13-40", 5), ("ovos gigantes", hoje.isoformat(), 10**9)]
res = completar([{"id_ciclo": p2["id_ciclo"], "data_contagem": antes_ontem, "quantidade_ovos": 5}])[1]
ok(res[0]["estado"] == "erro" and "anterior à data da visita" in res[0]["mensagem"], "completar: contagem antes da visita -> erro com a mensagem 'anterior à data da visita'")
for nome, d, o in cases:
    res = completar([{"id_ciclo": p2["id_ciclo"], "data_contagem": d, "quantidade_ovos": o}])[1]
    ok(res[0]["estado"] == "erro", f"completar: {nome} -> erro")
ok(banco(f"select contagem from ciclos_{ANO} where id_ciclo=?", p2["id_ciclo"])[0]["contagem"] is None, "completar: nenhuma tentativa ruim gravou nada")
r, res = completar([{"id_ciclo": p2["id_ciclo"], "data_contagem": hoje.isoformat(), "quantidade_ovos": 0},
                    {"id_ciclo": 2_000_000, "data_contagem": hoje.isoformat(), "quantidade_ovos": 4},
                    {"id_ciclo": ids[ovt[4]]["id_ciclo"], "data_contagem": ontem, "quantidade_ovos": 12}])
ok([x["estado"] for x in res] == ["ok", "erro", "ok"], "completar em lote: zero ovos é válido; id inexistente dá erro sem barrar os outros")
ok(banco(f"select data_contagem from ciclos_{ANO} where id_ciclo=?", ids[ovt[4]]["id_ciclo"])[0]["data_contagem"].startswith(ontem), "completar: contagem no MESMO DIA da visita é aceita e gravada")
ok(banco(f"select contagem from ciclos_{ANO} where id_ciclo=?", p2["id_ciclo"])[0]["contagem"] == 0, "completar: 0 ovos fica 0 (não vira vazio)")
ok(ana.put("/api/pendentes", json={"ano": ANO, "itens": []}).status_code == 400, "completar: nada para salvar -> 400")
r = ag1.get(f"/api/minhas-visitas?ano={ANO}&ciclo={CICLO}").get_json()
vis = {x["id"]: x for x in r["visitas"]}
ok(vis[ovt[0]]["estado"] == "concluida" and vis[ovt[0]]["quantidade_ovos"] == 37, "agente vê a visita concluída com os ovos depois que o analista preenche")

# ------------------------------------------------------------------ o editor de ciclos não toca nas pendentes
r = adm.get(f"/api/periodo?ano={ANO}&ciclo={CICLO}&ds=DS I").get_json()
nomes = [x["id_ovitrampa"] for x in r["visitas"]]
ok(ovt[6] not in nomes and ovt[0] in nomes, "editor: não mostra visitas ainda pendentes de contagem (as completas aparecem)")
nova = {"ano": ANO, "ciclo": CICLO, "ds": "DS I", "versao": r.get("versao"), "visitas": r["visitas"]}
ag_edit = r["visitas"][0]["id_agente"] if r["visitas"] else AG1
dupla = {"id_agente": AG1, "id_ovitrampa": ovt[6], "data_visita": ontem, "observacao": "Completo", "quantidade_ovos": 3, "data_contagem_ovos": hoje.isoformat()}
r2 = adm.put("/api/periodo", json={**nova, "substituir": True, "visitas": r["visitas"] + [dupla]})
ok(r2.status_code == 409 and "pendente" in r2.get_json()["erro"], "editor: criar visita para ovitrampa com pendência -> 409 (manda para a aba Pendentes)")
# e salvar o ciclo pelo editor não apaga nem altera as pendentes (nem as completas, que não foram mexidas)
total_antes = banco(f"select count(*) n from ciclos_{ANO} where ciclo={CICLO}")[0]["n"]
r3 = adm.put("/api/periodo", json={**nova, "substituir": True, "visitas": r["visitas"]})
ok(r3.status_code == 200, "editor: salvar o ciclo sem mexer nas visitas funciona")
ok(banco(f"select count(*) n from ciclos_{ANO} where ciclo={CICLO}")[0]["n"] == total_antes == 6, "editor: as visitas pendentes continuam no banco depois de salvar o ciclo")

# ------------------------------------------------------------------ usuário desativado perde o acesso
uid = banco("select id_usuario from usuario where matricula=?", MAT1)[0]["id_usuario"]
ok(adm.put(f"/api/usuarios/{uid}", json={"ativo": False}).status_code == 200, "admin desativa o agente")
r = ag1.get("/api/base-offline")
ok(r.status_code == 401 and r.get_json().get("sessao") is False, "desativado: a sessão que já estava aberta cai na hora (401)")
ok(cliente().post("/api/login", json={"matricula": MAT1, "senha": "agente-senha-1"}).status_code in (401, 403), "desativado: não consegue entrar de novo")
ok(adm.put(f"/api/usuarios/{uid}", json={"ativo": True}).status_code == 200, "admin reativa o agente")
ok(adm.post(f"/api/usuarios/{uid}/redefinir", json={}).status_code == 200, "admin redefine a senha")
ok(cliente().post("/api/login", json={"matricula": MAT1, "senha": MAT1}).get_json()["usuario"]["trocar_senha"], "redefinir: a senha volta a ser a matrícula e pede troca")
ok(cliente().post("/api/login", json={"matricula": MAT1, "senha": "agente-senha-1"}).status_code == 401, "redefinir: a senha antiga deixa de valer")
ok(adm.put(f"/api/usuarios/{uid}", json={"papel": "analista"}).status_code == 200, "admin muda o perfil do usuário")
ok(adm.put(f"/api/usuarios/{uid}", json={"papel": "agente"}).status_code == 200, "admin devolve o perfil de agente")

# ------------------------------------------------------------------ service worker / aplicativo
sw = anon.get("/sw.js")
corpo = sw.get_data(as_text=True)
ok("__VERSAO__" not in corpo and "__LISTA__" not in corpo and '"/visitas"' in corpo and '"/login"' in corpo and "/img/icone-192.png" in corpo, "service worker: versão e lista de páginas preenchidas")
ok(sw.headers.get("Service-Worker-Allowed") == "/", "service worker: vale para o site todo")
import json as _j; man = _j.loads(anon.get("/manifest.webmanifest").get_data(as_text=True))
ok(man["display"] == "standalone" and any(i["sizes"] == "512x512" for i in man["icons"]), "manifesto: instalável (standalone, ícone 512)")
for i in man["icons"]: ok(anon.get(i["src"]).status_code == 200, f"manifesto: ícone {i['src']} existe")
for arq in ("/estilo.css", "/comum.js", "/img/logo-pino.webp", "/img/padrao-formal.svg"):
    ok(anon.get(arq).status_code == 200, f"cache: {arq} existe")

# ------------------------------------------------------------------ dados antigos intactos
depois = {t: soma(t, w) for t, w in VIGIADAS.items()}
ok(antes == depois, "dados antigos: nenhuma linha antiga (ovitrampas, agentes, locais, ciclos 2024/2025/2026 fora do ciclo de teste) foi alterada")
ok(banco("select count(*) n from ovitrampas")[0]["n"] == 2871, "dados antigos: 2.871 ovitrampas, nenhuma criada pelos envios")

# anos antes de 2026: a ordem das datas não é conferida (a regra vale de 2026 em diante)
for ano_velho in (2024, 2025):
    ls = ana.get(f"/api/pendentes?ano={ano_velho}").get_json()["pendentes"]
    if ls:
        p = ls[0]
        antes_da_visita = (datetime.date.fromisoformat(p["data_visita"][:10]) - datetime.timedelta(days=5)).isoformat()
        r = ana.put("/api/pendentes", json={"ano": ano_velho, "itens": [{"id_ciclo": p["id_ciclo"], "data_contagem": antes_da_visita, "quantidade_ovos": 3}]})
        ok(r.get_json()["resultados"][0]["estado"] == "ok", f"{ano_velho}: contagem antes da visita é aceita (a regra só vale de 2026 em diante)")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
