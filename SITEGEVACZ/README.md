# Site de Ovitrampas

Aplicação web (Flask + HTML/JavaScript) para **registrar as visitas às ovitrampas** e **completar a contagem de ovos**, gravando direto no **Neon (PostgreSQL)**. Funciona como aplicativo no celular (PWA) e, para o agente, **sem rede**.

> **Leia antes de rodar:** este site **não funciona sozinho**. Ele depende dos dados que a **pipeline** já deixou no Neon, no formato padronizado. Veja a seção [1. A pipeline vem primeiro](#1-a-pipeline-vem-primeiro).

## Sumário
1. [A pipeline vem primeiro](#1-a-pipeline-vem-primeiro)
2. [O que o site espera encontrar no Neon (contrato de dados)](#2-o-que-o-site-espera-encontrar-no-neon-contrato-de-dados)
3. [Como o site funciona](#3-como-o-site-funciona)
4. [Como rodar no seu computador](#4-como-rodar-no-seu-computador)
5. [Publicar na internet e usar no celular](#5-publicar-na-internet-e-usar-no-celular)
6. [Testes](#6-testes) · [7. Limites e avisos](#7-limites-e-avisos) · [8. Arquivos](#8-arquivos)

---

## 1. A pipeline vem primeiro

O projeto tem **duas camadas**, cada uma com um papel:

```
 dados brutos           PIPELINE (Extract > Transform > Load)            SITE
 (CSVs/planilhas  --->  limpa, formata e PADRONIZA os dados   --->   registra as novas visitas
  das coletas)          e grava nas tabelas do Neon                  JÁ NO MESMO PADRÃO
                                      |                                      |
                                      +---------------- Neon ----------------+
```

- **A pipeline** é quem faz a **formatação e a padronização** dos dados que ficam nas tabelas do Neon (Id das ovitrampas, agentes, locais, observações, datas, ciclos de cada ano).
- **O site obedece a esse padrão.** Tudo o que ele grava já nasce no formato das tabelas. Por isso **os dados coletados pelo site não precisam passar pela pipeline de novo** a cada coleta: a pipeline roda para montar a base, o site continua a partir dela.
- **Sem a pipeline rodada, o site não tem o que mostrar:** não haveria lista de ovitrampas, agentes nem locais, e os ciclos antigos não existiriam.

### O que fazer antes de subir o site
1. **Peça acesso aos dados usados pela pipeline** à equipe responsável (projeto GP-5 / `codigo_gevaz`). Peça, formalmente:
   - o **código da pipeline** (repositório com `Extract.py`, `Transform.py`, `Load.py` e `Main.py`);
   - os **dados de entrada** que ela lê (as fontes brutas das coletas, dos agentes, das ovitrampas e dos locais);
   - a **connection string do Neon** com permissão para o que você vai fazer (a pipeline grava; o site lê e grava visitas).
   Esses dados têm **nomes e matrículas de agentes**: trate como dados pessoais, **não os envie ao GitHub** e guarde o `.env` fora do repositório.
2. **Rode a pipeline** e confirme que as tabelas do Neon ficaram completas (seção 2).
3. **Confira a estrutura** com `python testar_conexao.py` (só lê; não altera nada). Só siga para o site quando ele disser que as tabelas e colunas estão certas.
4. **Depois** crie o administrador e suba o site (seções 4 e 5).

### Regras para a pipeline e o site conviverem
- **A pipeline não deve apagar nem recriar** as tabelas `ciclos_AAAA` nem a tabela `usuario` depois que o site entrou em uso. Recriar `ciclos_AAAA` **apaga as visitas coletadas pelo site e as pendentes de contagem**. Para recargas, prefira acrescentar/atualizar por `(id_ovitrampa, ciclo)`.
- **Visita pendente não é erro:** linha com `data_visita` preenchida e `contagem`/`data_contagem` vazias é uma visita que espera o analista. A pipeline não deve descartá-la nem preencher a contagem por conta própria.
- Se o padrão da pipeline mudar (novos códigos de observação, outro formato de Id), **ajuste `regras.py`** para o site continuar obedecendo, e rode `python testar_conexao.py`.
- O site **nunca altera linhas já existentes** fora do que o usuário edita num ciclo.

---

## 2. O que o site espera encontrar no Neon (contrato de dados)

Estas são as tabelas e colunas que `testar_conexao.py` confere. **Confirme com a equipe da pipeline** se o padrão final é este: a lista abaixo foi montada a partir da estrutura e dos dados que já existem, não do código da pipeline.

| Tabela | Colunas que o site usa | Observações |
|---|---|---|
| `local` | `id_local`, `distrito`, `bairro`, `bairro_area` | `distrito` no formato `DS I` ... `DS VIII` |
| `ovitrampas` | `id_ovitrampa`, `id_local`, `nome`, `endereco`, `latitude`, `longitude` | `id_ovitrampa` é um número; `nome` é o Id que a pessoa vê (3 letras + 4 dígitos, ex.: `REC 1001`) |
| `agente` | `id_agente`, `nome`, `matricula` | `matricula` única; agentes sem matrícula não ganham usuário no site |
| `ciclos_AAAA` (uma por ano) | `id_ciclo`, `id_ovitrampa`, `id_agente`, `ciclo`, `contagem`, `obs`, `data_visita`, `data_contagem` | `ciclo` de 1 a 24; **uma visita por ovitrampa por ciclo** (`UNIQUE (id_ovitrampa, ciclo)`) |
| `usuario` | criada **pelo site** na primeira execução | login, perfil e senha (só hash); o usuário do banco precisa poder criar tabelas |

**Formato dos valores que o site respeita (e grava):**

| Campo | Padrão |
|---|---|
| Id da ovitrampa | 3 letras maiúsculas + 4 dígitos; o espaço é opcional ao digitar (`REC 1001` = `REC1001`) |
| `obs` | vazio = visita **Completa** (com ovos); `F` fechado, `E` extraviado, `R` recusado, `D` desocupado; `REC-AAAA` = ovitrampa **recuperada** no ano AAAA |
| F, E, R, D | sem `data_visita`, sem `data_contagem` e sem `contagem` |
| Completo / Rec | com `data_visita`; `contagem` e `data_contagem` são preenchidas depois pelo analista |
| Datas | `data_contagem` igual ou posterior a `data_visita` (conferido só de 2026 em diante; 2024 e 2025 não são conferidos) |
| `contagem` | inteiro de 0 em diante |
| Coordenadas | só do Recife (negativas; o site aceita ponto ou vírgula) |

Se a pipeline mudar algum desses padrões, o ponto único de ajuste no site é o `regras.py`.

---

## 3. Como o site funciona

### Quem faz o quê
| Perfil | O que faz |
|---|---|
| **Agente** | Registra as visitas às ovitrampas no celular (`/visitas`), **com ou sem rede**. Não informa ovos. |
| **Analista** | Aba **Pendentes** (`/pendentes`): informa a data e a quantidade de ovos das visitas que os agentes já registraram. Também usa **Ciclos** (edição completa) e **Ovitrampas** (cadastro). |
| **Administrador** | Tudo do analista + **Usuários** (`/usuarios`): cadastra analistas e administradores, cria os usuários dos agentes, redefine senha, ativa/desativa. |

**Senha:** no primeiro acesso a senha é a própria matrícula; o sistema **obriga trocar** antes de qualquer coisa (mínimo 6 caracteres, diferente da matrícula). 5 erros seguidos bloqueiam a matrícula por 10 minutos. O administrador pode redefinir a senha de volta para a matrícula. O servidor confere o perfil em **toda** chamada; esconder um botão na tela é só conveniência.

### Caminho de uma visita
1. O **agente** escolhe ano, ciclo e DS, digita o Id da ovitrampa (bairro, endereço e coordenadas vêm da lista) e a observação. A visita fica numa **fila no celular**.
2. Com rede, a fila **sobe sozinha** para o Neon e entra em `ciclos_AAAA` **já no padrão da seção 2**, com `contagem` e `data_contagem` vazias: é uma visita **pendente**.
3. O **analista** abre **Pendentes**, preenche a data da contagem e os ovos e salva. A visita fica **completa**. Nada disso passa pela pipeline.
4. Quem precisa corrigir um ciclo inteiro usa **Ciclos**; o editor **não mostra nem apaga** visitas pendentes (elas são tratadas em Pendentes).

"Pendente" = linha com data da visita, `contagem` e `data_contagem` vazias e observação Completo (vazia) ou `REC-AAAA`. Não existe coluna de status.

### Sem rede
1. **Com rede, uma vez:** o agente entra e troca a senha. O celular guarda a **lista das ovitrampas**, as páginas do app e um **resumo (PBKDF2) da senha**, nunca a senha.
2. **Sem rede:** abre o app, **entra com matrícula e senha** (conferidas com o resumo guardado) e registra visitas na fila do aparelho (IndexedDB).
3. **Quando a rede volta** (ao abrir, ao voltar para o app, ao ficar online e a cada 45 s com fila), a fila sobe. Cada visita volta com um resultado:
   - `ok` / `ja_enviado` → sai da fila (reenviar a mesma visita **nunca duplica**);
   - `conflito` (já existe outra visita dessa ovitrampa no ciclo) ou `erro` → **fica na fila, marcada, com o motivo**; o agente pode **Descartar** ou **Tentar de novo**;
   - sessão vencida → a fila espera e aparece "Entrar para enviar".

Precisa de rede: primeiro acesso, troca de senha, criar usuários, **Pendentes**, **Ciclos** e **Ovitrampas**.

---

## 4. Como rodar no seu computador

**Pré-requisito:** a pipeline já rodou e o Neon tem as tabelas da seção 2.

1. Python 3.10+. Na pasta do site: `pip install -r requirements.txt`
2. Copie `.env.example` para `.env` e preencha `DATABASE_URL` (Neon, com `?sslmode=require`), `SECRET_KEY` (frase longa e **sempre a mesma**) e `ADMIN_INICIAL=SUAMATRICULA:Seu Nome`.
3. `python testar_conexao.py` — só lê; confere a estrutura da seção 2 e se já há administrador.
4. `python app.py` → http://localhost:5000 (no Windows, renomeie `Iniciar_Site.txt` para `Iniciar_Site.bat` e dê duplo clique).
5. Entre com a matrícula do administrador (a senha inicial é a própria matrícula), troque a senha e vá em **Usuários → Criar usuários dos agentes**.

### Primeiro acesso: criar o administrador
O site começa **sem nenhum usuário**. Enquanto não existir um administrador, **toda** matrícula responde "Matrícula ou senha incorretos" (a tela de login avisa). Crie o primeiro de **uma** destas formas:
- variável `ADMIN_INICIAL=SUAMATRICULA:Seu Nome` (no `.env` ou no painel da hospedagem) e reinicie; ou
- `python criar_admin.py SUAMATRICULA "Seu Nome"` num computador com o `.env` do Neon.

**Se uma matrícula não entra:** `python diagnostico_login.py MATRICULA` mostra, sem alterar nada, se o banco responde, se há administrador, se a matrícula tem usuário, se está desativada ou bloqueada, se a senha já foi trocada e matrículas parecidas (zeros à esquerda, pontos). Depois da troca, a matrícula **deixa de valer** como senha; o administrador pode redefinir.

Agentes sem matrícula em `agente` **não** ganham usuário: a matrícula precisa estar na base (vinda da pipeline) e a importação repetida.

---

## 5. Publicar na internet e usar no celular

O login e a fila no celular exigem **HTTPS** (o navegador só libera service worker e criptografia em site seguro). Em `http://` comum o site abre, mas **não instala nem funciona sem rede**.

**Para testar:** um túnel HTTPS temporário, por exemplo `cloudflared tunnel --url http://localhost:5000` (com o site rodando; só para teste, o endereço muda a cada vez; use um banco **de teste**).

**Para valer (recomendado: Render + Neon):**
1. Envie esta pasta para um repositório **privado** no GitHub (o `.env` e o `gevacz.db` ficam fora pelo `.gitignore`).
2. No Render: **New → Blueprint** (usa o `render.yaml`) ou **New → Web Service** com `pip install -r requirements.txt` e `gunicorn app:app --workers 2 --threads 4 --timeout 60`. Escolha a **mesma região** do Neon.
3. Variáveis: `DATABASE_URL` (a do Neon, com `-pooler` e `?sslmode=require`), `SECRET_KEY` (o Render gera; **não troque depois**, senão todos são desconectados), `COOKIE_SEGURO=1`, `ADMIN_INICIAL=matrícula:Nome` (apague depois do 1º acesso).
4. Plano **Starter (~US$ 7/mês, sempre ligado)** para 800 usuários. O gratuito "dorme" após 15 min e a primeira visita espera cerca de 1 minuto.

**No celular de cada agente (uma vez, com internet):** abra o endereço, entre (troque a senha), abra **Visitas** até aparecer "2.871 ovitrampas neste aparelho" (o número depende do que a pipeline carregou) e instale: Android (Chrome) menu ⋮ → **Instalar app**; iPhone (Safari) Compartilhar → **Adicionar à Tela de Início**.

### Teste de aceite (15 minutos)
1. Com internet, entre como agente de teste e troque a senha; abra **Visitas** até a lista baixar.
2. Ligue o **modo avião**, feche e abra o app, **saia e entre de novo**, registre 3 visitas (Completo, F, Rec).
3. Desligue o modo avião, abra o app: a fila deve esvaziar sozinha. Confira no Neon: `SELECT * FROM ciclos_2026 WHERE ciclo = N ORDER BY id_ciclo DESC LIMIT 5`.
4. Como analista, abra **Pendentes**, preencha data (igual ou depois da visita) e ovos e salve.
5. Apague as visitas de teste do Neon.

---

## 6. Testes

Rodam numa **cópia SQLite** (nunca no Neon), exceto o de PostgreSQL. `gevacz.db` é uma cópia local de teste e **não vai para o GitHub**.
```
python testes/teste_api.py     gevacz.db   # regras de dados
python testes/teste_acesso.py  gevacz.db   # login, papéis, bloqueio, envio do celular, pendentes, idempotência
python testes/teste_offline.py gevacz.db   # navegador real SEM REDE: login offline, fila, subida automática
python testes/teste_telas.py   gevacz.db   # telas, visual, nenhum pedido à internet
python testes/teste_contraste.py           # contraste WCAG AA
OVT_BANCO_DESCARTAVEL=1 DATABASE_URL=postgresql://...teste... python testes/teste_postgres.py   # GRAVA no banco: só banco de teste!
```
(`pip install playwright && playwright install chromium` para os testes de tela.)

## 7. Limites e avisos
- **Neon real e celular real não foram testados** pelos testes automáticos (usaram Chromium emulando celular e PostgreSQL 16 local). Faça o teste de aceite antes de liberar para todos.
- **O padrão da seção 2 precisa ser confirmado com a pipeline.** Se ela usar outro formato, ajuste `regras.py`.
- **Dados só no aparelho:** a fila fica no navegador, sem criptografia. Se o usuário limpar os dados do navegador ou desinstalar o app antes de enviar, **as visitas não enviadas somem**. Há **"Salvar cópia em arquivo"**. No iPhone o envio só acontece com o app aberto.
- **Login offline** vale só para quem já entrou naquele aparelho com rede, com a senha da última entrada.
- **Senha inicial = matrícula** é fraca: quem souber a matrícula de um colega que ainda não entrou pode entrar antes dele. Peça a todos para fazer o primeiro acesso logo.
- O Neon "dorme": a primeira chamada depois de um tempo pode levar alguns segundos (a fila tolera).
- Visitas antigas com data e sem contagem (há poucas em 2024/2025) aparecem na aba Pendentes.

## 8. Arquivos
`app.py` (rotas, login, papéis) · `usuarios.py` · `campo.py` (campo e pendentes) · `dados.py` · `bd.py` · `regras.py` (**regras e padrões de formato**) · `criar_admin.py` · `diagnostico_login.py` · `testar_conexao.py`
Telas: `login`, `senha`, `index`, `visitas`, `pendentes`, `usuarios`, `cadastro`, `coleta` (`.html`) · `comum.js` · `offline.js` (fila, login offline, sincronização) · `sw.js` + `manifest.webmanifest` (app instalável) · `estilo.css` · `img/` (cores, ícones e créditos em `DESIGN.md`) · `render.yaml`, `Procfile`, `.env.example`, `requirements.txt`
