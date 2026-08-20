# CapIAu Balai 🧺

Inventário inteligente dos aplicativos instalados na máquina, com **busca semântica**, **grafo de relações** e **pacotes exportáveis** (UniGetUI/winget + choco).

Parte do ecossistema **CapIAu** (Fernando Gomes Côrtes · CriaLab/UEG · Vozes do Asfalto).

## O que faz

- **Inventaria** os apps instalados (winget + choco + registro do Windows + extensões do VS Code), escondendo automaticamente componentes de sistema e dependências (SDKs, runtimes, drivers, redistribuíveis…)
- **Busca híbrida**: exata (nome/tags, FTS5) + semântica (embeddings locais via fastembed + sqlite-vec) — "gravar a tela" acha OBS
- **Enriquece com IA** (OpenRouter, modelos grátis): descrição em PT-BR, categoria, tags e relações entre apps
- **Grafo** estilo Obsidian (vis-network): nós = apps/pacotes, arestas = relações de integração/workflow; extensões aparecem contidas no VS Code
- **Pacotes**: grupos nomeados de apps que exportam `winget.json` (import direto no UniGetUI), linha `choco install` e markdown — com botões "abrir no winget" e "abrir no UniGetUI"
- **Sugestões IA**: candidatos consolidados + novidades, ranqueados contra o que você já tem, com explicação "por que combina" — aviso discreto (bolinha laranja no ícone, configurável)

## Usar

**Executável** (recomendado): rodar `dist/CapIAuBalai/CapIAuBalai.exe` — abre o navegador em `http://127.0.0.1:8770`. Portátil: a pasta `dados/` fica ao lado do exe (o catálogo inteiro vai junto ao copiar a pasta).

**Modo dev**:
```bash
.venv/Scripts/pip install -r requirements.txt
python capiau.py        # ou: python run.py
```

## Build do exe

```bash
.venv/Scripts/pip install pyinstaller
.venv/Scripts/pyinstaller --noconfirm capiau.spec
# depois do build: copiar dados/capiau.db* para dist/CapIAuBalai/dados/ e recriar a junção dos modelos
```

## Verificação

Comando canônico de verificação ad-hoc (regressões conhecidas; não substitui pytest):

```bash
.venv/Scripts/python verificar.py
```

Cobre: sintaxe de `app/`, derivação de nomes winget, limpeza de nomes de registro,
classificação sistema/dependência, shapes do fastembed, fallback de embeddings,
artefatos de distribuição (exe, banco, atalho) e integridade dos docs.

## Estrutura

```
app/          backend (FastAPI + SQLite)
  config.py     caminhos portáteis + padrões
  db.py         schema, FTS5, vetores (sqlite-vec, fallback numpy)
  collectors.py winget/choco/registro/extensões + mesclagem por identidade
  classifier.py heurística sistema/dependência/ferramenta
  ai.py         OpenRouter: enriquecimento, relações, resumos, sugestões
  search.py     busca híbrida + fastembed
  exporters.py  winget.json / choco / markdown / UniGetUI CLI
  main.py       rotas da API
web/static/   interface (HTML/CSS/JS, sem build)
assets/       scan_registry.ps1 + candidatos.json (pool de sugestões)
dados/        capiau.db + cache de modelos (gerado em runtime)
```

## Notas

- O exe é `--noconsole` (duplo clique): o log do uvicorn vai para `dados/servidor.log` — o `dictConfig` padrão quebra com `stderr=None`, por isso `log_config=None` em `app/main.py` (não reverter!)
- Primeiro uso baixa o modelo de embeddings (~110MB-1,2GB, cacheado em `dados/modelos`)
- Chave OpenRouter: configurada em Ajustes (ou lida automaticamente do `.env` do Hermes)
- UniGetUI é aberto via CLI oficial (`UniGetUI.exe package show --id X --manager winget`)
