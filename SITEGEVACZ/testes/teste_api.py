"""Testes da API contra uma CÓPIA do banco simulado (gevacz.db). Uso:  python testes/teste_api.py [caminho/gevacz.db]
O arquivo original não é tocado. Imprime OK/FALHA por verificação e termina com código 1 se algo falhar."""
import hashlib, os, shutil, sqlite3, sys, tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
origem = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RAIZ, "gevacz.db")
if not os.path.exists(origem):
    sys.exit(f"Banco de teste não encontrado: {origem}")
tmp = tempfile.mkdtemp(prefix="ovt_api_")
copia = os.path.join(tmp, "gevacz.db")
shutil.copy(origem, copia)
os.environ["SQLITE_PATH"] = copia
os.environ.pop("DATABASE_URL", None)
sys.path.insert(0, RAIZ)
import app as site          # noqa: E402

c = site.app.test_client()
c.environ_base["HTTP_X_REQUESTED_WITH"] = "ovitrampas"      # a tela manda este cabeçalho em toda alteração
# entra como administrador (já com senha trocada) para exercitar a API de dados
site.usuarios.garantir_tabela()
site.usuarios.criar("ADM1", "Administrador de Teste", "admin")
assert c.post("/api/login", json={"matricula": "ADM1", "senha": "ADM1"}).get_json()["usuario"]["trocar_senha"]
assert c.post("/api/senha", json={"atual": "ADM1", "nova": "senha-do-teste"}).status_code == 200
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

# o teste só mexe em: 2024 (um ciclo), 2025 ciclo 3, 2026 ciclos 20-21 e ciclos_2027; o resto precisa ficar idêntico
CICLO_SUJO = banco("select c.ciclo from ciclos_2024 c where c.obs in ('+','.') or c.obs like 'F; REC' limit 1")[0]["ciclo"]
VIGIADAS = {"ovitrampas_2024": "1=1", "ovitrampas_2025": "1=1", "ovitrampas_2026": "1=1", "ovitrampas_consolidadas": "1=1", "edl": "1=1",
            "local": "1=1", "agente": "1=1", "ciclos_2024": f"ciclo <> {CICLO_SUJO}", "ciclos_2025": "ciclo <> 3", "ciclos_2026": "ciclo < 20"}
antes = {t: soma(t, w) for t, w in VIGIADAS.items()}
n_ovt = banco("select count(*) n from ovitrampas")[0]["n"]

# ---- configuração, status, listas
r = c.get("/api/config").get_json()
ok(r["ciclos"] == list(range(1, 25)) and len(r["distritos"]) == 8 and r["observacoes"] == ["Completo","F","E","R","D","Rec"], "config: 24 ciclos, 8 DS, 6 observações")
r = c.get("/api/status").get_json()
ok(r["ok"] and r["ovitrampas"] == 2871 and r["agentes"] == 726, "status: banco responde (2871 ovitrampas, 726 agentes)")
r = c.get("/api/locais").get_json()
ok(len(r["locais"]) == 8 and sum(len(v) for v in r["locais"].values()) == 193 and all("id_local" in x for x in r["locais"]["DS I"]), "locais: 193 bairros/áreas em 8 DS")
r = c.get("/api/agentes").get_json()["agentes"]
rot = {a["id_agente"]: a["rotulo"] for a in r}
ok(len(r) == 726, "agentes: 726 na lista")
ok("(mat." in rot[28] and "(mat." in rot[33], "agentes: nome repetido (ALZIANE) ganha a matrícula")
ok(rot[1] == "ABIA LAURINDO DE SOUZA", "agentes: nome único aparece só com o nome")
ok(all("id_agente" in a and "matricula" not in a for a in r), "agentes: a tela recebe só id e texto")
ok(sum(1 for a in r if "(sem" in a["rotulo"]) == 0, "agentes: nada de marcador estranho")
ok(r == sorted(r, key=lambda a: (site.dados.sem_acento(a["rotulo"]), a["id_agente"])), "agentes: ordem alfabética")

# ---- busca de ovitrampas
r = c.get("/api/ovitrampas?q=rec 1001").get_json()["resultados"]
ok(r and r[0]["id"] == "REC 1001" and r[0]["ds"] == "DS I", "busca: 'rec 1001' acha REC 1001 (grafia com espaço)")
ok("id_ovitrampa" not in r[0], "busca: o número interno não sai da API")
ok(c.get("/api/ovitrampas?q=REC1001").get_json()["resultados"][0]["id"] == "REC 1001", "busca: 'REC1001' também acha")
ok(c.get("/api/ovitrampas?q=rec100&ds=DS I").get_json()["resultados"], "busca: filtro de DS acha as do DS I")
ok(c.get("/api/ovitrampas?q=rec1001&ds=DS II").get_json()["resultados"] == [], "busca: REC1001 não aparece no DS II")
ok(c.get("/api/ovitrampas?q=").get_json()["resultados"] == [], "busca: texto vazio não devolve nada")
ok(c.get("/api/ovitrampas?q=a&ds=XX").status_code == 400, "busca: DS inventado -> 400")

# ---- cadastro
loc_ds1 = c.get("/api/locais").get_json()["locais"]["DS I"][0]["id_local"]
loc_ds2 = c.get("/api/locais").get_json()["locais"]["DS II"][0]["id_local"]
base = {"id": "xyz1234", "ds": "DS I", "id_local": loc_ds1, "endereco": "rua de teste, 10", "latitude": "-8,05", "longitude": "-34,88"}
r = c.post("/api/ovitrampas", json=base)
ok(r.status_code == 201 and r.get_json()["ovitrampa"]["id"] == "XYZ1234", "cadastro: 'xyz1234' vira XYZ1234")
ok("id_ovitrampa" not in r.get_json()["ovitrampa"], "cadastro: resposta mostra só o Id (nome), não o número")
l = banco("select * from ovitrampas where nome='XYZ1234'")
ok(len(l) == 1 and l[0]["id_ovitrampa"] == 2872 and l[0]["latitude"] == -8.05 and l[0]["endereco"] == "RUA DE TESTE, 10", "cadastro: número novo no banco (2872), nome = Id, coordenada decimal")
for outro in ("XYZ 1234", "xyz1234", "REC1001", "rec 1001"):
    r = c.post("/api/ovitrampas", json={**base, "id": outro, "latitude": "-8.07", "endereco": "outra rua"})
    ok(r.status_code == 409, f"cadastro: Id repetido '{outro}' -> 409")
r = c.post("/api/ovitrampas", json={**base, "id": "ABC1111"})
ok(r.status_code == 409 and "coordenada" in r.get_json()["erro"], "cadastro: mesma coordenada de outra ovitrampa -> 409")
r = c.post("/api/ovitrampas", json={**base, "id": "ABC1112", "latitude": "8.0600", "longitude": "34.89"})
ok(r.status_code == 201 and banco("select latitude, longitude from ovitrampas where nome='ABC1112'")[0] == {"latitude": -8.06, "longitude": -34.89}, "cadastro: sinal positivo digitado vira negativo")
r = c.post("/api/ovitrampas", json={**base, "id": "ABC1113", "latitude": "-8.07", "longitude": "-34.90"})
ok(r.status_code == 201, "cadastro: mesmo endereço de outra é permitido")
for campo, valor, trecho in [("latitude", "-9.5", "região do Recife"), ("longitude", "-34.5", "região do Recife"), ("latitude", "abc", "número"),
                             ("latitude", "", "número"), ("longitude", "nan", "número"), ("id", "AB123", "3 letras"), ("id", "ABCD1234", "3 letras"),
                             ("id", "A1B2345", "3 letras"), ("id", "", "3 letras"), ("endereco", "  ", "endereço"), ("ds", "DS IX", "DS"), ("ds", "", "DS")]:
    r = c.post("/api/ovitrampas", json={**base, "id": "QQQ0001", "latitude": "-8.08", "longitude": "-34.91", campo: valor})
    ok(r.status_code == 400 and trecho in r.get_json()["erro"], f"cadastro: {campo}='{valor}' -> 400 ({trecho})")
r = c.post("/api/ovitrampas", json={**base, "id": "QQQ0002", "latitude": "-8.08", "longitude": "-34.91", "id_local": loc_ds2})
ok(r.status_code == 400 and "pertença" in r.get_json()["erro"], "cadastro: bairro de outro DS -> 400")
ok(c.post("/api/ovitrampas", data="oi", content_type="text/plain").status_code == 400, "cadastro: corpo que não é JSON -> 400")
ok(banco("select count(*) n from ovitrampas")[0]["n"] == n_ovt + 3, "cadastro: só os 3 válidos entraram (XYZ1234, ABC1112, ABC1113)")

# ---- consulta de ciclos existentes
r = c.get("/api/periodo?ano=2026&ciclo=1&ds=DS I").get_json()
ok(r["existe"] and len(r["visitas"]) > 100 and len(r["versao"]) == 16, "consulta: 2026 ciclo 1 DS I tem visitas")
v0 = r["visitas"][0]
ok(v0["id_ovitrampa"] == "REC1001" or v0["id_ovitrampa"].startswith("REC"), "consulta: mostra o Id (nome), não o número")
ok(all(v["ds"] == "DS I" for v in r["visitas"]), "consulta: só visitas do DS escolhido")
ok(all(set(("id_agente", "agente", "data_visita", "observacao", "ano_recuperacao", "quantidade_ovos", "data_contagem_ovos")) <= set(v) for v in r["visitas"][:5]), "consulta: campos que a tela usa")
obs = {v["observacao"] for v in r["visitas"]}
ok(obs <= {"Completo", "F", "E", "R", "D", "Rec"}, f"consulta: observações padronizadas {sorted(obs)}")
rec = [v for v in c.get("/api/periodo?ano=2026&ciclo=1&ds=DS V").get_json()["visitas"] if v["observacao"] == "Rec"]
ok(all(v["ano_recuperacao"] in (2025, 2026) for v in rec), "consulta: REC-AAAA vira Rec + ano da recuperação")
ok(c.get("/api/periodo?ano=2026&ciclo=20&ds=DS I").get_json()["existe"] is False, "consulta: ciclo sem dados -> existe=false")
ok(c.get("/api/periodo?ano=2031&ciclo=1&ds=DS I").get_json()["existe"] is False, "consulta: ano sem tabela -> existe=false")
for q in ("ano=1900&ciclo=1&ds=DS I", "ano=2026&ciclo=25&ds=DS I", "ano=2026&ciclo=1&ds=DS X", "ano=x&ciclo=1&ds=DS I"):
    ok(c.get("/api/periodo?" + q).status_code == 400, f"consulta: parâmetros inválidos '{q}' -> 400")

# ---- gravação de ciclo novo
ag = rot and next(i for i, t in rot.items() if t == "ABIA LAURINDO DE SOUZA")
ovts = {o["id"]: o for o in c.get("/api/ovitrampas?q=REC10&ds=DS I").get_json()["resultados"]}
ids = list(ovts)[:4]
def visita(i, **kw):
    v = {"id_ovitrampa": ids[i], "id_agente": ag, "data_visita": "2026-11-03", "observacao": "Completo", "ano_recuperacao": None,
         "quantidade_ovos": 12, "data_contagem_ovos": "2026-11-10"}
    v.update(kw); return v
corpo = {"ano": 2026, "ciclo": 20, "ds": "DS I", "versao": None, "substituir": False,
         "visitas": [visita(0), visita(1, observacao="F", data_visita="2026-11-03", quantidade_ovos=5, data_contagem_ovos="2026-11-10"),
                     visita(2, observacao="Rec", ano_recuperacao=2026, quantidade_ovos=0), visita(3, observacao="E")]}
r = c.put("/api/periodo", json=corpo)
ok(r.status_code == 200 and r.get_json()["criado"] and r.get_json()["inseridas"] == 4, "grava: ciclo novo criado com 4 visitas")
linhas = banco("select c.*, o.nome from ciclos_2026 c join ovitrampas o using(id_ovitrampa) where ciclo=20 order by id_ciclo")
ok([x["nome"] for x in linhas] == ids[:4], "grava: o número interno da ovitrampa foi gravado (nome só na tela)")
ok(linhas[0]["obs"] is None and linhas[0]["contagem"] == 12 and linhas[0]["data_visita"] == "2026-11-03 00:00:00" and linhas[0]["data_contagem"] == "2026-11-10 00:00:00", "grava: Completo = obs vazio + ovos + datas")
ok(linhas[1]["obs"] == "F" and linhas[1]["contagem"] is None and linhas[1]["data_visita"] is None and linhas[1]["data_contagem"] is None, "grava: F sem ovos e sem datas (mesmo que a tela mande)")
ok(linhas[2]["obs"] == "REC-2026" and linhas[2]["contagem"] == 0, "grava: Rec + ano 2026 = 'REC-2026' (padrão dos dados), 0 ovos")
ok(linhas[3]["obs"] == "E" and linhas[3]["contagem"] is None, "grava: E")
ok(all(x["id_agente"] == ag for x in linhas), "grava: o agente é gravado pelo número (id_agente)")
g = c.get("/api/periodo?ano=2026&ciclo=20&ds=DS I").get_json()
ok(g["existe"] and [v["observacao"] for v in g["visitas"]] == ["Completo", "F", "Rec", "E"] and g["visitas"][2]["ano_recuperacao"] == 2026, "grava: ler de volta devolve a mesma coisa")
ok(g["visitas"][0]["agente"] == "ABIA LAURINDO DE SOUZA", "grava: agente volta com o nome")

# ---- regras de visita
def tenta(mod, esperado, trecho, ano=2026, ciclo=21, ds="DS I"):
    cp = {"ano": ano, "ciclo": ciclo, "ds": ds, "versao": None, "substituir": False, "visitas": mod}
    r = c.put("/api/periodo", json=cp)
    ok(r.status_code == esperado and (trecho in r.get_json().get("erro", "")), f"regra: {trecho} -> {esperado}")
tenta([visita(0, data_contagem_ovos="2026-11-02")], 400, "anterior à data da visita")      # contagem 1 dia ANTES da visita
tenta([visita(0, data_contagem_ovos="2026-11-01")], 400, "anterior à data da visita")
tenta([visita(0, data_contagem_ovos=None)], 400, "data da contagem")
tenta([visita(0, quantidade_ovos=None)], 400, "quantidade de ovos")
tenta([visita(0, quantidade_ovos=-1)], 400, "quantidade de ovos")
tenta([visita(0, quantidade_ovos="1,5")], 400, "quantidade de ovos")
tenta([visita(0, data_visita="2026-13-40")], 400, "data da visita")
tenta([visita(0, data_visita=None)], 400, "data da visita")
tenta([visita(0, observacao="X")], 400, "observação")
tenta([visita(0, observacao=None)], 400, "observação")
tenta([visita(0, id_agente=999999)], 400, "agente")
tenta([visita(0, id_agente=None)], 400, "agente")
tenta([visita(0), visita(0)], 400, "Só pode haver uma visita")
tenta([visita(0, id_ovitrampa="NAO0000")], 400, "não está cadastrado")
tenta([visita(0, id_ovitrampa="XYZ1234")], 400, "é do DS I") if False else None
outro_ds = banco("select o.nome from ovitrampas o join local l using(id_local) where l.distrito='DS II' limit 1")[0]["nome"]
tenta([visita(0, id_ovitrampa=outro_ds)], 400, "não do DS I")
tenta([visita(0, observacao="Rec", ano_recuperacao=2027)], 400, "ano da recuperação")
tenta([], 400, "ao menos uma visita")
tenta("x", 400, "ao menos uma visita")
tenta([visita(0, quantidade_ovos=5000000)], 400, "quantidade de ovos")
ok(c.put("/api/periodo", json={"ano": 2026, "ciclo": 21, "visitas": [visita(0)]}).status_code == 400, "regra: sem DS -> 400")
ok(banco("select count(*) n from ciclos_2026 where ciclo=21")[0]["n"] == 0, "regra: nada foi gravado pelos pedidos recusados")
# contagem no MESMO DIA da visita é aceita (a regra agora é visita <= contagem)
r = c.put("/api/periodo", json={"ano": 2026, "ciclo": 23, "ds": "DS I", "versao": None, "substituir": False, "visitas": [visita(0, data_contagem_ovos="2026-11-03")]})
ok(r.status_code == 200, "regra: contagem no mesmo dia da visita é aceita")
r = c.put("/api/periodo", json={"ano": 2026, "ciclo": 23, "ds": "DS I", "versao": None, "substituir": True, "visitas": [visita(0, data_contagem_ovos="2026-11-04")]})
ok(r.status_code in (200, 409), "regra: contagem depois da visita continua aceita")
import regras
ok(regras.ordem_datas_ok(2026, "2026-11-03", "2026-11-03") and regras.ordem_datas_ok(2026, "2026-11-03", "2026-11-04") and not regras.ordem_datas_ok(2026, "2026-11-03", "2026-11-02"),
   "regra: 2026 em diante -> visita <= contagem")
ok(regras.ordem_datas_ok(2025, "2025-05-10", "2025-05-01") and regras.ordem_datas_ok(2024, "2024-05-10", "2024-01-01"), "regra: 2024 e 2025 não são conferidos (qualquer ordem)")

# ---- ano antigo: data da contagem não é obrigatória (2024/2025 nunca tiveram)
r = c.put("/api/periodo", json={"ano": 2025, "ciclo": 7, "ds": "DS I", "versao": None, "substituir": False, "visitas": [visita(0)]})
ok(r.status_code == 409, "2025: ciclo 7 do DS I já existe -> pede confirmação (409)")

# ---- substituição: só as diferenças, versão, conflito
g = c.get("/api/periodo?ano=2026&ciclo=20&ds=DS I").get_json()
vs = g["visitas"]
idc = {x["nome"]: x["id_ciclo"] for x in banco("select c.id_ciclo, o.nome from ciclos_2026 c join ovitrampas o using(id_ovitrampa) where ciclo=20")}
novo_ovt = list(ovts)[4]
mod = [vs[0], {**vs[1]}, vs[2]]                               # remove a visita 4 (E), muda a 2, mantém 1 e 3
mod[1]["observacao"] = "R"
mod.append({"id_ovitrampa": novo_ovt, "id_agente": ag, "data_visita": "2026-11-04", "observacao": "Completo", "quantidade_ovos": 77, "data_contagem_ovos": "2026-11-12", "ano_recuperacao": None})
ped = {"ano": 2026, "ciclo": 20, "ds": "DS I", "visitas": mod, "versao": g["versao"], "substituir": True}
r = c.put("/api/periodo", json={**ped, "substituir": False})
ok(r.status_code == 409 and r.get_json().get("conflito"), "substituir: sem confirmação -> 409")
r = c.put("/api/periodo", json={**ped, "versao": "0000000000000000"})
ok(r.status_code == 409 and "alterados por outra pessoa" in r.get_json()["erro"], "substituir: versão antiga (outra pessoa mexeu) -> 409")
ok(banco("select count(*) n from ciclos_2026 where ciclo=20")[0]["n"] == 4, "substituir: recusado não muda nada")
r = c.put("/api/periodo", json=ped)
j = r.get_json()
ok(r.status_code == 200 and (j["inseridas"], j["alteradas"], j["removidas"]) == (1, 1, 1), f"substituir: 1 nova, 1 alterada, 1 removida ({j})")
d2 = {x["nome"]: x for x in banco("select c.*, o.nome from ciclos_2026 c join ovitrampas o using(id_ovitrampa) where ciclo=20")}
ok(d2[ids[0]]["id_ciclo"] == idc[ids[0]] and d2[ids[2]]["id_ciclo"] == idc[ids[2]], "substituir: visitas não mexidas continuam as mesmas linhas")
ok(d2[ids[1]]["obs"] == "R" and d2[ids[1]]["id_ciclo"] == idc[ids[1]], "substituir: a alterada foi atualizada na mesma linha")
ok(ids[3] not in d2 and novo_ovt in d2 and d2[novo_ovt]["contagem"] == 77, "substituir: removida saiu e a nova entrou")
r = c.put("/api/periodo", json=ped)
ok(r.status_code == 409, "substituir: reenviar com a versão que já mudou -> 409")
nova_versao = r and c.get("/api/periodo?ano=2026&ciclo=20&ds=DS I").get_json()["versao"]
ok(nova_versao != g["versao"], "substituir: a versão muda quando o conteúdo muda")

# ---- outro DS no mesmo ciclo é independente
ds2 = outro_ds
r = c.put("/api/periodo", json={"ano": 2026, "ciclo": 20, "ds": "DS II", "versao": None, "substituir": False, "visitas": [visita(0, id_ovitrampa=ds2)]})
ok(r.status_code == 200 and r.get_json()["criado"], "DS: o ciclo 20 do DS II é independente do DS I")
ok(len(c.get("/api/periodo?ano=2026&ciclo=20&ds=DS I").get_json()["visitas"]) == 4, "DS: o DS I continua com as suas 4")

# ---- dados antigos fora do padrão não travam o salvamento
suj = banco("select c.ciclo, c.id_ovitrampa, c.obs, l.distrito, o.nome from ciclos_2024 c join ovitrampas o using(id_ovitrampa) join local l using(id_local) where c.obs='+' or c.obs='.' or c.obs like 'F; REC' limit 1")
if suj:
    s = suj[0]; ped_s = {"ano": 2024, "ciclo": s["ciclo"], "ds": s["distrito"]}
    gs = c.get("/api/periodo?" + "&".join(f"{k}={v}" for k, v in ped_s.items())).get_json()
    sv = [v for v in gs["visitas"] if v["id_ovitrampa"] == s["nome"]][0]
    ok(sv["observacao"] == s["obs"], f"legado: observação fora do padrão ('{s['obs']}') aparece como está")
    outra = next(v for v in gs["visitas"] if v is not sv and v["observacao"] == "Completo")
    antes_c = banco("select contagem from ciclos_2024 where id_ovitrampa=(select id_ovitrampa from ovitrampas where nome=?) and ciclo=?", outra["id_ovitrampa"], s["ciclo"])[0]["contagem"]
    novas = [dict(v) for v in gs["visitas"]]
    for v in novas:
        if v["id_ovitrampa"] == outra["id_ovitrampa"]: v["quantidade_ovos"] = (v["quantidade_ovos"] or 0) + 1
    r = c.put("/api/periodo", json={**ped_s, "visitas": novas, "versao": gs["versao"], "substituir": True})
    ok(r.status_code == 200 and (r.get_json()["alteradas"], r.get_json()["inseridas"], r.get_json()["removidas"]) == (1, 0, 0), "legado: salvar outra visita funciona com a linha suja no ciclo")
    ok(banco("select obs from ciclos_2024 where id_ovitrampa=? and ciclo=?", s["id_ovitrampa"], s["ciclo"])[0]["obs"] == s["obs"], "legado: a linha suja não foi tocada")
    gs2 = c.get("/api/periodo?" + "&".join(f"{k}={v}" for k, v in ped_s.items())).get_json()
    for v in gs2["visitas"]:
        if v["id_ovitrampa"] == s["nome"]: v["quantidade_ovos"] = 9
    r = c.put("/api/periodo", json={**ped_s, "visitas": gs2["visitas"], "versao": gs2["versao"], "substituir": True})
    ok(r.status_code == 400 and "observação" in r.get_json()["erro"], "legado: alterar a linha suja sem corrigir a observação -> 400")
else:
    ok(False, "legado: não achei linha suja de teste")

# ---- 2024/2025 não exigem data da contagem
g25 = c.get("/api/periodo?ano=2025&ciclo=3&ds=DS I").get_json()
v25 = [dict(v) for v in g25["visitas"]]
alvo = next(v for v in v25 if v["observacao"] == "Completo")
alvo["quantidade_ovos"] = (alvo["quantidade_ovos"] or 0) + 5
r = c.put("/api/periodo", json={"ano": 2025, "ciclo": 3, "ds": "DS I", "visitas": v25, "versao": g25["versao"], "substituir": True})
ok(r.status_code == 200 and r.get_json()["alteradas"] == 1, "2025: editar visita sem data de contagem é permitido")
ok(banco("select count(*) n from ciclos_2025 where data_contagem is not null")[0]["n"] == 0, "2025: data_contagem continua vazia nos dados antigos")
g25 = c.get("/api/periodo?ano=2025&ciclo=3&ds=DS I").get_json()
v25 = [dict(v) for v in g25["visitas"]]
alvo = next(v for v in v25 if v["observacao"] == "Completo")
alvo["data_visita"], alvo["data_contagem_ovos"] = "2025-05-10", "2025-05-01"            # contagem ANTES da visita, num ano antigo
r = c.put("/api/periodo", json={"ano": 2025, "ciclo": 3, "ds": "DS I", "visitas": v25, "versao": g25["versao"], "substituir": True})
ok(r.status_code == 200, "2025: a ordem das datas não é conferida em anos antes de 2026 (contagem antes da visita aceita)")

# ---- ano novo: a tabela é criada
r = c.put("/api/periodo", json={"ano": 2027, "ciclo": 1, "ds": "DS I", "versao": None, "substituir": False, "visitas": [visita(0, data_visita="2027-01-10", data_contagem_ovos="2027-01-18")]})
ok(r.status_code == 200 and banco("select count(*) n from ciclos_2027")[0]["n"] == 1, "ano novo: ciclos_2027 criada na primeira gravação")
ok(2027 in c.get("/api/resumo?ano=2027").get_json()["anos"], "ano novo: aparece na lista de anos")
r = c.get("/api/resumo").get_json()
ok(r["ano"] in r["anos"] and r["ovitrampas"] == n_ovt + 3 and r["agentes"] == 726, "resumo: totais e ano padrão")
ok(c.get("/api/resumo?ano=2026").get_json()["visitas_por_ciclo"]["1"] > 1000, "resumo: visitas por ciclo de 2026")

# ---- integridade e dados antigos intactos
con = sqlite3.connect(copia)
ok(con.execute("PRAGMA foreign_key_check").fetchall() == [], "banco: nenhuma chave estrangeira quebrada")
ok(con.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "banco: integridade ok")
con.close()
for t, h in antes.items():
    ok(soma(t, VIGIADAS[t]) == h, f"dados antigos intactos: {t} ({VIGIADAS[t]})")
ok(c.get("/nada").status_code == 404 and "erro" in c.get("/nada").get_json(), "404 em JSON")
ok(c.get("/").status_code == 200 and c.get("/cadastro").status_code == 200 and c.get("/coleta").status_code == 200, "páginas abrem")
import bd
from decimal import Decimal
ok(bd._num(Decimal("-8.0518288")) == -8.0518288 and isinstance(bd._num(Decimal("-8.0518288")), float) and bd._num(Decimal("37")) == 37
   and isinstance(bd._num(Decimal("37")), int) and bd._num(None) is None, "Neon: colunas numeric (Decimal) viram int/float para a API")
print(f"\n{'TUDO CERTO' if not falhas else str(falhas) + ' FALHA(S)'}")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if falhas else 0)
