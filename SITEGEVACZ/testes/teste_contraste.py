"""Confere o contraste (WCAG AA: 4,5:1 para texto normal) das combinações de cores do tema. Uso: python testes/teste_contraste.py"""
import sys

def lum(h):
    h = h.lstrip("#"); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def razao(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)

FUNDO, PAINEL, CAMPO = "#0f172a", "#151f36", "#0c1424"
PARES = [  # (descrição, texto, fundo)
    ("texto principal no fundo", "#f1f5f9", FUNDO), ("texto principal no cartão", "#f1f5f9", PAINEL),
    ("texto secundário no fundo", "#94a3b8", FUNDO), ("texto secundário no cartão", "#94a3b8", PAINEL), ("texto secundário no campo", "#94a3b8", CAMPO),
    ("lilás (ícones, links) no cartão", "#a78bfa", PAINEL), ("lilás no fundo", "#a78bfa", FUNDO),
    ("menu ativo / botão roxo: branco no roxo", "#ffffff", "#7c3aed"), ("hover do roxo", "#ffffff", "#6d28d9"),
    ("botão primário: escuro no lima", "#0f172a", "#bef264"), ("hover do primário", "#0f172a", "#a3e635"),
    ("botão secundário", "#cbd5e1", PAINEL), ("secundário no hover", "#cbd5e1", "#1e293b"),
    ("Editar (lilás)", "#a78bfa", PAINEL), ("Remover (vermelho claro)", "#fca5a5", PAINEL), ("Remover no hover", "#ffffff", "#dc2626"),
    ("badge Completo", "#86efac", "#166534"), ("badge F", "#fca5a5", "#7f1d1d"), ("badge E", "#93c5fd", "#1e3a8a"),
    ("badge R", "#fdba74", "#78350f"), ("badge D", "#d1d5db", "#374151"), ("badge Rec", "#c4b5fd", "#4c1d95"),
    ("ícone lima no cartão", "#bef264", PAINEL), ("aviso de erro", "#ff8f8f", PAINEL),
]
falhas = 0
for nome, t, f in PARES:
    r = razao(t, f); bom = r >= 4.5
    falhas += not bom
    print(f"{'OK   ' if bom else 'FALHA'} {r:5.2f}:1  {nome}  ({t} em {f})")
print("\nTUDO CERTO (WCAG AA)" if not falhas else f"\n{falhas} combinação(ões) abaixo de 4,5:1")
sys.exit(1 if falhas else 0)
