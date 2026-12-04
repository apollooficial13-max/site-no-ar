"""Confere a conexão com o Neon e se a estrutura é a que o site espera. Só LÊ; não altera nada.
Uso:  python testar_conexao.py"""
import re
import sys

import bd
import regras

ESPERADO = {
    "local": ["id_local", "distrito", "bairro", "bairro_area"],
    "ovitrampas": ["id_ovitrampa", "id_local", "nome", "endereco", "latitude", "longitude"],
    "agente": ["id_agente", "nome", "matricula"],
}
COLUNAS_CICLO = ["id_ciclo", "id_ovitrampa", "id_agente", "ciclo", "contagem", "obs", "data_visita", "data_contagem"]


def main():
    if not bd.EH_POSTGRES:
        sys.exit("DATABASE_URL não está definida. Crie o arquivo .env (copie o .env.example) e cole a connection string do Neon.")
    problemas = []
    try:
        with bd.transacao() as t:
            info = t.sql("SELECT current_database() AS banco, current_user AS usuario, version() AS versao")[0]
            print(f"Conectado: banco {info['banco']}, usuário {info['usuario']}")
            print(f"           {info['versao'][:60]}")
            colunas = {}
            for l in t.sql("SELECT table_name, column_name, is_identity, column_default FROM information_schema.columns "
                           "WHERE table_schema = current_schema()"):
                colunas.setdefault(l["table_name"], {})[l["column_name"]] = l
            anos = sorted(int(m.group(1)) for n in colunas if (m := re.fullmatch(r"ciclos_(\d{4})", n)))
            alvo = dict(ESPERADO, **{f"ciclos_{a}": COLUNAS_CICLO for a in anos})
            print("\nTabelas:")
            for tabela, cols in alvo.items():
                if tabela not in colunas:
                    problemas.append(f"falta a tabela {tabela}")
                    print(f"  FALTA  {tabela}")
                    continue
                faltam = [c for c in cols if c not in colunas[tabela]]
                if faltam:
                    problemas.append(f"{tabela}: faltam as colunas {', '.join(faltam)}")
                n = t.sql(f'SELECT COUNT(*) AS n FROM "{tabela}"')[0]["n"]
                pk = cols[0]
                auto = pk in colunas[tabela] and (colunas[tabela][pk]["is_identity"] == "YES" or colunas[tabela][pk]["column_default"])
                nota = f"   (faltam: {', '.join(faltam)})" if faltam else ("" if auto else f"   ({pk} sem geração automática: o site calcula o próximo número)")
                print(f"  {'OK    ' if not faltam else 'COLUNAS'}  {tabela:<14} {n:>8} linhas{nota}")
            if not anos:
                print("  (nenhuma tabela ciclos_AAAA ainda: a do ano será criada na primeira gravação)")
            if "usuario" in colunas:
                n = t.sql("SELECT COUNT(*) AS n FROM usuario")[0]["n"]
                adm = t.sql("SELECT COUNT(*) AS n FROM usuario WHERE papel = 'admin'")[0]["n"]
                print(f"  OK      usuario        {n:>8} linhas   ({adm} administrador(es))")
                if not adm:
                    print("          Ainda não há administrador: defina ADMIN_INICIAL=MATRICULA:Nome ou rode  python criar_admin.py MATRICULA \"Nome\"")
            else:
                pode = t.sql("SELECT has_schema_privilege(current_schema(), 'CREATE') AS ok")[0]["ok"]
                print("  (tabela usuario ainda não existe: o site a cria sozinho na primeira entrada)")
                if not pode:
                    problemas.append("o usuário do banco não tem permissão de criar tabelas: crie a tabela usuario manualmente (veja o README) ou use o usuário dono do banco")
            r = t.sql("SELECT distrito, COUNT(*) AS n FROM local GROUP BY distrito ORDER BY distrito") if "local" in colunas else []
            fora = [x["distrito"] for x in r if x["distrito"] not in regras.DISTRITOS]
            if fora:
                problemas.append(f"local.distrito com valores fora de {regras.DISTRITOS}: {fora}")
    except Exception as e:
        sys.exit(f"\nNão foi possível conectar ou ler o banco:\n  {e}\n\nConfira a DATABASE_URL no .env (precisa terminar com ?sslmode=require) e a internet.")
    print()
    if problemas:
        print("Problemas encontrados:")
        for p in problemas:
            print("  -", p)
        sys.exit(1)
    print("Tudo certo: o site pode usar este banco.")


if __name__ == "__main__":
    main()
