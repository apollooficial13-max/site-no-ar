"""Conexão com o banco: PostgreSQL (Neon) definido por DATABASE_URL; SQLite só se SQLITE_PATH for definido (testes).

O SQL do projeto usa '?' como marcador e funciona nos dois. Cada operação roda numa transação:
    with transacao() as t:
        t.sql("SELECT ...", [valores])      # devolve uma lista de dicionários
"""
import sqlite3
import zlib
from contextlib import contextmanager
from decimal import Decimal

from regras import ARQUIVO_SQLITE, DATABASE_URL, ErroConfiguracao

EH_POSTGRES = bool(DATABASE_URL)


def _num(valor):
    """Colunas numeric do PostgreSQL chegam como Decimal, que o JSON da API trataria como texto: vira int ou float."""
    if isinstance(valor, Decimal):
        return int(valor) if valor.as_tuple().exponent >= 0 else float(valor)
    return valor


def _linhas(cur):
    if not cur.description:
        return []
    return [{k: _num(v) for k, v in dict(l).items()} for l in cur.fetchall()]


class _Transacao:
    def __init__(self, conn):
        self.conn = conn

    def sql(self, consulta, valores=()):
        if EH_POSTGRES:
            return _linhas(self.conn.execute(consulta.replace("?", "%s"), list(valores)))
        return _linhas(self.conn.execute(consulta, list(valores)))

    def varios(self, consulta, lista_de_valores):
        if not lista_de_valores:
            return
        if EH_POSTGRES:
            self.conn.cursor().executemany(consulta.replace("?", "%s"), [list(v) for v in lista_de_valores])
        else:
            self.conn.executemany(consulta, [list(v) for v in lista_de_valores])

    def _proximo_id(self, tabela, pk):
        """PostgreSQL: o próximo número livre da coluna id (maior + 1), calculado sob trava.
        Não depende da sequência do banco, que fica atrasada quando a pipeline carrega linhas com id explícito
        (aí o INSERT normal bate em 'duplicate key') e que algumas tabelas nem têm. SQLite: None (autoincremento)."""
        if not EH_POSTGRES:
            return None
        self.travar(727, zlib.crc32(tabela.encode()) & 0x7FFFFFFF)
        return self.sql(f"SELECT COALESCE(MAX({pk}), 0) + 1 AS n FROM {tabela}")[0]["n"]

    def _acertar_sequencia(self, tabela, pk):
        """Deixa a sequência (se houver) no maior id, para a pipeline continuar numerando sem repetir."""
        self.sql(f"SELECT setval(pg_get_serial_sequence('{tabela}', '{pk}'), (SELECT MAX({pk}) FROM {tabela})) AS s")

    def inserir(self, tabela, pk, colunas, valores):
        """Insere uma linha e devolve o número novo (pk)."""
        base = self._proximo_id(tabela, pk)
        marcas = ", ".join("?" * len(colunas))
        if base is None:
            return self.sql(f"INSERT INTO {tabela} ({', '.join(colunas)}) VALUES ({marcas}) RETURNING {pk}", valores)[0][pk]
        self.sql(f"INSERT INTO {tabela} ({pk}, {', '.join(colunas)}) OVERRIDING SYSTEM VALUE VALUES (?, {marcas})",
                 [base] + list(valores))
        self._acertar_sequencia(tabela, pk)
        return base

    def inserir_varias(self, tabela, pk, colunas, linhas):
        if not linhas:
            return
        base = self._proximo_id(tabela, pk)
        marcas = ", ".join("?" * len(colunas))
        if base is None:
            self.varios(f"INSERT INTO {tabela} ({', '.join(colunas)}) VALUES ({marcas})", linhas)
            return
        self.varios(f"INSERT INTO {tabela} ({pk}, {', '.join(colunas)}) OVERRIDING SYSTEM VALUE VALUES (?, {marcas})",
                    [[base + i] + list(l) for i, l in enumerate(linhas)])
        self._acertar_sequencia(tabela, pk)

    def travar(self, chave_a, chave_b):
        """Fila para quem grava a mesma coisa ao mesmo tempo. No SQLite a gravação já é uma de cada vez."""
        if EH_POSTGRES:
            self.conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", [int(chave_a), int(chave_b)])


@contextmanager
def transacao(escrita=False):
    """Confirma no fim; desfaz tudo se acontecer algum erro."""
    if EH_POSTGRES:
        import psycopg
        from psycopg.rows import dict_row
        # prepare_threshold=None: o endereço "-pooler" do Neon (PgBouncer) não aceita comandos preparados.
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row, prepare_threshold=None, connect_timeout=15)
        try:
            with conn:
                yield _Transacao(conn)
        finally:
            conn.close()
        return
    if ARQUIVO_SQLITE is None:
        raise ErroConfiguracao("O banco não está configurado. Crie o arquivo .env (copie o .env.example) e preencha "
                               "DATABASE_URL com a connection string do Neon.")
    if not ARQUIVO_SQLITE.exists():
        raise ErroConfiguracao(f"O arquivo SQLite de teste não foi encontrado: {ARQUIVO_SQLITE}.")
    conn = sqlite3.connect(str(ARQUIVO_SQLITE), timeout=20, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("BEGIN IMMEDIATE" if escrita else "BEGIN")
        try:
            yield _Transacao(conn)
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")
    finally:
        conn.close()


def erros_do_banco():
    """As exceções que significam 'o banco recusou ou não respondeu' (para a API responder 400/503)."""
    if EH_POSTGRES:
        import psycopg
        return psycopg.errors.IntegrityError, psycopg.errors.DataError, psycopg.Error
    return sqlite3.IntegrityError, sqlite3.DataError, sqlite3.Error
