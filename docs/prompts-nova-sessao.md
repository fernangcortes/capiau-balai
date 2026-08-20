# CapIAu Balai — prompts para a nova sessão

Cole cada prompt em um novo chat (um ajuste por vez, na ordem). Todo prompt termina com
**"Mostre o plano antes de implementar. Me faça perguntas."** — a ideia é acertarmos cada
detalhe antes de mexer no código.

## Contexto para o agente (leia antes de tudo)

- Projeto: `C:\Users\FGC\dev\capiau\balai` (não confundir com o antigo `capiau-balai`)
- Dev: `capiau.bat` (ou `.venv\Scripts\python capiau.py`) → abre em `http://127.0.0.1:8770`
- Exe: `dist\CapIAuBalai\CapIAuBalai.exe` (atalho "CapIAu Balai" no Desktop) — rebuild com `pyinstaller capiau.spec` e depois re-copiar `dados/capiau.db` para `dist\CapIAuBalai\dados\`
- Banco: `dados/capiau.db` · Log: `dados/servidor.log` · Modelos: `dados/modelos` (junção no dist)
- Verificação: `.venv\Scripts\python verificar.py` (comando canônico de regressão — rodar antes de dar um ajuste como concluído)
- Repo: https://github.com/fernangcortes/capiau-balai (público e vazio — commits só com aprovação)
- Regras do dono: **não commitar sem perguntar** · **verificar antes de afirmar** · **mostrar o plano antes de implementar** · armadilhas: PowerShell 5 grava BOM (use `[System.IO.File]::WriteAllText` com `UTF8Encoding($false)`), `$_` some de comandos inline (use `$PSItem` em scripts `.ps1`), `git commit -m` com aspas duplas quebra (use `-F arquivo`)

---

## Prompt 0 — apresentação

Você está no projeto **CapIAu Balai**, um inventário inteligente de aplicativos instalados
(busca semântica, grafo de relações, pacotes exportáveis, sugestões por IA) em
`C:\Users\FGC\dev\capiau\balai`. Leia o README.md e o código em `app/` e `web/static/`.
Vou te passar uma série de ajustes, um por vez. Para cada um: **mostre o plano antes de
implementar** e **me faça perguntas** para acertarmos os detalhes. Não commite nada sem eu pedir.
Comece me resumindo o que entendeu da arquitetura em 5 linhas.

Mostre o plano antes de implementar. Me faça perguntas.

---

## Prompt 1 — melhoria da busca em "Aplicativos"

Na aba Aplicativos, quando busco "editor de video" aparecem programas que obviamente têm a ver
com vídeo **e outros que não sei por que aparecem**. A busca atual combina FTS5 (exata) com
embeddings (semântica), mas os resultados não explicam a si mesmos. Ajuste para:
- cada resultado mostrar **por que apareceu** (ex.: "contém 'video' no nome", "semelhante a:
  edição de vídeo", "tag: edição", "relacionado a: Premiere Pro via relação X");
- resultados de "relevância baixa" virem **recolhidos** num bloco "relacionados (n)", expansível;
- relevância calibrada: termos em nome/tags pesam mais que similaridade vetorial fraca;
- garantir que busca por função ("gravar a tela" → OBS) continue funcionando igual ou melhor.

Veja `app/search.py` (query, fusão RRF, matched_by) e `web/static/app.js` (loadList, rowHtml).
Teste com "editor de video", "gravar a tela", "ia coding", "gestor de arquivos" e mostre o
antes/depois. Mostre o plano antes de implementar. Me faça perguntas.

## Prompt 2 — tooltip de hover configurável

Hoje só sei o que um app faz clicando nele. Quero **hover** (0,5s padrão, ajustável em Ajustes)
mostrando a descrição. O conteúdo do hover deve ser **configurável por nível** em Ajustes:
- nível 1: só nome + descrição (padrão);
- nível 2: + categoria/subcategoria, versão, editor, data de instalação;
- nível 3: tudo que aparece no menu lateral direito (mld), incluindo relações e pacotes.
Seja criativo: que outras informações úteis um hover de app poderia ter (última atualização via
winget/choco? atalhos? winget id copiável? "você usa junto com X")? Proponha um menu de opções
no Ajustes (tempo do hover em ms + campos do tooltip como checkboxes). Mostre o plano antes de
implementar. Me faça perguntas.

## Prompt 3 — categorias e subcategorias editáveis

As categorias atuais são genéricas demais: Double Commander deveria ser "Utilitários →
Gerenciador de arquivos", não "Utilitários" solto. Ajuste:
- taxonomia de 2 níveis: **categoria → subcategoria** (proposta inicial sua, revisada comigo);
- reclassificar os ~89 apps visíveis (o LLM de enriquecimento pode ajudar em lote, via
  `app/ai.py` — atualize o prompt dele com a nova taxonomia);
- **edição manual** na UI: no mld do app, trocar categoria/subcategoria na hora;
- a busca e os filtros devem entender os 2 níveis (ex.: buscar "gestor de arquivos" acha
  Double Commander pela subcategoria).
Mostre a taxonomia proposta completa antes de codar. Mostre o plano antes de implementar.
Me faça perguntas.

## Prompt 4 — mld nunca sobrepõe o conteúdo central

O menu lateral direito (mld, o drawer da ficha do app) hoje é um overlay fixo: ele cobre a lista
central e, ao trocar de aba (menu lateral esquerdo) com o mld aberto, ele fica "na frente".
Comporte-se **como o Hermes**: o mld ocupa espaço próprio, **empurrando/reduzindo** a área
central (sem sobreposição), e a navegação entre abas não quebra nem fecha o mld
(ou fecha de forma deliberada — me pergunte qual comportamento prefere). Verifique
`web/static/style.css` (.drawer) e `web/static/app.js` (openDrawer). Mostre o plano antes de
implementar. Me faça perguntas.

## Prompt 5 — revisão do grafo

O grafo está mal organizado: Antigravity deveria estar no agrupamento de IA coding, Chrome
deveria estar com navegadores, e há vários apps sozinhos ou com conexões ruins. Ajuste:
- **agrupamento visual por categoria** (clusters), com subcategorias se fizer sentido;
- relações IA re-geradas/validadas: reveja `app/ai.py` (generate_relations) para evitar pares
  fracos e gerar rótulos melhores — e me proponha uma verificação (ex.: mínimo de relação por
  app, ou revisão em lote comigo antes de gravar);
- reduzir "ilhas": apps sem nenhuma aresta devem aparecer agrupados por categoria, não soltos.
Há erros de console ao clicar em nós depois de trocar de aba (ver logs abaixo) — corrija junto.
Erros conhecidos:
`app.js:255/265/274 — TypeError: Cannot set properties of null (setting 'innerHTML')` e
`Cannot read properties of null (reading 'classList')` — acontecem quando o clique do vis-network
dispara após re-render (o painel #g-panel não existe mais). Mostre o plano antes de implementar.
Me faça perguntas.

## Prompt 6 — criar pacote falhou

Cliquei em "criar pacote" na aba Pacotes e não funcionou (erros de console na sessão).
Reproduza com o console aberto, identifique a causa (suspeita: o mesmo bug de elemento null do
grafo pode afetar outras seções, ou o fluxo de criação não re-renderiza), corrija e **verifique
se não ficou pacote quebrado/duplicado no banco** (`dados/capiau.db`, tabela packages).
Mostre o plano antes de implementar. Me faça perguntas.

## Prompt 7 — resumo IA dos pacotes com o contexto certo

O resumo IA dos pacotes ficou bom, mas errou o contexto: chamou o Antigravity de "jogo lúdico
sem função prática" — Antigravity é a **IDE de codificação com IA do Google**. E como o repo é
público, os textos gerados devem refletir as intenções do usuário (ecossistema CapIAu, produção
audiovisual, ferramentas de trabalho). Revise `app/ai.py`: o SYS_PERFIL e o prompt de resumo de
pacote devem deixar claro quem é o usuário e o que cada família de apps faz — e pedir ao modelo
que **não invente usos lúdicos/pessoais**. Regere o resumo do pacote existente e me mostre o
antes/depois. Mostre o plano antes de implementar. Me faça perguntas.

## Prompt 8 — botões UniGetUI e winget quebrando

Dois erros ao usar os botões de ação:
1. "UniGetUI" → `O Windows não pode encontrar 'wingetui'` — o fallback em `app/exporters.py`
   chama `wingetui` pelo PATH, que não existe; use o caminho absoluto
   `C:\Program Files\UniGetUI\UniGetUI.exe` (verifique o nome real do exe na máquina) e confirme
   que o CLI `package show --id X --manager winget` funciona (teste de verdade).
2. "winget" → `Argumento fornecido mais vezes do que o permitido: "id"` — a versão do winget
   instalada não aceita múltiplos `--id` num único comando; mude `open_winget_terminal` para
   encadear comandos (um `winget install --id X` por linha no cmd /k, ou valide a sintaxe
   suportada antes).
Teste os dois botões com um app real e me mostre o resultado. Mostre o plano antes de
implementar. Me faça perguntas.

## Prompt 9 — mld para extensões do VS Code

Clicar numa extensão (aba Extensões) hoje não faz nada. Deve abrir o mld descritivo da extensão:
id, nome legível, descrição (busque na galeria do VS Code se possível — API pública
`marketplace.visualstudio.com/_apis/public/gallery/extensionquery`), versão, editor/publisher e
se tem no winget/choco. Reaproveite o mesmo mld dos apps (Prompt 4). Mostre o plano antes de
implementar. Me faça perguntas.

## Prompt 10 — sugestões: manter histórico, nunca repetir, marcação sutil

Na aba Sugestões, ao clicar "pedir sugestões" hoje as novas substituem as antigas. Quero:
- **manter as antigas e adicionar as novas**, nunca sugerindo a mesma coisa duas vezes
  (deduplicar por nome e por winget/choco id);
- **nunca sugerir o que já está instalado** (validar contra o catálogo — cuidado: o Obsidian
  está instalado mas não aparece no catálogo; pensar como detectar apps "fora do radar");
- cada sugestão com **data**;
- marcação sutil de novidade: **canto inferior direito de cada box** com a linha levemente
  colorida — **verde** = nova, **vermelha** = antiga (só esse detalhe de cor);
- clicar na sugestão abre mld descritivo dela.
Mostre o plano antes de implementar. Me faça perguntas.

## Prompt 11 — animações de loading nos line icons

Operações longas (rescanear, enriquecer, reindexar, pedir sugestões, gerar resumo) hoje só têm
texto no rodapé. Quero animação nos **line icons**, sem alterar a forma geral do ícone. Proponha
opções: ex., arco fino girando ao redor do glyph, varredura de opacidade, traço pontilhado
rotativo no lugar do contorno. Aplique no ícone do botão correspondente enquanto o job roda e
some ao terminar (com estado de erro se falhar). Me mostre as opções visuais antes de escolher.
Mostre o plano antes de implementar. Me faça perguntas.

## Prompt 12 — verificação canônica (pytest)

O projeto tem `verificar.py` (verificação ad-hoc com prints e exit code), mas as ferramentas
não o reconhecem como suíte de testes, o que gera atrito a cada alteração. Transforme a
verificação em **pytest de verdade**: crie `tests/test_verificacao.py` reaproveitando as
checagens do `verificar.py` como funções de teste (`def test_...`), mantenha o
`verificar.py` como atalho (ou substitua-o por instruções no README), adicione `pytest` ao
`requirements.txt` (ou um `requirements-dev.txt`) e documente o comando canônico
(`.venv\Scripts\python -m pytest -q`). Avalie incluir as checagens pesadas (busca semântica
com modelo carregado) como testes marcados `@pytest.mark.slow` que rodam só sob demanda.
Sugira também um workflow de CI mínimo (GitHub Actions) pra rodar os testes no push — e me
pergunte se quero o CI já ou depois. Mostre o plano antes de implementar. Me faça perguntas.

---

# Plano de commits atômicos (executar só com aprovação)

Repo: https://github.com/fernangcortes/capiau-balai (público, vazio — importação inicial).
Sequência (cada commit deixa o repo coerente; dependências entram antes de quem as usa):

1. `chore: base do projeto` — README.md, .gitignore, requirements.txt, capiau.spec, capiau.bat, verificar.py
2. `feat: núcleo de dados e configuração` — app/config.py, app/db.py
3. `feat: inventário e classificação` — app/collectors.py, app/classifier.py, assets/scan_registry.ps1
4. `feat: busca híbrida (FTS5 + embeddings)` — app/search.py
5. `feat: enriquecimento e sugestões por IA` — app/ai.py, assets/candidatos.json
6. `feat: exportações e integração UniGetUI/winget` — app/exporters.py
7. `feat: API e entradas do aplicativo` — app/main.py, capiau.py, run.py
8. `feat: interface web` — web/static/ (index.html, style.css, app.js, favicon.svg, vendor/vis-network.min.js)
9. `chore: atalho de desktop` — assets/criar_atalho.ps1

Notas: `git init` local primeiro, revisar `git status` (dados/, dist/, .venv/ já no .gitignore),
nenhum segredo no repo (chave fica no banco, não em arquivo versionado), `git commit -F arquivo`
para mensagens, e push só depois que o Fernando revisar e aprovar.
