// CapIAu Balai — UI
'use strict';

const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const api = {
  get: async p => (await fetch(p)).json(),
  post: async (p, body) => {
    const r = await fetch(p, {method:'POST', headers:{'Content-Type':'application/json'}, body: body===undefined? null : JSON.stringify(body)});
    return r.json();
  },
  del: async p => (await fetch(p, {method:'DELETE'})).json(),
};

const state = {
  sec: 'apps', q: '', showHidden: false, withExt: false, withPkg: true,
  appSel: null, pkgSel: null, cfg: {}, net: null,
};

let toastTimer = null;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add('hidden'), 2600);
}

async function copyText(txt) {
  try { await navigator.clipboard.writeText(txt); toast('copiado'); }
  catch { toast('copiar manualmente'); }
}

function icon(id) { return `<svg class="ic"><use href="#i-${id}"/></svg>`; }

function actBtn(id, title, fn, off=false) {
  return `<button class="btn ghost" title="${esc(title)}" data-act="${id}" ${off?'disabled':''}>${icon(id)}</button>`;
}

// ------------------------------------------------------------------ navegação
function route() {
  const h = location.hash || '#/apps';
  state.sec = h.replace('#/', '') || 'apps';
  $$('#nav a').forEach(a => a.classList.toggle('on', a.dataset.sec === state.sec));
  render();
}

// ------------------------------------------------------------------ render principal
async function render() {
  const m = $('#main');
  const S = state.sec;
  m.innerHTML = '<div class="wrap">…</div>';
  if (S === 'apps') await renderApps();
  else if (S === 'graph') renderGraph();
  else if (S === 'packages') await renderPackages();
  else if (S === 'exts') await renderExts();
  else if (S === 'suggest') await renderSuggest();
  else if (S === 'settings') await renderSettings();
  refreshDot();
}

// ------------------------------------------------------------------ apps
async function renderApps() {
  const m = $('#main .wrap');
  m.innerHTML = `
    <div class="sec-head">
      <div>
        <h1>aplicativos <span class="cnt" id="h-count"></span></h1>
        <div class="sub">busca exata + semântica — descreva a função ("gravar tela") ou o nome ("obs")</div>
      </div>
      <div style="display:flex;gap:8px;align-items:center">
        <label style="display:flex;gap:6px;align-items:center;color:var(--dim);font-size:11px">
          <input type="checkbox" id="chk-hidden"> ocultos
        </label>
        <button class="btn" id="btn-novos">novos</button>
      </div>
    </div>
    <div class="searchbox">${icon('search')}<input type="search" id="q" placeholder="buscar aplicativo…" value="${esc(state.q)}"></div>
    <div id="list" style="margin-top:14px"></div>`;

  $('#chk-hidden').checked = state.showHidden;
  $('#chk-hidden').onchange = e => { state.showHidden = e.target.checked; loadList(); };
  $('#btn-novos').onclick = () => { state.q = ''; $('#q').value=''; loadList(true); };
  const q = $('#q');
  let t = null;
  q.oninput = () => { clearTimeout(t); t = setTimeout(() => { state.q = q.value; loadList(); }, 280); };
  await loadList();
}

async function loadList(onlyNew = false) {
  const list = $('#list');
  const res = onlyNew
    ? await api.get('/api/apps?show_hidden=1&only_new=1')
    : (state.q
        ? await api.get(`/api/search?q=${encodeURIComponent(state.q)}&show_hidden=${state.showHidden?1:0}`)
        : await api.get(`/api/apps?show_hidden=${state.showHidden?1:0}`));
  const items = res.items || [];
  $('#h-count').textContent = `· ${items.length}`;
  if (!items.length) { list.innerHTML = `<div class="sub" style="margin-top:18px">nada encontrado${state.q ? ' para "' + esc(state.q) + '"' : ''}.</div>`; return; }
  list.innerHTML = items.map(r => rowHtml(r)).join('');
  $$('#list [data-id]').forEach(el => {
    el.onclick = e => {
      if (e.target.closest('[data-act]')) return;
      openDrawer(+el.dataset.id);
    };
  });
  $$('#list [data-act]').forEach(b => b.onclick = async e => {
    e.stopPropagation();
    const act = b.dataset.act, id = +b.closest('[data-id]').dataset.id;
    await appAction(act, id);
  });
}

function rowHtml(r) {
  const matched = r.matched_by ? ` <span class="badge sem" title="como achou">${r.matched_by==='semantica'?'SEM':'TXT'}</span>` : '';
  const chip = r.category ? `<span class="chip">${esc(r.category)}</span>` : '';
  const novo = r.is_new ? ' <span class="badge new">novo</span>' : '';
  const off = (r.hidden || r.hidden_auto) ? ' off' : '';
  return `<div class="row${off}" data-id="${r.id}">
    <div class="grow"><span class="nm">${esc(r.name)}</span>${novo}${matched}
      <span class="mini">${esc(r.publisher||'')}${r.version?' · v'+esc(r.version):''}</span></div>
    ${chip}
    <div class="acts">
      ${actBtn('cloud', 'abrir no winget (terminal)', r.winget_id? null : null, !r.winget_id)}
      ${actBtn('external', 'abrir no UniGetUI', null, !r.winget_id)}
      ${actBtn('copy', 'copiar ids', null, !r.winget_id && !r.choco_id)}
      ${actBtn('eyeoff', 'ocultar da lista', null)}
    </div>
  </div>`;
}

async function appAction(act, id) {
  if (act === 'copy') {
    const d = await api.get(`/api/apps/${id}`);
    await copyText([d.app.winget_id, d.app.choco_id].filter(Boolean).join('\n') || d.app.name);
    return;
  }
  if (act === 'eyeoff') {
    await api.post(`/api/apps/${id}`, {hidden: 1});
    toast('ocultado'); loadList();
    return;
  }
  const d = await api.get(`/api/apps/${id}`);
  const wg = d.app.winget_id;
  if (!wg) { toast('sem winget id'); return; }
  if (act === 'cloud') { await api.post('/api/actions/winget', {ids: [wg]}); toast('terminal aberto — confirme lá'); }
  if (act === 'external') { await api.post('/api/actions/unigetui', {ids: [wg]}); toast('UniGetUI aberto'); }
}

async function openDrawer(id) {
  const d = await api.get(`/api/apps/${id}`);
  if (!d.app) return;
  await api.post(`/api/apps/${id}`, {is_new: 0});
  state.appSel = id;
  const a = d.app;
  const tags = (() => { try { return JSON.parse(a.tags||'[]'); } catch { return []; } })();
  const pks = await api.get('/api/packages');
  const rels = (d.relacoes||[]).map(r => `
    <div class="rel">${icon('link')}<span><b>${esc(r.outro_nome)}</b> <span class="lbl">— ${esc(r.label||r.kind)}</span></span></div>`).join('');
  $('#drawer').innerHTML = `
    <div class="dh"><h2>${esc(a.name)}</h2><button class="btn ghost" id="d-close">${icon('x')}</button></div>
    <div class="meta">${esc(a.publisher||'sem editor')}${a.version?' · v'+esc(a.version):''}${a.install_date?' · '+esc(a.install_date):''}</div>
    ${a.description?`<div class="desc">${esc(a.description)}</div>`:'<div class="desc" style="font-style:italic">sem descrição ainda — rode o enriquecimento IA</div>'}
    ${tags.length?`<div>${tags.map(t=>`<span class="tag">${esc(t)}</span>`).join('')}</div>`:''}
    <div class="block"><div class="lbl">instalação</div>
      <div class="rel">${icon('cloud')}<span class="mono" style="font-size:11px">winget: ${a.winget_id?esc(a.winget_id):'—'}</span></div>
      <div class="rel">${icon('box')}<span class="mono" style="font-size:11px">choco: ${a.choco_id?esc(a.choco_id):'—'}</span></div>
    </div>
    ${rels?`<div class="block"><div class="lbl">relações</div>${rels}</div>`:''}
    ${(d.pacotes||[]).length?`<div class="block"><div class="lbl">nos pacotes</div>${d.pacotes.map(p=>`<div class="rel">${icon('box')}<span>${esc(p.name)}</span></div>`).join('')}</div>`:''}
    <div class="block"><div class="lbl">ações</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px">
        <button class="btn" id="d-winget" ${a.winget_id?'':'disabled'}>${icon('terminal')} winget</button>
        <button class="btn" id="d-uni" ${a.winget_id?'':'disabled'}>${icon('external')} UniGetUI</button>
        <button class="btn" id="d-copy">${icon('copy')} copiar</button>
        <button class="btn" id="d-hide">${icon('eyeoff')} ocultar</button>
      </div>
      <div class="lbl" style="margin-top:10px">adicionar a pacote</div>
      <div style="display:flex;gap:6px">
        <select id="d-pkg" style="flex:1">
          <option value="">— escolher —</option>
          ${pks.items.map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('')}
        </select>
        <button class="btn" id="d-addpkg">${icon('plus')}</button>
      </div>
    </div>`;
  $('#drawer').classList.remove('hidden');
  $('#d-close').onclick = () => $('#drawer').classList.add('hidden');
  $('#d-copy').onclick = () => copyText([a.winget_id, a.choco_id].filter(Boolean).join('\n') || a.name);
  $('#d-hide').onclick = async () => { await api.post(`/api/apps/${id}`, {hidden:1}); toast('ocultado'); $('#drawer').classList.add('hidden'); loadList(); };
  $('#d-winget').onclick = async () => { await api.post('/api/actions/winget', {ids:[a.winget_id]}); toast('terminal aberto'); };
  $('#d-uni').onclick = async () => { await api.post('/api/actions/unigetui', {ids:[a.winget_id]}); toast('UniGetUI aberto'); };
  $('#d-addpkg').onclick = async () => {
    const pid = +$('#d-pkg').value;
    if (!pid) { toast('escolha um pacote'); return; }
    await api.post(`/api/packages/${pid}/toggle/${id}`);
    toast('adicionado ao pacote');
  };
}

// ------------------------------------------------------------------ grafo
async function renderGraph() {
  const m = $('#main .wrap');
  m.innerHTML = `
    <div class="sec-head">
      <div><h1>grafo <span class="cnt" id="g-count"></span></h1>
      <div class="sub">nós = apps · losango = pacote · linhas = relações · clique para ver</div></div>
      <div style="display:flex;gap:14px;align-items:center">
        <label style="display:flex;gap:6px;align-items:center;color:var(--dim);font-size:11px"><input type="checkbox" id="chk-ext"> extensões</label>
        <label style="display:flex;gap:6px;align-items:center;color:var(--dim);font-size:11px"><input type="checkbox" id="chk-pkg" checked> pacotes</label>
      </div>
    </div>
    <div id="graphbox"><div class="graph-panel hidden" id="g-panel"></div></div>
    <div class="legend"><span>aplicativo</span><span>pacote</span><span style="opacity:.6">extensão</span></div>`;
  $('#chk-ext').checked = state.withExt;
  $('#chk-pkg').checked = state.withPkg;
  $('#chk-ext').onchange = e => { state.withExt = e.target.checked; drawGraph(); };
  $('#chk-pkg').onchange = e => { state.withPkg = e.target.checked; drawGraph(); };
  await drawGraph();
}

async function drawGraph() {
  const data = await api.get(`/api/graph?com_extensoes=${state.withExt?1:0}&com_pacotes=${state.withPkg?1:0}`);
  $('#g-count').textContent = `· ${data.nodes.length} nós · ${data.edges.length} arestas`;
  const degree = {};
  data.edges.forEach(e => { degree[e.from]=(degree[e.from]||0)+1; degree[e.to]=(degree[e.to]||0)+1; });
  const nodes = data.nodes.map(n => {
    const base = { id: n.id, label: n.nome, title: n.nome };
    if (n.tipo === 'app') {
      const size = Math.min(6 + (degree[n.id]||0)*1.1, 15);
      return {...base, shape:'dot', size, color:{background:'#151518', border:'#3d3d44'}};
    }
    if (n.tipo === 'pacote') return {...base, shape:'diamond', size:12, color:{background:'#1a1a1e', border:'#6a6a72'}};
    return {...base, shape:'dot', size:4, color:{background:'#151518', border:'#2c2c31'}, font:{size:8, color:'#4d4d52'}};
  });
  const edges = data.edges.map(e => ({
    from: e.from, to: e.to, label: e.tipo==='ia'? e.rotulo : '', title: e.rotulo||e.tipo,
    dashes: e.tipo==='ia' ? [4,5] : (e.tipo==='pacote' ? [2,4] : false),
    color: {color: e.tipo==='ia' ? '#333338' : (e.tipo==='pacote' ? '#2a2a2f' : '#26262b'), highlight:'#b0b0b4'},
    width: e.tipo==='ia'?1.4:1,
    font: {size:9, color:'#4d4d52', strokeWidth:0},
  }));
  const box = $('#graphbox');
  if (state.net) { state.net.destroy(); state.net = null; }
  state.net = new vis.Network(box, {nodes: new vis.DataSet(nodes), edges: new vis.DataSet(edges)}, {
    autoResize: true,
    nodes: {font:{face:'ui-monospace, Consolas, monospace', color:'#9a9a9e', size:11}, borderWidth: 1.2, shadow:false},
    edges: {smooth:{type:'dynamic'}},
    physics: {barnesHut: {springLength: 130, gravitationalConstant: -2600, damping: 0.25}},
    interaction: {hover: true, tooltipDelay: 120},
  });
  state.net.on('click', async p => {
    if (!p.nodes.length) { $('#g-panel').classList.add('hidden'); return; }
    const id = p.nodes[0];
    if (String(id).startsWith('ext:')) {
      const eid = id.split(':')[1];
      $('#g-panel').innerHTML = `<div class="lbl">extensão</div><div style="font-size:11px">${esc(eid)}</div>`;
      $('#g-panel').classList.remove('hidden'); return;
    }
    if (String(id).startsWith('pkg:')) {
      const pid = id.split(':')[1];
      const d = await api.get(`/api/packages/${pid}`);
      $('#g-panel').innerHTML = `<div class="lbl">pacote</div><div style="margin-bottom:6px"><b>${esc(d.pacote.name)}</b></div><div class="mini">${d.apps.length} apps</div>
        <div style="margin-top:8px"><button class="btn" data-open-pkg="${pid}">abrir pacote</button></div>`;
      $('#g-panel').classList.remove('hidden');
      $('#g-panel [data-open-pkg]').onclick = () => { location.hash = '#/packages'; };
      return;
    }
    const d = await api.get(`/api/apps/${+id}`);
    if (!d.app) return;
    const rels = (d.relacoes||[]).slice(0,6).map(r=>`<div class="rel">${icon('link')}<span style="font-size:11px">${esc(r.outro_nome)} — ${esc(r.label||r.kind)}</span></div>`).join('');
    $('#g-panel').innerHTML = `
      <div class="lbl">${esc(d.app.category||'aplicativo')}</div>
      <div style="margin-bottom:6px"><b>${esc(d.app.name)}</b></div>
      ${d.app.description?`<div class="mini" style="margin-bottom:8px">${esc(d.app.description)}</div>`:''}
      ${rels}
      <div style="margin-top:8px"><button class="btn" data-app="${d.app.id}">ficha completa</button></div>`;
    $('#g-panel').classList.remove('hidden');
    $('#g-panel [data-app]').onclick = () => openDrawer(d.app.id);
  });
}

// ------------------------------------------------------------------ pacotes
async function renderPackages() {
  const m = $('#main .wrap');
  if (state.pkgSel) { await renderPkgDetail(m); return; }
  const res = await api.get('/api/packages');
  m.innerHTML = `
    <div class="sec-head">
      <div><h1>pacotes <span class="cnt">· ${res.items.length}</span></h1>
      <div class="sub">grupos exportáveis — winget.json p/ UniGetUI, linha choco, markdown</div></div>
      <div style="display:flex;gap:6px">
        <input type="text" id="pkg-nome" placeholder="nome do pacote">
        <button class="btn" id="pkg-criar">${icon('plus')} criar</button>
      </div>
    </div>
    <div>${res.items.map(p=>`
      <div class="pkg" data-pkg="${p.id}">
        <span class="nm">${esc(p.name)}</span> <span class="cnt">· ${p.n} apps</span>
        ${p.summary?`<div class="mini" style="margin-top:4px;color:var(--mut)">${esc(p.summary.slice(0,140))}${p.summary.length>140?'…':''}</div>`:''}
      </div>`).join('') || '<div class="sub" style="margin-top:16px">nenhum pacote ainda — crie um e adicione apps.</div>'}</div>`;
  $('#pkg-criar').onclick = async () => {
    const nm = $('#pkg-nome').value.trim();
    if (!nm) return;
    const r = await api.post('/api/packages', {name: nm});
    toast('pacote criado'); await renderPackages();
  };
  $$('#main [data-pkg]').forEach(el => el.onclick = () => { state.pkgSel = +el.dataset.pkg; render(); });
}

async function renderPkgDetail(m) {
  const d = await api.get(`/api/packages/${state.pkgSel}`);
  if (!d.pacote) { state.pkgSel = null; await renderPackages(); return; }
  const p = d.pacote;
  const apps = await api.get('/api/apps');
  const fora = (apps.items||[]).filter(a => !d.apps.some(x => x.id === a.id));
  m.innerHTML = `
    <div class="sec-head">
      <div style="display:flex;align-items:center;gap:10px">
        <button class="btn ghost" id="pkg-back">${icon('back')}</button>
        <div><h1>${esc(p.name)} <span class="cnt">· ${d.apps.length} apps</span></h1></div>
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end">
        <button class="btn" id="p-summary">${icon('spark')} resumo IA</button>
        <button class="btn" id="p-json">${icon('download')} winget.json</button>
        <button class="btn" id="p-choco">${icon('copy')} choco</button>
        <button class="btn" id="p-md">${icon('copy')} markdown</button>
        <button class="btn" id="p-uni">${icon('external')} UniGetUI</button>
        <button class="btn" id="p-wg">${icon('terminal')} winget</button>
        <button class="btn danger ghost" id="p-del">${icon('x')}</button>
      </div>
    </div>
    ${p.summary?`<div class="summary">${esc(p.summary)}</div>`:''}
    <div class="lbl" style="margin:14px 0 6px;color:var(--dim);font-size:10px;letter-spacing:.1em;text-transform:uppercase">adicionar app</div>
    <div class="searchbox">${icon('search')}<input type="search" id="p-addq" placeholder="digite para filtrar…"></div>
    <div id="p-addlist" style="margin:6px 0 16px"></div>
    <div class="lbl" style="margin-bottom:6px;color:var(--dim);font-size:10px;letter-spacing:.1em;text-transform:uppercase">no pacote</div>
    <div id="p-items"></div>`;

  const renderItems = () => {
    $('#p-items').innerHTML = d.apps.map(a => `
      <div class="row"><div class="grow"><span class="nm">${esc(a.name)}</span><span class="mini">${esc(a.publisher||'')}</span></div>
      <div class="acts" style="opacity:1"><button class="btn ghost" data-rm="${a.id}" title="remover">${icon('x')}</button></div></div>`).join('')
      || '<div class="sub">vazio.</div>';
    $$('#p-items [data-rm]').forEach(b => b.onclick = async () => {
      await api.post(`/api/packages/${state.pkgSel}/toggle/${+b.dataset.rm}`);
      d.apps = d.apps.filter(x => x.id !== +b.dataset.rm); renderItems();
    });
  };
  renderItems();

  const addList = el => {
    $('#p-addlist').innerHTML = el.slice(0, 12).map(a => `
      <div class="row"><div class="grow"><span class="nm">${esc(a.name)}</span><span class="mini">${esc(a.publisher||'')}</span></div>
      <div class="acts" style="opacity:1"><button class="btn ghost" data-add="${a.id}">${icon('plus')}</button></div></div>`).join('');
    $$('#p-addlist [data-add]').forEach(b => b.onclick = async () => {
      await api.post(`/api/packages/${state.pkgSel}/toggle/${+b.dataset.add}`);
      const a = fora.find(x => x.id === +b.dataset.add);
      d.apps.push(a); fora.splice(fora.indexOf(a), 1); renderItems(); addList([]);
    });
  };
  $('#p-addq').oninput = e => {
    const q = e.target.value.toLowerCase();
    addList(fora.filter(a => a.name.toLowerCase().includes(q) || (a.publisher||'').toLowerCase().includes(q)));
  };

  $('#pkg-back').onclick = () => { state.pkgSel = null; render(); };
  $('#p-del').onclick = async () => { await api.del(`/api/packages/${state.pkgSel}`); state.pkgSel = null; toast('pacote removido'); render(); };
  $('#p-summary').onclick = async () => {
    toast('gerando resumo…'); const r = await api.post(`/api/packages/${state.pkgSel}/summary`);
    if (r.resumo) { toast('resumo pronto'); await renderPkgDetail($('#main .wrap')); }
  };
  $('#p-json').onclick = async () => {
    const r = await api.get(`/api/packages/${state.pkgSel}/export?fmt=winget`);
    const blob = new Blob([r.content], {type:'application/json'});
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = r.filename; a.click();
  };
  $('#p-choco').onclick = async () => { const r = await api.get(`/api/packages/${state.pkgSel}/export?fmt=choco`); copyText(r.content); };
  $('#p-md').onclick = async () => { const r = await api.get(`/api/packages/${state.pkgSel}/export?fmt=markdown`); copyText(r.content); };
  $('#p-uni').onclick = async () => { await api.post(`/api/packages/${state.pkgSel}/unigetui`); toast('UniGetUI aberto'); };
  $('#p-wg').onclick = async () => {
    const ids = d.apps.map(a => a.winget_id).filter(Boolean);
    if (!ids.length) { toast('nenhum winget id'); return; }
    await api.post('/api/actions/winget', {ids}); toast('terminal aberto — confirme lá');
  };
}

// ------------------------------------------------------------------ extensões
async function renderExts() {
  const m = $('#main .wrap');
  const res = await api.get('/api/extensions');
  m.innerHTML = `
    <div class="sec-head"><div><h1>extensões <span class="cnt">· ${res.items.length}</span></h1>
    <div class="sub">extensões do VS Code — aparecem no grafo contidas no VS Code</div></div></div>
    <div>${res.items.map(e=>`
      <div class="row" data-ext="${e.id}">
        <div class="grow"><span class="nm">${esc(e.name)}</span>${e.is_new?' <span class="badge new">nova</span>':''}
        <span class="mini">${esc(e.ext_id)}</span></div>
        <div class="acts" style="opacity:1">${actBtn('eyeoff','ocultar',null)}</div>
      </div>`).join('')}</div>`;
  $$('#main [data-act]').forEach(b => b.onclick = async () => {
    const id = +b.closest('[data-ext]').dataset.ext;
    await api.post(`/api/extensions/${id}`, {hidden: 1});
    toast('ocultada'); renderExts();
  });
}

// ------------------------------------------------------------------ sugestões
async function renderSuggest() {
  const m = $('#main .wrap');
  const res = await api.get('/api/suggestions');
  await api.post('/api/suggestions/mark_read');
  m.innerHTML = `
    <div class="sec-head">
      <div><h1>sugestões <span class="cnt">· ${res.items.length}</span></h1>
      <div class="sub">ferramentas novas que completam seu ecossistema — escolhidas pela IA</div></div>
      <button class="btn" id="s-ask">${icon('spark')} pedir sugestões</button>
    </div>
    <div>${res.items.map(s=>`
      <div class="card" data-sug="${s.id}">
        <div class="nm">${esc(s.name)}</div>
        <div class="why">${esc(s.why)}</div>
        ${s.liga_nomes && s.liga_nomes.length?`<div class="liga">${s.liga_nomes.map(n=>`<span class="chip">${esc(n)}</span>`).join('')}</div>`:''}
        <div class="foot">
          <div style="display:flex;gap:4px">
            ${s.winget_id?`<button class="btn ghost" data-copy="wg:${esc(s.winget_id)}" title="copiar winget id">${icon('copy')}</button>`:''}
            ${s.choco_id?`<button class="btn ghost" data-copy="ch:${esc(s.choco_id)}" title="copiar pacote choco">${icon('copy')}</button>`:''}
            ${s.winget_id?`<button class="btn ghost" data-uni="${esc(s.winget_id)}" title="abrir no UniGetUI">${icon('external')}</button>`:''}
          </div>
          <button class="btn ghost" data-dismiss="${s.id}" title="descartar">${icon('x')}</button>
        </div>
      </div>`).join('') || '<div class="sub" style="margin-top:16px">sem sugestões — clique em "pedir sugestões".</div>'}</div>`;
  $('#s-ask').onclick = async () => { toast('pedindo sugestões…'); await api.post('/api/jobs/suggest'); };
  $$('#main [data-copy]').forEach(b => b.onclick = () => copyText(b.dataset.copy.split(':').slice(1).join(':')));
  $$('#main [data-uni]').forEach(b => b.onclick = async () => { await api.post('/api/actions/unigetui', {ids:[b.dataset.uni]}); });
  $$('#main [data-dismiss]').forEach(b => b.onclick = async () => {
    await api.post(`/api/suggestions/${+b.dataset.dismiss}/dismiss`);
    renderSuggest();
  });
}

// ------------------------------------------------------------------ ajustes
async function renderSettings() {
  const m = $('#main .wrap');
  const s = await api.get('/api/settings');
  state.cfg = s;
  const emb = await api.get('/api/embed/status');
  m.innerHTML = `
    <div class="sec-head"><div><h1>ajustes</h1><div class="sub">chave, modelo, comportamento e manutenção</div></div></div>
    <div class="set"><div><div class="lbl">chave OpenRouter</div><div class="dsc">usada p/ enriquecer e sugerir (modelos grátis)</div></div>
      <input type="password" id="s-key" placeholder="${s.has_key?'••• configurada':'cole a chave'}"></div>
    <div class="set"><div><div class="lbl">modelo de chat</div><div class="dsc">padrão: deepseek-v4-flash (grátis)</div></div>
      <input type="text" id="s-model" value="${esc(s.model)}"></div>
    <div class="set"><div><div class="lbl">modelo de embeddings</div><div class="dsc">${emb.carregado?`carregado · dim ${emb.dimensao}`:'baixado no 1º uso'}</div></div>
      <select id="s-embed">${(s.modelos_embeds||[]).map(x=>`<option ${x===s.embed_model?'selected':''}>${esc(x)}</option>`).join('')}</select></div>
    <div class="set"><div><div class="lbl">sugestões automáticas ao abrir</div><div class="dsc">verifica novos candidatos quando o app abre</div></div>
      <input type="checkbox" id="s-auto" ${s.sugestoes_auto==='1'?'checked':''}></div>
    <div class="set"><div><div class="lbl">bolinha laranja nas sugestões</div><div class="dsc">única cor do app — pode desligar</div></div>
      <input type="checkbox" id="s-dot" ${s.notificar_dot==='1'?'checked':''}></div>
    <div class="set"><div><div class="lbl">escanear ao abrir</div><div class="dsc">detecta apps novos automaticamente</div></div>
      <input type="checkbox" id="s-scan" ${s.scan_on_start==='1'?'checked':''}></div>
    <div style="margin-top:16px"><button class="btn" id="s-save">${icon('check')} salvar</button></div>
    <div class="block" style="margin-top:22px;border-top:1px solid var(--line);padding-top:16px">
      <div class="lbl" style="color:var(--dim);font-size:10px;letter-spacing:.1em;text-transform:uppercase;margin-bottom:10px">manutenção</div>
      <div class="grid2">
        <button class="btn wide" id="m-scan">${icon('refresh')} rescanear máquina</button>
        <button class="btn wide" id="m-enrich">${icon('spark')} enriquecer apps (IA)</button>
        <button class="btn wide" id="m-rels">${icon('graph')} gerar relações (IA)</button>
        <button class="btn wide" id="m-reindex">${icon('search')} reindexar busca semântica</button>
      </div>
      <div class="note">scan: winget + choco + registro + extensões · enriquecer: até 60 apps por vez</div>
    </div>`;
  $('#s-save').onclick = async () => {
    await api.post('/api/settings', {
      openrouter_key: $('#s-key').value || null,
      model: $('#s-model').value.trim() || null,
      embed_model: $('#s-embed').value,
      sugestoes_auto: $('#s-auto').checked ? '1' : '0',
      notificar_dot: $('#s-dot').checked ? '1' : '0',
      scan_on_start: $('#s-scan').checked ? '1' : '0',
    });
    toast('salvo');
  };
  $('#m-scan').onclick = () => api.post('/api/jobs/scan').then(() => toast('varredura iniciada'));
  $('#m-enrich').onclick = () => api.post('/api/jobs/enrich').then(() => toast('enriquecimento iniciado'));
  $('#m-rels').onclick = () => api.post('/api/jobs/relations').then(() => toast('relações iniciadas'));
  $('#m-reindex').onclick = () => api.post('/api/jobs/reindex').then(() => toast('reindexação iniciada (baixa modelo no 1º uso)'));
}

// ------------------------------------------------------------------ dot + jobs
async function refreshDot() {
  const st = await api.get('/api/state');
  const on = st.sugestoes_nao_lidas > 0 && state.cfg.notificar_dot !== '0';
  $('#dot').classList.toggle('hidden', !on);
}

async function tick() {
  const jobs = await api.get('/api/jobs');
  const running = Object.entries(jobs).find(([n, j]) => !j.done);
  const line = $('#jobline');
  if (running) {
    const [name, j] = running;
    const pr = j.progress && typeof j.progress === 'object' ? ` ${j.progress.feito}/${j.progress.total}` : '';
    line.textContent = `${name}${pr}…`;
    if (j.status === 'error') { line.textContent = `${name}: erro`; toast(`${name} falhou: ${j.error}`); }
  } else {
    line.textContent = '';
    if (window._prevDone && jobs[window._prevDone]?.status === 'done') {
      toast(`${window._prevDone} concluído`);
      render();
    }
    for (const [n, j] of Object.entries(jobs)) {
      if (j.done && window._seenDone?.[n] !== true) {
        window._seenDone = window._seenDone || {};
        window._seenDone[n] = true;
        toast(`${n} concluído`);
        render();
      }
    }
  }
}

// ------------------------------------------------------------------ boot
document.addEventListener('DOMContentLoaded', async () => {
  const s = await api.get('/api/settings');
  state.cfg = s;
  window.addEventListener('hashchange', route);
  $('#btn-sair').onclick = async () => { await api.post('/api/shutdown'); };
  route();
  setInterval(tick, 2500);
});
