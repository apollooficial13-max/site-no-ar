# Guia visual do sistema Ovitrampas

Tema escuro. Todas as cores ficam em `:root` no começo de `estilo.css`; para mudar o visual, mude lá.

## Cores

| Uso | Variável | Valor |
|---|---|---|
| Fundo da página | `--fundo` | `#0f172a` |
| Cartões e painéis | `--painel` | `#151f36` |
| Campos de digitação | `--campo` | `#0c1424` |
| Campos automáticos | `--automatico` | `#1a2744` |
| Bordas | `--borda` / `--borda-forte` | `#27364f` / `#3b4c69` |
| Texto | `--texto` | `#f1f5f9` |
| Texto secundário | `--suave` | `#94a3b8` |
| Roxo primário (menu ativo, destaque) | `--roxo` | `#7c3aed` (hover `--roxo-esc` `#6d28d9`) |
| Lilás (ícones, links) | `--roxo-claro` | `#a78bfa` |
| Verde-limão (ação principal) | `--lima` | `#bef264` (hover `--lima-esc` `#a3e635`) |

## Botões

| Tipo | Classe | Aparência |
|---|---|---|
| Primário (Salvar, Adicionar, Cadastrar) | (padrão) | fundo `#bef264`, texto `#0f172a`, 700, raio 8px, hover `#a3e635` |
| Secundário (Limpar, Descartar) | `sec` | transparente, borda `#475569`, texto `#cbd5e1`, hover fundo `#1e293b` |
| Destaque (Trocar ciclo) | `roxo` | fundo `#7c3aed`, texto branco, hover `#6d28d9` |
| Editar (tabela) | `editar` | transparente, borda `#7c3aed`, texto `#a78bfa`; hover fundo `#7c3aed` e texto branco |
| Remover (tabela) | `perigo` | transparente, borda `#ef4444`, texto `#fca5a5`; hover fundo `#dc2626` e texto branco |

Todos têm `transition: all .2s ease` e `cursor: pointer`.
**Desvio do prompt:** o hover do Remover usa `#dc2626` (e não `#ef4444`), porque branco sobre `#ef4444` dá 3,8:1 e o mínimo AA é 4,5:1. Com `#dc2626` dá 4,8:1.

## Badges de observação

Classe `badge b-<código>`; as opções do formulário usam as mesmas cores (`label.b-<código>`). Pílula (`9999px`), `4px 12px`, 12px, peso 600, borda 1px na cor do texto a 30%.

| Observação | Classe | Fundo | Texto |
|---|---|---|---|
| Completo | `b-completo` | `#166534` | `#86efac` |
| F · Fechado | `b-f` | `#7f1d1d` | `#fca5a5` |
| E · Extraviado | `b-e` | `#1e3a8a` | `#93c5fd` |
| R · Recusado | `b-r` | `#78350f` | `#fdba74` |
| D · Desocupado | `b-d` | `#374151` | `#d1d5db` |
| Rec · Recuperada | `b-rec` | `#4c1d95` | `#c4b5fd` |

## Ícones (traço, 24×24, `stroke: currentColor`)

Ficam em `ICONES`, em `comum.js`. Uso: `<span data-icone="nome"></span>` (hífen ou sublinhado no nome).

| Onde | Nome | Cor |
|---|---|---|
| Legenda "Identificação" | `tag` | `#a78bfa`, 20px, margem direita 8px |
| Legenda "Localização" | `pin` | idem |
| Legenda "Visita" | `prancheta` | idem |
| Legenda "Ovitrampa" | `alvo` | idem |
| Métricas: ovitrampas, visitas | `ovitrampa`, `calendario` | lima `#bef264`, caixa 48px com brilho |
| Métrica: agentes | `pessoas` | lilás `#a78bfa`, caixa 48px com brilho |
| Aviso de ciclo vazio | `calendario-vazio` | `#94a3b8`, 48px, opacidade .6 |
| Lista de visitas vazia | `lupa` | idem |

## Imagens (pasta `img/`)

| Arquivo | Uso | Origem |
|---|---|---|
| `hero-dashboard.webp` | ilustração do topo da Home (300px, opacidade .9, some abaixo de 768px) | unDraw, fundo branco removido, 640px |
| `logo-pino.webp` | logotipo no menu (44px) | pino 3D enviado por você, reduzido |
| `icone.png` | ícone da aba do navegador | idem, 64px |
| `padrao-formal.svg` | fundo dos dois cartões de ação, `#7c3aed` a 5% | **Hero Patterns — "Formal Invitation"**, Steve Schoger, licença CC BY 4.0 (mantenha o crédito) |

Não usadas: a ilustração isométrica azul (JPG de 4501 px, fundo azul que briga com a paleta) e as duas ilustrações unDraw restantes (casal e laptop). Servem se você quiser outras telas.

## Responsividade e acessibilidade

- Abaixo de 1024px, cartões de ação e métricas empilham em coluna única.
- Abaixo de 768px, a ilustração do topo some; abaixo de 820px, o menu vira barra inferior.
- Toda imagem tem `alt` descritivo; ícones decorativos usam `aria-hidden`; o foco por teclado é um contorno lima de 3px.
- Animações são desligadas para quem pede "reduzir movimento".
- Contraste: `python testes/teste_contraste.py` confere 24 combinações (todas ≥ 4,5:1).

## Telas de acesso e campo
Login, troca de senha, visitas do agente, pendentes e usuários usam os mesmos tokens e componentes (`.cartao-entrada`, `.caixa-usuario`, `.tabela`, `.badge`, `.barra-salvar`, `a.botao`). Contraste conferido por `testes/teste_contraste.py`.
