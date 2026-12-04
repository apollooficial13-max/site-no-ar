"""Site de Ovitrampas (Flask).

Papéis (cada pessoa entra com a sua matrícula e senha):
    agente    registra as visitas no celular, com ou sem rede (a fila fica no aparelho e sobe para o Neon quando há rede)
    analista  informa data e quantidade de ovos das visitas pendentes; edita ciclos; cadastra ovitrampas
    admin     tudo isso e ainda cadastra usuários

Rodar no computador:  python app.py   (http://localhost:5000)     Na hospedagem: gunicorn app:app
Banco:  DATABASE_URL (Neon) no arquivo .env ou nas variáveis do servidor. O SQLite (SQLITE_PATH) é só para os testes.
"""
import hashlib
import os
import re
import secrets
from datetime import date, timedelta
from functools import wraps

from flask import Flask, Response, g, jsonify, request, send_from_directory, session
from werkzeug.exceptions import HTTPException

import bd
import campo
import dados
import regras
import usuarios
from regras import (ANO_DATA_CONTAGEM_OBRIGATORIA, ANO_MAX, ANO_MIN, CICLOS, CONTAGEM_NO_MESMO_DIA, DISTRITOS, mensagem_ordem_datas, ordem_datas_ok,
                    ID_OVITRAMPA, LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, MAX_ENVIO, MAX_OVOS, MAX_VISITAS, OBSERVACOES,
                    PAPEIS, ROTULOS_OBS, COM_OVOS, Bloqueado, Conflito, ErroConfiguracao, NaoAutenticado, SemPermissao)

app = Flask(__name__)
app.json.ensure_ascii = False
app.json.sort_keys = False
app.secret_key = regras.SECRET_KEY or secrets.token_hex(32)       # sem SECRET_KEY, cada reinício derruba as sessões
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=regras.COOKIE_SEGURO,
                  PERMANENT_SESSION_LIFETIME=timedelta(days=regras.DIAS_DE_SESSAO))


# ---------------------------------------------------------------
# Validações (o servidor confere tudo de novo, mesmo que a tela já tenha conferido)
# ---------------------------------------------------------------
def inteiro(valor, nome, minimo, maximo):
    try:
        if isinstance(valor, bool):
            raise ValueError
        n = float(str(valor).strip().replace(",", ".")) if isinstance(valor, str) else float(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{nome} precisa ser um número inteiro.")
    if n != int(n) or not minimo <= n <= maximo:
        raise ValueError(f"{nome} precisa ser um número inteiro entre {minimo} e {maximo}.")
    return int(n)


def data_valida(valor, nome):
    if not isinstance(valor, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valor.strip()):
        raise ValueError(f"{nome} precisa ser uma data válida.")
    try:
        date.fromisoformat(valor.strip())
    except ValueError:
        raise ValueError(f"{nome} precisa ser uma data válida.")
    return valor.strip()


def coordenada(valor, nome, minimo, maximo):
    """Aceita vírgula ou ponto; no Recife as duas são negativas, então o sinal é forçado."""
    try:
        n = -abs(float(str(valor).strip().replace(",", ".")))
    except (TypeError, ValueError):
        raise ValueError(f"{nome} precisa ser um número (ex.: -8,0518288).")
    if n != n or n == float("-inf"):
        raise ValueError(f"{nome} precisa ser um número (ex.: -8,0518288).")
    if not minimo <= n <= maximo:
        raise ValueError(f"{nome} fora da região do Recife (precisa estar entre {str(minimo).replace('.', ',')} "
                         f"e {str(maximo).replace('.', ',')}).")
    return round(n, 7)


def periodo_do_pedido(d):
    ano = inteiro(d.get("ano"), "O ano", ANO_MIN, ANO_MAX)
    ciclo = inteiro(d.get("ciclo"), "O ciclo", CICLOS[0], CICLOS[-1])
    ds = str(d.get("ds") or "").strip().upper()
    if ds not in DISTRITOS:
        raise ValueError("Escolha o DS.")
    return ano, ciclo, ds


def limpar_cadastro(d):
    """Confere o cadastro de uma ovitrampa. O Id é gravado sem espaço (a maioria dos Ids já está assim)."""
    if not isinstance(d, dict):
        raise ValueError("Dados inválidos.")
    nome = dados.texto(d.get("id") or "")
    if not ID_OVITRAMPA.match(nome):
        raise ValueError("O Id precisa ter 3 letras e 4 números, por exemplo REC1001.")
    ds = str(d.get("ds") or "").strip().upper()
    if ds not in DISTRITOS:
        raise ValueError("Escolha o DS.")
    try:
        id_local = int(d.get("id_local"))
    except (TypeError, ValueError):
        raise ValueError("Escolha o bairro.")
    local = dados.local_por_id(id_local)
    if not local or local["distrito"] != ds:
        raise ValueError("Escolha um bairro que pertença ao DS selecionado.")
    endereco = dados.texto(d.get("endereco") or "")
    if not endereco:
        raise ValueError("Informe o endereço da ovitrampa.")
    if len(endereco) > 150:
        raise ValueError("O endereço pode ter no máximo 150 caracteres.")
    return {"nome": dados.chave_id(nome), "id_local": id_local, "endereco": endereco,
            "latitude": coordenada(d.get("latitude"), "A latitude", LAT_MIN, LAT_MAX),
            "longitude": coordenada(d.get("longitude"), "A longitude", LON_MIN, LON_MAX)}


CAMPOS_EDITAVEIS = ("id_agente", "data_visita", "observacao", "ano_recuperacao", "quantidade_ovos",
                    "data_contagem_ovos")


def limpar_visitas(ano, ciclo, ds, lista, atuais):
    """Confere as visitas e devolve cada uma com o número interno da ovitrampa (_numero_ovitrampa).
    Uma visita que já está no banco e não foi alterada passa como está (assim dados antigos fora do padrão
    não impedem salvar outras visitas); só uma visita alterada precisa estar toda dentro das regras."""
    if not isinstance(lista, list) or not lista:
        raise ValueError("Adicione ao menos uma visita.")
    if len(lista) > MAX_VISITAS:
        raise ValueError(f"No máximo {MAX_VISITAS} visitas por ciclo e DS.")
    chaves = [dados.chave_id(str(v.get("id_ovitrampa") or "")) if isinstance(v, dict) else "" for v in lista]
    ovitrampas = dados.ovitrampas_por_chaves(chaves)          # uma consulta só para a lista inteira
    ids_agentes = [v.get("id_agente") for v in lista if isinstance(v, dict) and str(v.get("id_agente") or "").isdigit()]
    agentes_ok = dados.agentes_que_existem(ids_agentes)
    guardadas = {dados.chave_id(a["id_ovitrampa"]): a for a in atuais}
    limpas, vistas = [], {}
    for i, v in enumerate(lista, 1):
        onde = f"Visita {i}: "
        try:
            if not isinstance(v, dict):
                raise ValueError("dados inválidos.")
            chave = chaves[i - 1]
            ovt = ovitrampas.get(chave)
            if not chave or not ovt:
                raise ValueError(f"o Id '{v.get('id_ovitrampa')}' não está cadastrado.")
            if ovt["distrito"] != ds:
                raise ValueError(f"a ovitrampa {ovt['nome']} é do {ovt['distrito']}, não do {ds}.")
            if chave in vistas:
                raise ValueError(f"a ovitrampa {ovt['nome']} já está na lista (visita {vistas[chave]}). "
                                 "Só pode haver uma visita por ovitrampa em cada ciclo.")
            vistas[chave] = i
            anterior = guardadas.get(chave)
            base = {"_numero_ovitrampa": ovt["id_ovitrampa"], "id_ovitrampa": ovt["nome"]}
            if anterior and all(anterior.get(k) == v.get(k) for k in CAMPOS_EDITAVEIS):
                limpas.append({**anterior, **base})           # não foi mexida: fica como está
                continue
            obs = v.get("observacao")
            if obs not in OBSERVACOES:
                raise ValueError("escolha a observação (Completo, F, E, R, D ou Rec).")
            try:
                id_agente = int(v.get("id_agente"))
            except (TypeError, ValueError):
                raise ValueError("escolha o agente na lista.")
            if id_agente not in agentes_ok:
                raise ValueError("escolha o agente na lista.")
            limpa = {**base, "id_agente": id_agente, "observacao": obs, "data_visita": None,
                     "quantidade_ovos": None, "data_contagem_ovos": None, "ano_recuperacao": None}
            if obs == "Rec" and v.get("ano_recuperacao") not in (None, ""):
                limpa["ano_recuperacao"] = inteiro(v["ano_recuperacao"], "O ano da recuperação", ANO_MIN, ano)
            if obs in COM_OVOS:
                limpa["data_visita"] = data_valida(v.get("data_visita"), "A data da visita")
                limpa["quantidade_ovos"] = inteiro(v.get("quantidade_ovos"), "A quantidade de ovos", 0, MAX_OVOS)
                if v.get("data_contagem_ovos") in (None, ""):
                    if ano >= ANO_DATA_CONTAGEM_OBRIGATORIA:
                        raise ValueError("informe a data da contagem dos ovos.")
                else:
                    limpa["data_contagem_ovos"] = data_valida(v["data_contagem_ovos"], "A data da contagem dos ovos")
                    visita, contagem = limpa["data_visita"], limpa["data_contagem_ovos"]
                    if not ordem_datas_ok(ano, visita, contagem):
                        raise ValueError(mensagem_ordem_datas().replace("A data", "a data", 1))
            limpas.append(limpa)
        except ValueError as e:
            raise ValueError(onde + str(e))
    return limpas


# ---------------------------------------------------------------
# Erros: sempre uma mensagem em português
# ---------------------------------------------------------------
def _resp(msg, codigo, **extra):
    return jsonify({"erro": msg, **extra}), codigo


@app.errorhandler(ValueError)
def _validacao(e):
    return _resp(str(e), 400)


@app.errorhandler(Conflito)
def _conflito(e):
    return _resp(str(e), 409, conflito=True)


@app.errorhandler(NaoAutenticado)
def _nao_autenticado(e):
    return _resp(str(e), 401, sessao=False)


@app.errorhandler(SemPermissao)
def _sem_permissao(e):
    return _resp(str(e), 403)


@app.errorhandler(Bloqueado)
def _bloqueado(e):
    return _resp(str(e), 429)


@app.errorhandler(ErroConfiguracao)
def _configuracao(e):
    return _resp(str(e), 503)


@app.errorhandler(Exception)
def _banco(e):
    if isinstance(e, HTTPException):                # 404, 405...: mensagem curta em JSON
        return _resp({404: "Página não encontrada.", 405: "Operação não permitida."}.get(e.code, e.description), e.code)
    integridade, dado, geral = bd.erros_do_banco()
    if isinstance(e, (integridade, dado)):
        app.logger.warning("Banco recusou o dado: %s", e)
        motivo = getattr(getattr(e, "diag", None), "message_primary", None) or str(e).splitlines()[0]
        return _resp("O banco recusou estes dados (ovitrampa repetida no ciclo ou valor fora das regras). "
                     f"Confira e tente de novo. Motivo do banco: {motivo}", 400)
    if isinstance(e, geral):
        app.logger.error("Falha no banco: %s", e)
        return _resp("Não foi possível falar com o banco de dados agora. Tente de novo em instantes.", 503)
    app.logger.exception("Erro inesperado")
    return _resp("Erro inesperado no servidor.", 500)


def corpo_json():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        raise ValueError("Pedido inválido.")
    return d


# ---------------------------------------------------------------
# Entrada: quem pode chamar a API
# ---------------------------------------------------------------
_PUBLICAS = {"/api/ping", "/api/config", "/api/login", "/api/logout"}
_SO_TROCA_DE_SENHA = {"/api/senha", "/api/eu", "/api/logout"}


def _usuario_da_sessao():
    uid = session.get("uid")
    if not uid:
        return None
    u = usuarios.por_id(uid)
    if not u or not u["ativo"]:
        session.clear()
        return None
    return u


@app.before_request
def _porteiro():
    g.usuario = None
    if not request.path.startswith("/api/"):
        return None
    # Pedidos que alteram dados só valem se vierem do próprio site (a tela manda este cabeçalho): barra formulários de outros sites.
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.headers.get("X-Requested-With") != "ovitrampas":
        return _resp("Pedido não permitido.", 400)
    if request.path in _PUBLICAS:
        return None
    u = _usuario_da_sessao()
    if not u:
        return _resp("Entre com a sua matrícula e senha.", 401, sessao=False)
    if u["trocar_senha"] and request.path not in _SO_TROCA_DE_SENHA:
        return _resp("Troque a sua senha para continuar.", 403, trocar_senha=True)
    g.usuario = u
    return None


def exige(*papeis):
    """Só os papéis listados chamam esta rota (o servidor confere; a tela só esconde o que não serve)."""
    def deco(f):
        @wraps(f)
        def interna(*a, **k):
            if g.usuario["papel"] not in papeis:
                raise SemPermissao("O seu perfil não tem acesso a esta função.")
            return f(*a, **k)
        return interna
    return deco


# ---------------------------------------------------------------
# Páginas e arquivos do aplicativo (públicos: não têm dado nenhum; os dados vêm da API, que exige entrar)
# ---------------------------------------------------------------
_PAGINAS = {"/": "index.html", "/login": "login.html", "/senha": "senha.html", "/visitas": "visitas.html",
            "/pendentes": "pendentes.html", "/usuarios": "usuarios.html", "/cadastro": "cadastro.html",
            "/coleta": "coleta.html"}
_ESTATICOS = {"/estilo.css": "estilo.css", "/comum.js": "comum.js", "/offline.js": "offline.js"}
_IMAGENS_DO_APP = ["logo-pino.webp", "hero-dashboard.webp", "icone.png", "padrao-formal.svg", "icone-192.png"]


def _arquivo(nome):
    r = send_from_directory(regras.PASTA, nome)
    r.headers["Cache-Control"] = "no-cache"
    return r


def _registrar_paginas():
    for rota, arq in {**_PAGINAS, **_ESTATICOS}.items():
        app.add_url_rule(rota, endpoint="arq_" + arq, view_func=(lambda a=arq: _arquivo(a)))


_registrar_paginas()


def _versao_do_app():
    """Muda quando qualquer arquivo do aplicativo muda: é o que faz o celular trocar o cache antigo pelo novo."""
    h = hashlib.sha256()
    for arq in sorted({*_PAGINAS.values(), *_ESTATICOS.values(), "sw.js", "manifest.webmanifest"}):
        if (regras.PASTA / arq).exists():
            h.update((regras.PASTA / arq).read_bytes())
    for arq in _IMAGENS_DO_APP:
        if (regras.PASTA / "img" / arq).exists():
            h.update((regras.PASTA / "img" / arq).read_bytes())
    return h.hexdigest()[:12]


_VERSAO = _versao_do_app()


@app.get("/sw.js")
def service_worker():
    """O service worker guarda as páginas no celular. Vai da raiz para valer para o site todo."""
    import json
    corpo = (regras.PASTA / "sw.js").read_text(encoding="utf-8")
    lista = [*_PAGINAS, *_ESTATICOS, "/manifest.webmanifest", *("/img/" + i for i in _IMAGENS_DO_APP)]
    corpo = corpo.replace("__VERSAO__", _VERSAO).replace("__LISTA__", json.dumps(lista))
    r = Response(corpo, mimetype="application/javascript")
    r.headers["Cache-Control"] = "no-cache"
    r.headers["Service-Worker-Allowed"] = "/"
    return r


@app.get("/manifest.webmanifest")
def manifesto():
    r = send_from_directory(regras.PASTA, "manifest.webmanifest", mimetype="application/manifest+json")
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/img/<nome>")
def imagem(nome):
    """Ilustrações e ícones da pasta img/ (só arquivos de imagem)."""
    if not nome.lower().endswith((".webp", ".png", ".svg")):
        return _resp("Arquivo não encontrado.", 404)
    r = send_from_directory(regras.PASTA / "img", nome)
    r.headers["Cache-Control"] = "public, max-age=86400"
    return r


# ---------------------------------------------------------------
# API
# ---------------------------------------------------------------
@app.get("/api/ping")
def ping():
    """Sem banco, sem login: só diz que o servidor está no ar (o celular usa para saber se há rede de verdade)."""
    return jsonify({"ok": True, "versao_app": _VERSAO})


@app.post("/api/login")
def entrar():
    d = corpo_json()
    u = usuarios.autenticar(d.get("matricula"), d.get("senha"))
    session.clear()
    session["uid"] = u["id_usuario"]
    session.permanent = True
    return jsonify({"usuario": usuarios.publico(u)})


@app.post("/api/logout")
def sair():
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/eu")
def quem_sou_eu():
    return jsonify({"usuario": usuarios.publico(g.usuario)})


@app.post("/api/senha")
def mudar_senha():
    d = corpo_json()
    usuarios.trocar_senha(g.usuario["id_usuario"], d.get("atual"), d.get("nova"))
    return jsonify({"usuario": usuarios.publico(usuarios.por_id(g.usuario["id_usuario"]))})


@app.get("/api/config")
def config():
    return jsonify({"ciclos": CICLOS, "ano_min": ANO_MIN, "ano_max": ANO_MAX, "distritos": DISTRITOS,
                    "observacoes": OBSERVACOES, "rotulos_obs": ROTULOS_OBS, "com_ovos": COM_OVOS,
                    "ano_data_contagem_obrigatoria": ANO_DATA_CONTAGEM_OBRIGATORIA,
                    "contagem_no_mesmo_dia": CONTAGEM_NO_MESMO_DIA, "max_ovos": MAX_OVOS,
                    "regiao": {"lat": [LAT_MIN, LAT_MAX], "lon": [LON_MIN, LON_MAX]}})


@app.get("/api/status")
def status():
    try:
        return jsonify({"ok": True, **dados.status()})
    except ErroConfiguracao as e:
        return jsonify({"ok": False, "erro": str(e)})
    except Exception as e:                          # noqa: BLE001 - o status nunca derruba a página
        app.logger.error("Status: %s", e)
        return jsonify({"ok": False, "erro": "Não foi possível falar com o banco de dados."})


@app.get("/api/resumo")
def resumo():
    anos = dados.anos_com_tabela()
    pedido = request.args.get("ano", "")
    ano = int(pedido) if pedido.isdigit() else (date.today().year if date.today().year in anos else (anos[-1] if anos else None))
    r = dados.resumo(ano)
    return jsonify({"ano": ano, "anos": anos, **r})


@app.get("/api/ovitrampas")
def ovitrampas():
    ds = request.args.get("ds", "").strip().upper() or None
    if ds and ds not in DISTRITOS:
        raise ValueError("DS inválido.")
    return jsonify({"resultados": dados.buscar_ovitrampas(request.args.get("q", ""), ds)})


@app.post("/api/ovitrampas")
@exige("analista", "admin")
def cadastrar():
    nova = dados.cadastrar_ovitrampa(limpar_cadastro(corpo_json()))
    return jsonify({"ovitrampa": nova}), 201


@app.get("/api/locais")
def locais():
    return jsonify({"distritos": DISTRITOS, "locais": dados.locais_por_ds()})


@app.get("/api/agentes")
def agentes():
    return jsonify({"agentes": dados.agentes()})


@app.get("/api/periodo")
@exige("analista", "admin")
def ler_periodo():
    ano, ciclo, ds = periodo_do_pedido(request.args)
    r = dados.consultar_ciclo(ano, ciclo, ds)
    return jsonify({"ano": ano, "ciclo": ciclo, "ds": ds, "existe": bool(r["visitas"]), **r})


@app.put("/api/periodo")
@exige("analista", "admin")
def gravar_periodo():
    d = corpo_json()
    ano, ciclo, ds = periodo_do_pedido(d)
    atuais = dados.consultar_ciclo(ano, ciclo, ds)["visitas"]
    visitas = limpar_visitas(ano, ciclo, ds, d.get("visitas"), atuais)
    r = dados.salvar_ciclo(ano, ciclo, ds, visitas, versao=d.get("versao"), substituir=bool(d.get("substituir")))
    return jsonify(r)


# ---------------------------------------------------------------
# Trabalho de campo (agente) — funciona com a fila do celular
# ---------------------------------------------------------------
@app.get("/api/base-offline")
def base_offline():
    """A lista de ovitrampas para o celular guardar. Com ?v=<versao> igual à atual, só diz que não mudou."""
    b = campo.base_offline()
    if request.args.get("v") == b["versao"]:
        return jsonify({"igual": True, "versao": b["versao"]})
    return jsonify(b)


def limpar_visita_campo(d):
    """Confere uma visita enviada pelo celular. F, E, R e D não levam data; Completo e Rec levam a data da visita
    (a contagem de ovos é do analista)."""
    if not isinstance(d, dict):
        raise ValueError("Dados inválidos.")
    hoje = date.today()
    ano = inteiro(d.get("ano"), "O ano", ANO_MIN, min(ANO_MAX, hoje.year + 1))
    ciclo = inteiro(d.get("ciclo"), "O ciclo", CICLOS[0], CICLOS[-1])
    nome = dados.texto(d.get("id") or "")
    if not nome or len(nome) > 20:
        raise ValueError("Informe o Id da ovitrampa.")
    ds = str(d.get("ds") or "").strip().upper() or None
    if ds and ds not in DISTRITOS:
        raise ValueError("DS inválido.")
    obs = d.get("observacao")
    if obs not in OBSERVACOES:
        raise ValueError("Escolha a observação (Completo, F, E, R, D ou Rec).")
    v = {"ano": ano, "ciclo": ciclo, "id": nome, "chave": dados.chave_id(nome), "ds": ds, "observacao": obs,
         "data_visita": None, "ano_recuperacao": None}
    if obs in COM_OVOS:
        v["data_visita"] = data_valida(d.get("data_visita"), "A data da visita")
        dv = date.fromisoformat(v["data_visita"])
        if dv > hoje + timedelta(days=1):
            raise ValueError("A data da visita não pode ser no futuro.")
        if not ano - 1 <= dv.year <= ano + 1:
            raise ValueError("A data da visita está muito longe do ano do ciclo.")
        if obs == "Rec" and d.get("ano_recuperacao") not in (None, ""):
            v["ano_recuperacao"] = inteiro(d["ano_recuperacao"], "O ano da recuperação", ANO_MIN, ano)
    return v


@app.post("/api/visitas/enviar")
def enviar_visitas():
    """Recebe a fila do celular. Cada visita tem o seu resultado (ok, ja_enviado, conflito, erro, outra_conta);
    o que falhar não impede as outras, e reenviar é seguro."""
    u = g.usuario
    if u["id_agente"] is None:
        raise SemPermissao("O seu usuário não está ligado a um agente; peça ao administrador.")
    itens = corpo_json().get("itens")
    if not isinstance(itens, list) or not itens:
        raise ValueError("Nada para enviar.")
    if len(itens) > MAX_ENVIO:
        raise ValueError(f"Envie no máximo {MAX_ENVIO} visitas por vez.")
    integridade, dado, _ = bd.erros_do_banco()
    resultados = []
    for it in itens:
        uuid = str(it.get("uuid") or "")[:64] if isinstance(it, dict) else ""
        try:
            if usuarios.normalizar(it.get("matricula") if isinstance(it, dict) else "") != u["matricula"]:
                r = {"estado": "outra_conta", "mensagem": "Esta visita é de outra matrícula. Entre com ela para enviar."}
            else:
                r = campo.registrar_visita(u["id_agente"], limpar_visita_campo(it))
        except ValueError as e:
            r = {"estado": "erro", "mensagem": str(e)}
        except (integridade, dado) as e:
            app.logger.warning("Banco recusou uma visita: %s", e)
            r = {"estado": "conflito", "mensagem": "O banco recusou esta visita (já existe outra para esta ovitrampa neste ciclo)."}
        resultados.append({"uuid": uuid, **r})
    return jsonify({"resultados": resultados})


@app.get("/api/minhas-visitas")
def minhas_visitas():
    u = g.usuario
    if u["id_agente"] is None:
        return jsonify({"visitas": [], "total": 0})
    ano = inteiro(request.args.get("ano") or date.today().year, "O ano", ANO_MIN, ANO_MAX)
    ciclo = request.args.get("ciclo", "")
    limite = inteiro(request.args.get("limite") or 30, "O limite", 1, 300)
    return jsonify(campo.minhas_visitas(u["id_agente"], ano, inteiro(ciclo, "O ciclo", 1, 24) if ciclo else None, limite))


# ---------------------------------------------------------------
# Pendentes de contagem (analista)
# ---------------------------------------------------------------
@app.get("/api/pendentes")
@exige("analista", "admin")
def ler_pendentes():
    ano = inteiro(request.args.get("ano") or date.today().year, "O ano", ANO_MIN, ANO_MAX)
    ciclo = request.args.get("ciclo", "")
    ds = request.args.get("ds", "").strip().upper()
    if ds and ds not in DISTRITOS:
        raise ValueError("DS inválido.")
    return jsonify({"ano": ano, **campo.pendentes(ano, inteiro(ciclo, "O ciclo", 1, 24) if ciclo else None, ds or None)})


@app.put("/api/pendentes")
@exige("analista", "admin")
def gravar_pendentes():
    d = corpo_json()
    ano = inteiro(d.get("ano"), "O ano", ANO_MIN, ANO_MAX)
    itens = d.get("itens")
    if not isinstance(itens, list) or not itens:
        raise ValueError("Preencha a data e os ovos de pelo menos uma visita.")
    if len(itens) > 500:
        raise ValueError("No máximo 500 visitas por vez.")
    hoje = date.today()
    resultados, validos = {}, []
    for i, it in enumerate(itens):
        try:
            if not isinstance(it, dict):
                raise ValueError("Dados inválidos.")
            id_ciclo = inteiro(it.get("id_ciclo"), "A visita", 1, 2_000_000_000)
            data = data_valida(it.get("data_contagem"), "A data da contagem")
            if date.fromisoformat(data) > hoje + timedelta(days=1):
                raise ValueError("A data da contagem não pode ser no futuro.")
            ovos = inteiro(it.get("quantidade_ovos"), "A quantidade de ovos", 0, MAX_OVOS)
            validos.append((i, {"id_ciclo": id_ciclo, "data_contagem": data, "quantidade_ovos": ovos}))
        except ValueError as e:
            resultados[i] = {"id_ciclo": it.get("id_ciclo") if isinstance(it, dict) else None, "estado": "erro", "mensagem": str(e)}
    if validos:
        for (i, _), r in zip(validos, campo.completar(ano, [v for _, v in validos])):
            resultados[i] = r
    return jsonify({"resultados": [resultados[i] for i in range(len(itens))]})


# ---------------------------------------------------------------
# Usuários (administrador)
# ---------------------------------------------------------------
@app.get("/api/usuarios")
@exige("admin")
def listar_usuarios():
    return jsonify(usuarios.listar(request.args.get("q", "")))


@app.post("/api/usuarios")
@exige("admin")
def criar_usuario():
    d = corpo_json()
    return jsonify({"usuario": usuarios.criar(d.get("matricula"), d.get("nome"), d.get("papel"), d.get("id_agente"))}), 201


@app.post("/api/usuarios/importar-agentes")
@exige("admin")
def importar_agentes():
    return jsonify(usuarios.importar_agentes())


@app.put("/api/usuarios/<int:id_usuario>")
@exige("admin")
def alterar_usuario(id_usuario):
    return jsonify({"usuario": usuarios.atualizar(g.usuario["id_usuario"], id_usuario, corpo_json())})


@app.post("/api/usuarios/<int:id_usuario>/redefinir")
@exige("admin")
def redefinir_senha(id_usuario):
    usuarios.redefinir_senha(id_usuario)
    return jsonify({"ok": True})


def _conferir_banco():
    """Antes de subir o site, diz no terminal se o banco (Neon) responde."""
    import bd
    if not bd.EH_POSTGRES and not regras.ARQUIVO_SQLITE:
        print("\n*** DATABASE_URL não está definida. Crie o arquivo .env (copie o .env.example) e cole a connection string do Neon. ***\n")
        return
    try:
        usuarios.garantir_tabela()
        with bd.transacao() as t:
            n = t.sql("SELECT COUNT(*) AS n FROM ovitrampas")[0]["n"]
            admins = t.sql("SELECT COUNT(*) AS n FROM usuario WHERE papel = 'admin'")[0]["n"]
        if not admins:
            print("\n*** Ainda não há administrador. Rode:  python criar_admin.py MATRICULA \"Seu nome\"  (ou defina ADMIN_INICIAL). ***\n")
        print(f"Banco conectado ({'Neon/PostgreSQL' if bd.EH_POSTGRES else 'SQLite de teste'}): {n} ovitrampas.")
    except Exception as e:                                   # o site sobe mesmo assim e mostra o erro na tela
        print(f"\n*** Não foi possível ler o banco: {e}\n    Rode  python testar_conexao.py  para ver o que está faltando. ***\n")


if __name__ == "__main__":
    _conferir_banco()
    app.run(host="127.0.0.1", port=5000, debug=False)
