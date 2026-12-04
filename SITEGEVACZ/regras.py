"""Configurações e regras compartilhadas. Um banco só: o Neon (PostgreSQL), ou o arquivo SQLite de teste."""
import os
import re
from pathlib import Path

from dotenv import load_dotenv

PASTA = Path(__file__).parent
load_dotenv(PASTA / ".env")

# DATABASE_URL = connection string do Neon (postgresql://...), definida no arquivo .env. É o banco do site.
# SQLITE_PATH é só para testes com uma cópia local da estrutura (não é usado se não for definida).
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
ARQUIVO_SQLITE = Path(os.getenv("SQLITE_PATH").strip()) if os.getenv("SQLITE_PATH", "").strip() else None

# Segurança do login. SECRET_KEY assina o cookie de sessão: defina uma frase longa e secreta (a mesma em todas as cópias
# do servidor). COOKIE_SEGURO=1 quando o site roda em HTTPS (hospedagem). ADMIN_INICIAL="MATRICULA:Nome" cria o primeiro
# administrador (senha inicial = a matrícula) se ainda não existir nenhum.
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
COOKIE_SEGURO = os.getenv("COOKIE_SEGURO", "").strip() == "1"
ADMIN_INICIAL = os.getenv("ADMIN_INICIAL", "").strip()
DIAS_DE_SESSAO = 30                  # quanto tempo o celular continua "entrado" sem precisar digitar a senha de novo
MAX_TENTATIVAS = 5                   # erros de senha seguidos até bloquear a matrícula por um tempo
BLOQUEIO_SEGUNDOS = 600
PAPEIS = ["agente", "analista", "admin"]
ROTULOS_PAPEL = {"agente": "Agente", "analista": "Analista", "admin": "Administrador"}
MAX_ENVIO = 100                      # visitas por envio do celular

CICLOS = list(range(1, 25))          # 24 ciclos por ano
ANO_MIN, ANO_MAX = 2000, 2100
MAX_VISITAS = 5000                   # trava de segurança por ciclo e DS
DISTRITOS = ["DS I", "DS II", "DS III", "DS IV", "DS V", "DS VI", "DS VII", "DS VIII"]

OBSERVACOES = ["Completo", "F", "E", "R", "D", "Rec"]
ROTULOS_OBS = {"Completo": "Completo", "F": "F · Fechado", "E": "E · Extraviado", "R": "R · Recusado",
               "D": "D · Desocupado", "Rec": "Rec · Recuperada"}
COM_OVOS = ["Completo", "Rec"]       # só nestas observações há contagem de ovos (e data da contagem)
# Os dados de 2024 e 2025 nunca tiveram a data da contagem; a partir deste ano ela passa a ser obrigatória.
ANO_DATA_CONTAGEM_OBRIGATORIA = 2026
MAX_OVOS = 1_000_000
# DATA_VISITA <= DATA_CONTAGEM: a contagem pode ser no mesmo dia da visita ou depois (nunca antes).
# Esta ordem só é conferida a partir de ANO_DATA_CONTAGEM_OBRIGATORIA; nos anos anteriores nada é conferido.
# Para exigir contagem estritamente depois da visita, mude CONTAGEM_NO_MESMO_DIA para False.
CONTAGEM_NO_MESMO_DIA = True


def ordem_datas_ok(ano, visita, contagem):
    """visita e contagem são 'AAAA-MM-DD'. Antes do ano de início da regra, qualquer ordem é aceita."""
    if ano < ANO_DATA_CONTAGEM_OBRIGATORIA or not visita or not contagem:
        return True
    return contagem >= visita if CONTAGEM_NO_MESMO_DIA else contagem > visita


def mensagem_ordem_datas(visita=None):
    quando = f" ({'/'.join(reversed(visita.split('-')))})" if visita else ""
    return (f"A data da contagem não pode ser anterior à data da visita{quando}." if CONTAGEM_NO_MESMO_DIA
            else f"A data da contagem precisa ser depois da data da visita{quando}.")

# Região do Recife: coordenadas fora desta caixa são recusadas no cadastro.
LAT_MIN, LAT_MAX = -8.25, -7.90
LON_MIN, LON_MAX = -35.05, -34.80

# Id da ovitrampa: 3 letras maiúsculas + 4 dígitos (o espaço entre eles é opcional: "REC 1001" ou "REC1001").
ID_OVITRAMPA = re.compile(r"^[A-Z]{3} ?\d{4}$")


class Conflito(Exception):
    """Os dados já existem ou mudaram: a API responde 409."""


class ErroConfiguracao(Exception):
    """Falta alguma configuração (ex.: DATABASE_URL) ou o banco não está como esperado: a API responde 503."""


class NaoAutenticado(Exception):
    """Falta entrar (ou a matrícula/senha está errada): a API responde 401."""


class SemPermissao(Exception):
    """A pessoa entrou, mas o papel dela não permite isto: a API responde 403."""


class Bloqueado(Exception):
    """Erros de senha demais: a API responde 429."""
