"""Tudo o que lê e grava no banco: locais, ovitrampas, agentes e as visitas (tabelas ciclos_AAAA).

Tabelas (já existem no banco; só ciclos_AAAA de um ano novo é criada pelo site):
    local        id_local, distrito, bairro, bairro_area
    ovitrampas   id_ovitrampa (número interno), id_local, nome (= o Id que as pessoas veem, ex.: REC 1001),
                 endereco, latitude, longitude
    agente       id_agente, nome, matricula
    ciclos_AAAA  id_ciclo, id_ovitrampa (número interno), id_agente, ciclo, contagem, obs, data_visita, data_contagem

O número interno da ovitrampa nunca aparece nas telas: elas mostram e recebem sempre o NOME.
Uma sessão de visitas é sempre de um ano, um ciclo e um DS.
"""
import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import date, datetime

import bd
from regras import (ANO_MAX, ANO_MIN, CICLOS, DISTRITOS, LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, Conflito)


# ---------------------------------------------------------------
# Textos e datas
# ---------------------------------------------------------------
def texto(valor):
    """Tira espaços sobrando e deixa em MAIÚSCULAS."""
    return " ".join(str(valor).split()).upper()


def chave_id(valor):
    """'rec 1001', 'REC1001' e 'Rec  1001' viram 'REC1001': a busca ignora espaços e maiúsculas."""
    return "".join(str(valor).split()).upper()


def sem_acento(valor):
    return unicodedata.normalize("NFD", str(valor)).encode("ascii", "ignore").decode().upper()


def _float(valor):
    """Coordenada como número; se a coluna for texto ('-8,0194858'), aceita a vírgula; se não der, None (sem coordenada)."""
    if valor is None or valor == "":
        return None
    try:
        return float(str(valor).strip().replace(",", ".")) if isinstance(valor, str) else float(valor)
    except ValueError:
        return None


def dia(valor):
    """A tabela guarda data e hora (ou texto, no SQLite); o formulário usa só o dia: 'AAAA-MM-DD'."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor)[:10]


def para_banco(valor):
    """'AAAA-MM-DD' -> 'AAAA-MM-DD 00:00:00' (aceito pelo SQLite e pelo PostgreSQL)."""
    return f"{valor} 00:00:00" if valor else None


def ler_obs(bruto):
    """(observação padrão, ano da recuperação) a partir do que está na coluna obs.
    Nos dados: 'Completo' é vazio; 'REC-2025' = recuperada em 2025; 'REC' sem ano também existe (2024 e 2025).
    Um valor que não dá para entender volta como está (o servidor não deixa salvar uma linha alterada com ele)."""
    if bruto is None or str(bruto).strip() == "":
        return "Completo", None
    t = " ".join(str(bruto).split()).upper()
    if t == "COMPLETO":
        return "Completo", None
    if t in ("F", "E", "R", "D"):
        return t, None
    if re.match(r"^\W*REC\b", t) and ";" not in t:
        ano = re.search(r"(?<!\d)(\d{4})(?!\d)", t)
        return "Rec", int(ano.group(1)) if ano else None
    return str(bruto).strip(), None


def gravar_obs(observacao, ano_recuperacao=None):
    """O que vai na coluna obs, no mesmo padrão dos dados que já existem."""
    if observacao == "Completo":
        return None
    if observacao == "Rec":
        return f"REC-{int(ano_recuperacao)}" if ano_recuperacao else "REC"
    return observacao


def coordenada_valida(lat, lon):
    return lat is not None and lon is not None and LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX


# ---------------------------------------------------------------
# Tabelas de ano
# ---------------------------------------------------------------
def nome_tabela(ano):
    """'ciclos_2026'. O ano é conferido como número, então o nome nunca carrega texto de fora."""
    ano = int(ano)
    if not ANO_MIN <= ano <= ANO_MAX:
        raise ValueError(f"Ano fora do intervalo {ANO_MIN}-{ANO_MAX}.")
    return f"ciclos_{ano}"


def _nomes_de_tabelas(t):
    if bd.EH_POSTGRES:
        linhas = t.sql("SELECT table_name AS n FROM information_schema.tables WHERE table_schema = current_schema()")
    else:
        linhas = t.sql("SELECT name AS n FROM sqlite_master WHERE type = 'table'")
    return {l["n"] for l in linhas}


def anos_com_tabela():
    with bd.transacao() as t:
        nomes = _nomes_de_tabelas(t)
    return sorted(int(n[-4:]) for n in nomes if re.fullmatch(r"ciclos_\d{4}", n))


def criar_tabela_do_ano(ano):
    """Cria ciclos_AAAA (mesmas colunas das tabelas existentes) se ainda não existir."""
    tabela = nome_tabela(ano)
    with bd.transacao(escrita=True) as t:
        if tabela in _nomes_de_tabelas(t):
            return
        t.travar(727, 1)
        chave = "integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY" if bd.EH_POSTGRES else "INTEGER PRIMARY KEY"
        tempo = "timestamp" if bd.EH_POSTGRES else "DATETIME"
        t.sql(f"""CREATE TABLE IF NOT EXISTS {tabela} (
            id_ciclo      {chave},
            id_ovitrampa  INTEGER NOT NULL REFERENCES ovitrampas(id_ovitrampa),
            id_agente     INTEGER NOT NULL REFERENCES agente(id_agente),
            ciclo         INTEGER NOT NULL CHECK (ciclo BETWEEN {CICLOS[0]} AND {CICLOS[-1]}),
            contagem      INTEGER CHECK (contagem IS NULL OR contagem >= 0),
            obs           VARCHAR,
            data_visita   {tempo},
            data_contagem {tempo},
            UNIQUE (id_ovitrampa, ciclo)
        )""")


# ---------------------------------------------------------------
# Locais
# ---------------------------------------------------------------
def _rotulo_local(bairro, area):
    return bairro if not area or sem_acento(area) == sem_acento(bairro) else f"{bairro} · {area}"


def locais_por_ds():
    """{DS: [{id_local, bairro, area, rotulo}]} para o cadastro escolher o bairro."""
    with bd.transacao() as t:
        linhas = t.sql("SELECT id_local, distrito, bairro, bairro_area FROM local")
    por_ds = {ds: [] for ds in DISTRITOS}
    for l in linhas:
        if l["distrito"] in por_ds:
            por_ds[l["distrito"]].append({"id_local": l["id_local"], "bairro": l["bairro"], "area": l["bairro_area"],
                                          "rotulo": _rotulo_local(l["bairro"], l["bairro_area"])})
    for lista in por_ds.values():
        lista.sort(key=lambda x: (sem_acento(x["bairro"]), sem_acento(x["area"] or "")))
    return por_ds


def local_por_id(id_local):
    with bd.transacao() as t:
        achado = t.sql("SELECT id_local, distrito, bairro, bairro_area FROM local WHERE id_local = ?", [id_local])
    return achado[0] if achado else None


# ---------------------------------------------------------------
# Ovitrampas
# ---------------------------------------------------------------
_COLUNAS_OVT = ("o.id_ovitrampa, o.nome, o.endereco, o.latitude, o.longitude, "
                "l.distrito, l.bairro, l.bairro_area")
_JUNCAO_OVT = "FROM ovitrampas o JOIN local l ON l.id_local = o.id_local"
_CHAVE_SQL = "REPLACE(UPPER(o.nome), ' ', '')"


def _para_api(l):
    """A ovitrampa como as telas a usam. O número interno não sai daqui: 'id' é o NOME cadastrado."""
    lat = _float(l["latitude"])
    lon = _float(l["longitude"])
    return {"id": l["nome"], "ds": l["distrito"], "bairro": l["bairro"], "area": l["bairro_area"],
            "endereco": l["endereco"], "latitude": lat, "longitude": lon,
            "coordenada_valida": coordenada_valida(lat, lon)}


def buscar_ovitrampas(consulta, ds=None, limite=12):
    """Procura pelo Id digitado (ignora espaços e maiúsculas): primeiro os que começam igual, depois os que contêm."""
    q = re.sub(r"[^A-Z0-9]", "", str(consulta).upper())
    if not q:
        return []
    filtro_ds = " AND l.distrito = ?" if ds else ""
    valores = [f"%{q}%"] + ([ds] if ds else []) + [f"{q}%", int(limite)]
    with bd.transacao() as t:
        linhas = t.sql(f"SELECT {_COLUNAS_OVT} {_JUNCAO_OVT} WHERE {_CHAVE_SQL} LIKE ?{filtro_ds} "
                       f"ORDER BY CASE WHEN {_CHAVE_SQL} LIKE ? THEN 0 ELSE 1 END, o.nome LIMIT ?", valores)
    return [_para_api(l) for l in linhas]


def ovitrampas_por_chaves(chaves):
    """{chave_id: linha} das ovitrampas que existem entre as chaves pedidas (com o número interno)."""
    chaves = list({c for c in chaves if c})
    achadas = {}
    with bd.transacao() as t:
        for i in range(0, len(chaves), 500):
            parte = chaves[i:i + 500]
            marcas = ", ".join("?" * len(parte))
            for l in t.sql(f"SELECT {_COLUNAS_OVT} {_JUNCAO_OVT} WHERE {_CHAVE_SQL} IN ({marcas})", parte):
                achadas[chave_id(l["nome"])] = l
    return achadas


def cadastrar_ovitrampa(d):
    """Grava a ovitrampa (já validada). O banco ganha um número interno novo; o site só mostra o NOME (o Id).

    Não pode duplicar: o mesmo Id ou a mesma coordenada de outra ovitrampa (o mesmo endereço pode ter
    várias ovitrampas, como já acontece nos dados)."""
    chave = chave_id(d["nome"])
    with bd.transacao(escrita=True) as t:
        t.travar(727, 2)   # dois cadastros ao mesmo tempo viram fila
        igual = t.sql(f"SELECT o.nome, l.distrito, l.bairro {_JUNCAO_OVT} WHERE {_CHAVE_SQL} = ?", [chave])
        if igual:
            raise Conflito(f"O Id '{igual[0]['nome']}' já está cadastrado ({igual[0]['distrito']}, {igual[0]['bairro']}).")
        mesma = t.sql("SELECT o.nome FROM ovitrampas o WHERE ABS(CAST(o.latitude AS DOUBLE PRECISION) - ?) < 0.000001 "
                      "AND ABS(CAST(o.longitude AS DOUBLE PRECISION) - ?) < 0.000001", [d["latitude"], d["longitude"]])
        if mesma:
            raise Conflito(f"Já existe a ovitrampa '{mesma[0]['nome']}' exatamente nesta coordenada.")
        novo = t.inserir("ovitrampas", "id_ovitrampa", ["id_local", "nome", "endereco", "latitude", "longitude"],
                         [d["id_local"], d["nome"], d["endereco"], d["latitude"], d["longitude"]])
        linha = t.sql(f"SELECT {_COLUNAS_OVT} {_JUNCAO_OVT} WHERE o.id_ovitrampa = ?", [novo])[0]
    return _para_api(linha)


# ---------------------------------------------------------------
# Agentes
# ---------------------------------------------------------------
def _rotulos_agentes(t):
    """{id_agente: texto mostrado}. Só o nome; quando dois agentes têm o mesmo nome, a matrícula desempata."""
    linhas = t.sql("SELECT id_agente, nome, matricula FROM agente")
    repetidos = Counter(sem_acento(" ".join(str(l["nome"]).split())) for l in linhas)
    rotulos = {}
    for l in linhas:
        nome = " ".join(str(l["nome"]).split())
        if repetidos[sem_acento(nome)] > 1:
            nome += f" (mat. {l['matricula']})" if l["matricula"] else f" (código {l['id_agente']})"
        rotulos[l["id_agente"]] = nome
    return rotulos


def agentes():
    """[{id_agente, rotulo}] em ordem alfabética (sem diferenciar acentos)."""
    with bd.transacao() as t:
        rotulos = _rotulos_agentes(t)
    lista = [{"id_agente": i, "rotulo": r} for i, r in rotulos.items()]
    lista.sort(key=lambda a: (sem_acento(a["rotulo"]), a["id_agente"]))
    return lista


def agentes_que_existem(ids):
    """Quais dos números de agente existem na tabela (para conferir o que a tela mandou)."""
    ids = list({int(i) for i in ids})
    achados = set()
    with bd.transacao() as t:
        for i in range(0, len(ids), 500):
            parte = ids[i:i + 500]
            marcas = ", ".join("?" * len(parte))
            achados.update(l["id_agente"] for l in t.sql(f"SELECT id_agente FROM agente WHERE id_agente IN ({marcas})", parte))
    return achados


# ---------------------------------------------------------------
# Resumo e status
# ---------------------------------------------------------------
def status():
    with bd.transacao() as t:
        return {"banco": "PostgreSQL (Neon)" if bd.EH_POSTGRES else "SQLite (banco simulado)",
                "ovitrampas": t.sql("SELECT COUNT(*) AS n FROM ovitrampas")[0]["n"],
                "agentes": t.sql("SELECT COUNT(*) AS n FROM agente")[0]["n"],
                "locais": t.sql("SELECT COUNT(*) AS n FROM local")[0]["n"]}


def resumo(ano):
    with bd.transacao() as t:
        r = {"ovitrampas": t.sql("SELECT COUNT(*) AS n FROM ovitrampas")[0]["n"],
             "agentes": t.sql("SELECT COUNT(*) AS n FROM agente")[0]["n"], "visitas_por_ciclo": {}, "pendentes": 0}
        if ano is not None and nome_tabela(ano) in _nomes_de_tabelas(t):
            r["visitas_por_ciclo"] = {str(l["ciclo"]): l["n"] for l in
                                      t.sql(f"SELECT ciclo, COUNT(*) AS n FROM {nome_tabela(ano)} GROUP BY ciclo")}
            r["pendentes"] = t.sql(f"SELECT COUNT(*) AS n FROM {nome_tabela(ano)} c WHERE {PENDENTE_SQL}")[0]["n"]
    return r


# ---------------------------------------------------------------
# Visitas (um ano, um ciclo, um DS)
# ---------------------------------------------------------------
def _numero(valor):
    return None if valor is None else int(valor)


# Visita "pendente de contagem": o agente já registrou a visita (Completo ou Rec), mas o analista ainda não informou a data
# e a quantidade de ovos. Não há coluna de status: é só a combinação visita preenchida + contagem vazia.
PENDENTE_SQL = ("c.contagem IS NULL AND c.data_contagem IS NULL AND c.data_visita IS NOT NULL "
                "AND (c.obs IS NULL OR SUBSTR(UPPER(c.obs), 1, 3) = 'REC')")


def _ler(t, tabela, ciclo, ds):
    """As visitas do ciclo e DS que o editor mostra. As pendentes de contagem ficam de fora: são tratadas na aba do
    analista e o editor nunca as altera nem as remove."""
    return t.sql(
        f"SELECT c.id_ciclo, c.id_ovitrampa, c.id_agente, c.contagem, c.obs, c.data_visita, c.data_contagem, "
        f"o.nome, o.endereco, o.latitude, o.longitude, l.distrito, l.bairro, l.bairro_area "
        f"FROM {tabela} c JOIN ovitrampas o ON o.id_ovitrampa = c.id_ovitrampa "
        f"JOIN local l ON l.id_local = o.id_local WHERE c.ciclo = ? AND l.distrito = ? AND NOT ({PENDENTE_SQL}) "
        f"ORDER BY c.id_ciclo", [ciclo, ds])


def _conferir_sem_pendente(t, tabela, ciclo, numeros):
    """Uma ovitrampa só tem uma visita por ciclo: se já há uma pendente de contagem, o editor não pode criar outra."""
    numeros = list({int(n) for n in numeros})
    for i in range(0, len(numeros), 500):
        parte = numeros[i:i + 500]
        marcas = ", ".join("?" * len(parte))
        achadas = t.sql(f"SELECT o.nome FROM {tabela} c JOIN ovitrampas o ON o.id_ovitrampa = c.id_ovitrampa "
                        f"WHERE c.ciclo = ? AND c.id_ovitrampa IN ({marcas}) AND {PENDENTE_SQL}", [ciclo] + parte)
        if achadas:
            raise Conflito(f"A ovitrampa {achadas[0]['nome']} já tem uma visita pendente de contagem neste ciclo. "
                           "Informe a contagem na aba Pendentes em vez de criar outra visita.")


def _conteudo(l):
    """O que identifica o conteúdo de uma linha (do jeito que a tela o enxerga)."""
    obs, ano_rec = ler_obs(l["obs"])
    return [l["id_ovitrampa"], l["id_agente"], _numero(l["contagem"]), obs, ano_rec,
            dia(l["data_visita"]), dia(l["data_contagem"])]


def versao_de(linhas):
    """Impressão digital do conteúdo. Serve para perceber que outra pessoa mudou os dados depois que você
    abriu a cópia (não precisa de coluna extra na tabela)."""
    base = sorted((_conteudo(l) for l in linhas), key=lambda x: x[0])
    return hashlib.sha256(json.dumps(base).encode()).hexdigest()[:16]


def _visitas(linhas, rotulos):
    visitas = []
    for l in linhas:
        lat = _float(l["latitude"])
        lon = _float(l["longitude"])
        obs, ano_rec = ler_obs(l["obs"])
        visitas.append({
            "id_ovitrampa": l["nome"], "ds": l["distrito"], "bairro": l["bairro"], "area": l["bairro_area"],
            "endereco": l["endereco"], "latitude": lat, "longitude": lon, "coordenada_valida": coordenada_valida(lat, lon),
            "id_agente": l["id_agente"], "agente": rotulos.get(l["id_agente"], f"(sem cadastro: {l['id_agente']})"),
            "data_visita": dia(l["data_visita"]), "observacao": obs, "ano_recuperacao": ano_rec,
            "quantidade_ovos": _numero(l["contagem"]), "data_contagem_ovos": dia(l["data_contagem"])})
    return visitas


def consultar_ciclo(ano, ciclo, ds):
    """{'visitas': [...], 'versao': ...}. Ciclo sem dados volta com a lista vazia."""
    tabela = nome_tabela(ano)
    with bd.transacao() as t:
        if tabela not in _nomes_de_tabelas(t):
            return {"visitas": [], "versao": versao_de([])}
        linhas = _ler(t, tabela, ciclo, ds)
        rotulos = _rotulos_agentes(t)
    return {"visitas": _visitas(linhas, rotulos), "versao": versao_de(linhas)}


def _valores(ciclo, v):
    return [v["_numero_ovitrampa"], v["id_agente"], ciclo, v["quantidade_ovos"],
            gravar_obs(v["observacao"], v.get("ano_recuperacao")),
            para_banco(v["data_visita"]), para_banco(v["data_contagem_ovos"])]


def salvar_ciclo(ano, ciclo, ds, visitas, versao=None, substituir=False):
    """Cria o ciclo (deste DS) ou, se já existir e a substituição foi confirmada, aplica só as diferenças:
    visita nova entra, visita alterada é atualizada, visita removida sai; as demais não são tocadas.

    Tudo numa transação, com uma trava por (ano, ciclo, DS) e a conferência da 'versao', que impede que
    alguém sobrescreva o trabalho de outra pessoa."""
    criar_tabela_do_ano(ano)
    tabela = nome_tabela(ano)
    with bd.transacao(escrita=True) as t:
        t.travar(ano, ciclo * 100 + DISTRITOS.index(ds))
        atuais = _ler(t, tabela, ciclo, ds)
        colunas = ["id_ovitrampa", "id_agente", "ciclo", "contagem", "obs", "data_visita", "data_contagem"]
        if not atuais:
            _conferir_sem_pendente(t, tabela, ciclo, [v["_numero_ovitrampa"] for v in visitas])
            if substituir:
                raise Conflito("Estes dados foram removidos por outra pessoa depois que você abriu a cópia. "
                               "Consulte o ciclo de novo.")
            t.inserir_varias(tabela, "id_ciclo", colunas, [_valores(ciclo, v) for v in visitas])
            resultado = {"criado": True, "inseridas": len(visitas), "alteradas": 0, "removidas": 0}
        else:
            if not substituir:
                raise Conflito("Já existem dados neste ciclo para este DS. Confirme a substituição para continuar.")
            if versao != versao_de(atuais):
                raise Conflito("Estes dados foram alterados por outra pessoa depois que você abriu a cópia. "
                               "Consulte o ciclo de novo.")
            antes = {l["id_ovitrampa"]: l for l in atuais}
            depois = {v["_numero_ovitrampa"]: v for v in visitas}
            novas = [v for n, v in depois.items() if n not in antes]
            _conferir_sem_pendente(t, tabela, ciclo, [v["_numero_ovitrampa"] for v in novas])
            mudadas = [(antes[n], v) for n, v in depois.items()
                       if n in antes and _conteudo(antes[n]) != [n, v["id_agente"], v["quantidade_ovos"],
                                                                 v["observacao"], v.get("ano_recuperacao"),
                                                                 v["data_visita"], v["data_contagem_ovos"]]]
            removidas = [antes[n]["id_ciclo"] for n in antes if n not in depois]
            t.inserir_varias(tabela, "id_ciclo", colunas, [_valores(ciclo, v) for v in novas])
            t.varios(f"UPDATE {tabela} SET id_agente = ?, contagem = ?, obs = ?, data_visita = ?, data_contagem = ? "
                     "WHERE id_ciclo = ?",
                     [[v["id_agente"], v["quantidade_ovos"], gravar_obs(v["observacao"], v.get("ano_recuperacao")),
                       para_banco(v["data_visita"]), para_banco(v["data_contagem_ovos"]), l["id_ciclo"]]
                      for l, v in mudadas])
            t.varios(f"DELETE FROM {tabela} WHERE id_ciclo = ?", [[i] for i in removidas])
            resultado = {"criado": False, "inseridas": len(novas), "alteradas": len(mudadas),
                         "removidas": len(removidas)}
        resultado["versao"] = versao_de(_ler(t, tabela, ciclo, ds))
    return resultado
