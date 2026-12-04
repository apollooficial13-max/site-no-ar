"""O trabalho de campo e a contagem de ovos.

Agente (celular, com ou sem rede): registra a visita (ovitrampa, ciclo, data, observação). Sem ovos.
Servidor: grava em ciclos_AAAA com contagem e data_contagem vazias => visita "pendente de contagem".
Analista: aba Pendentes. Informa a data da contagem e a quantidade de ovos; a visita fica completa.
"""
import hashlib
import json

import bd
import dados
from dados import PENDENTE_SQL, _COLUNAS_OVT, _JUNCAO_OVT, _CHAVE_SQL
from regras import COM_OVOS, ROTULOS_OBS, Conflito, mensagem_ordem_datas, ordem_datas_ok


# ---------------------------------------------------------------
# Base para usar sem rede: a lista de ovitrampas
# ---------------------------------------------------------------
def base_offline():
    """Todas as ovitrampas (Id, DS, bairro, endereço, coordenadas) e uma 'versao' para o celular saber se mudou."""
    with bd.transacao() as t:
        linhas = t.sql(f"SELECT {_COLUNAS_OVT} {_JUNCAO_OVT} ORDER BY o.nome")
    lista = []
    for l in linhas:
        lat, lon = dados._float(l["latitude"]), dados._float(l["longitude"])
        lista.append([l["nome"], l["distrito"], l["bairro"], l["bairro_area"] or "", l["endereco"] or "",
                      lat, lon])
    versao = hashlib.sha256(json.dumps(lista, ensure_ascii=False).encode()).hexdigest()[:16]
    return {"versao": versao, "campos": ["id", "ds", "bairro", "area", "endereco", "latitude", "longitude"],
            "ovitrampas": lista}


# ---------------------------------------------------------------
# Registro da visita pelo agente
# ---------------------------------------------------------------
def _descricao(l, rotulos):
    obs, ano_rec = dados.ler_obs(l["obs"])
    texto = ROTULOS_OBS.get(obs, obs) + (f" ({ano_rec})" if obs == "Rec" and ano_rec else "")
    data = dados.dia(l["data_visita"])
    return (f"agente {rotulos.get(l['id_agente'], l['id_agente'])}, {texto}"
            + (f", visita em {'/'.join(reversed(data.split('-')))}" if data else ""))


def registrar_visita(id_agente, v):
    """Grava uma visita vinda do celular. Devolve {'estado': 'ok'|'ja_enviado'|'conflito'|'erro', 'mensagem': ...}.
    Reenviar a mesma visita (o envio caiu no meio) é seguro: a ovitrampa já tem a visita igual => 'ja_enviado'."""
    dados.criar_tabela_do_ano(v["ano"])
    tabela = dados.nome_tabela(v["ano"])
    with bd.transacao(escrita=True) as t:
        achada = t.sql(f"SELECT {_COLUNAS_OVT} {_JUNCAO_OVT} WHERE {_CHAVE_SQL} = ?", [v["chave"]])
        if not achada:
            return {"estado": "erro", "mensagem": f"O Id {v['id']} não está cadastrado."}
        ovt = achada[0]
        if v.get("ds") and ovt["distrito"] != v["ds"]:
            return {"estado": "erro", "mensagem": f"A ovitrampa {ovt['nome']} é do {ovt['distrito']}, não do {v['ds']}."}
        t.travar(v["ano"], v["ciclo"] * 100000 + int(ovt["id_ovitrampa"]))
        existe = t.sql(f"SELECT c.id_ciclo, c.id_agente, c.obs, c.data_visita FROM {tabela} c "
                       "WHERE c.id_ovitrampa = ? AND c.ciclo = ?", [ovt["id_ovitrampa"], v["ciclo"]])
        if existe:
            e = existe[0]
            obs_e, ano_e = dados.ler_obs(e["obs"])
            igual = (e["id_agente"] == id_agente and obs_e == v["observacao"] and dados.dia(e["data_visita"]) == v["data_visita"]
                     and (v["observacao"] != "Rec" or ano_e == v.get("ano_recuperacao")))
            if igual:
                return {"estado": "ja_enviado", "mensagem": "Esta visita já estava registrada."}
            rotulos = dados._rotulos_agentes(t)
            return {"estado": "conflito", "mensagem": f"{ovt['nome']} já tem visita no ciclo {v['ciclo']:02d} de {v['ano']}: "
                                                      + _descricao(e, rotulos) + "."}
        t.inserir(tabela, "id_ciclo", ["id_ovitrampa", "id_agente", "ciclo", "contagem", "obs", "data_visita", "data_contagem"],
                  [ovt["id_ovitrampa"], id_agente, v["ciclo"], None, dados.gravar_obs(v["observacao"], v.get("ano_recuperacao")),
                   dados.para_banco(v["data_visita"]), None])
    pendente = v["observacao"] in COM_OVOS
    return {"estado": "ok", "mensagem": "Registrada. Aguardando a contagem de ovos." if pendente else "Registrada."}


def minhas_visitas(id_agente, ano, ciclo=None, limite=300):
    """As últimas visitas do agente no ano, com o estado: 'pendente' (falta a contagem) ou 'concluida'."""
    if ano not in dados.anos_com_tabela():
        return {"visitas": [], "total": 0}
    tabela = dados.nome_tabela(ano)
    filtro = " AND c.ciclo = ?" if ciclo else ""
    valores = [id_agente] + ([ciclo] if ciclo else [])
    with bd.transacao() as t:
        total = t.sql(f"SELECT COUNT(*) AS n FROM {tabela} c WHERE c.id_agente = ?{filtro}", valores)[0]["n"]
        linhas = t.sql(
            f"SELECT c.id_ciclo, c.ciclo, c.obs, c.contagem, c.data_visita, c.data_contagem, o.nome, l.distrito, l.bairro, "
            f"CASE WHEN {PENDENTE_SQL} THEN 1 ELSE 0 END AS pendente "
            f"FROM {tabela} c JOIN ovitrampas o ON o.id_ovitrampa = c.id_ovitrampa JOIN local l ON l.id_local = o.id_local "
            f"WHERE c.id_agente = ?{filtro} ORDER BY c.ciclo DESC, c.id_ciclo DESC LIMIT ?", valores + [int(limite)])
    visitas = []
    for l in linhas:
        obs, ano_rec = dados.ler_obs(l["obs"])
        visitas.append({"id": l["nome"], "ds": l["distrito"], "bairro": l["bairro"], "ciclo": l["ciclo"],
                        "observacao": obs, "ano_recuperacao": ano_rec, "data_visita": dados.dia(l["data_visita"]),
                        "quantidade_ovos": dados._numero(l["contagem"]), "data_contagem_ovos": dados.dia(l["data_contagem"]),
                        "estado": "pendente" if l["pendente"] else "concluida"})
    return {"visitas": visitas, "total": total}


# ---------------------------------------------------------------
# Pendentes de contagem (analista)
# ---------------------------------------------------------------
def pendentes(ano, ciclo=None, ds=None, limite=500):
    if ano not in dados.anos_com_tabela():
        return {"pendentes": [], "total": 0}
    tabela = dados.nome_tabela(ano)
    filtro = (" AND c.ciclo = ?" if ciclo else "") + (" AND l.distrito = ?" if ds else "")
    valores = ([ciclo] if ciclo else []) + ([ds] if ds else [])
    base = (f"FROM {tabela} c JOIN ovitrampas o ON o.id_ovitrampa = c.id_ovitrampa JOIN local l ON l.id_local = o.id_local "
            f"WHERE {PENDENTE_SQL}{filtro}")
    with bd.transacao() as t:
        total = t.sql(f"SELECT COUNT(*) AS n {base}", valores)[0]["n"]
        linhas = t.sql(f"SELECT c.id_ciclo, c.ciclo, c.id_agente, c.obs, c.data_visita, o.nome, o.endereco, l.distrito, l.bairro, "
                       f"l.bairro_area {base} ORDER BY c.ciclo, l.distrito, o.nome LIMIT ?", valores + [int(limite)])
        rotulos = dados._rotulos_agentes(t)
    lista = []
    for l in linhas:
        obs, ano_rec = dados.ler_obs(l["obs"])
        lista.append({"id_ciclo": l["id_ciclo"], "ciclo": l["ciclo"], "id": l["nome"], "ds": l["distrito"],
                      "bairro": dados._rotulo_local(l["bairro"], l["bairro_area"]), "endereco": l["endereco"],
                      "agente": rotulos.get(l["id_agente"], f"(sem cadastro: {l['id_agente']})"),
                      "observacao": obs, "ano_recuperacao": ano_rec, "data_visita": dados.dia(l["data_visita"])})
    return {"pendentes": lista, "total": total}


def completar(ano, itens):
    """Grava data da contagem e ovos nas visitas pendentes. Cada item: {id_ciclo, data_contagem, quantidade_ovos}
    (já validados). Devolve uma resposta por item; um item com problema não impede os outros."""
    tabela = dados.nome_tabela(ano)
    resultados = []
    with bd.transacao(escrita=True) as t:
        t.travar(ano, 99999)
        for it in itens:
            achada = t.sql(f"SELECT c.id_ciclo, c.contagem, c.data_contagem, c.data_visita, c.obs FROM {tabela} c WHERE c.id_ciclo = ?",
                           [it["id_ciclo"]])
            if not achada:
                resultados.append({"id_ciclo": it["id_ciclo"], "estado": "erro", "mensagem": "Visita não encontrada (foi removida?)."})
                continue
            l = achada[0]
            if not t.sql(f"SELECT 1 AS x FROM {tabela} c WHERE c.id_ciclo = ? AND {PENDENTE_SQL}", [it["id_ciclo"]]):
                resultados.append({"id_ciclo": it["id_ciclo"], "estado": "ja_preenchido",
                                   "mensagem": "Esta visita já foi preenchida por outra pessoa."})
                continue
            visita = dados.dia(l["data_visita"])
            contagem = it["data_contagem"]
            if not ordem_datas_ok(ano, visita, contagem):
                resultados.append({"id_ciclo": it["id_ciclo"], "estado": "erro", "mensagem": mensagem_ordem_datas(visita)})
                continue
            t.sql(f"UPDATE {tabela} SET contagem = ?, data_contagem = ? WHERE id_ciclo = ?",
                  [it["quantidade_ovos"], dados.para_banco(contagem), it["id_ciclo"]])
            resultados.append({"id_ciclo": it["id_ciclo"], "estado": "ok", "mensagem": "Salva."})
    return resultados
