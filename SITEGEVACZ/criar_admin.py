"""Cria o primeiro administrador (ou mais um). Uso:  python criar_admin.py MATRICULA "Nome completo"
A senha inicial é a própria matrícula; o sistema pede para trocar no primeiro acesso.
Na hospedagem sem terminal, use a variável ADMIN_INICIAL="MATRICULA:Nome" (cria só se ainda não houver administrador)."""
import sys

import usuarios

if len(sys.argv) < 3:
    sys.exit('Uso:  python criar_admin.py MATRICULA "Nome completo"')
try:
    u = usuarios.criar(sys.argv[1], sys.argv[2], "admin")
except Exception as e:                      # noqa: BLE001 - mensagem simples para quem está no terminal
    sys.exit(f"Não foi possível criar: {e}")
print(f"Administrador criado: {u['nome']} (matrícula {u['matricula']}). Senha inicial = a matrícula; troque no primeiro acesso.")
