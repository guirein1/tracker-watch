'use strict';
const $ = id => document.getElementById(id);
const AREAS = [['hoje', 'Hoje'], ['seeds', 'Seeds'], ['pedidos', 'Pedidos'], ['mensagens', 'Mensagens'], ['ajustes', 'Ajustes']];
const LIDO = ['Conectado', 'Consulta parcial'];
// Seções dos sites que falam de seed. O resto é mensagem ou notificação.
const RISCO = ['Risco', 'Pré-avisos', 'H&R'], SEED = [...RISCO, 'Histórico de pré-avisos', 'Histórico de seed'];
const CAUSAS = {
  'Exclusão confirmada': ['Excluídos pelo tracker', 'O site apagou estes torrents. Eles não contam mais seed.'],
  'Não registrado': ['Não reconhecidos pelo tracker', 'O site não encontra estes torrents. Podem ter sido excluídos ou substituídos.'],
  'Arquivo ausente': ['Arquivo não encontrado', 'O qBittorrent não achou os arquivos no disco.'],
  'Erro de anúncio': ['Tracker recusou ou não respondeu', 'Costuma ser passageiro. O qBittorrent tenta de novo sozinho.'],
  'Limite de conexões': ['Aguardando vaga no tracker', 'O site diz que já há 3 conexões suas em cada um. O app acompanha até liberar.'],
  'Parado': ['Parados no qBittorrent', 'Estes torrents não estão semeando.'],
};
const ESTADOS = {stalledUP: 'Semeando, sem ninguém baixando', uploading: 'Enviando agora', missingFiles: 'Arquivo não encontrado', stoppedUP: 'Completo, parado', stoppedDL: 'Incompleto, parado', pausedUP: 'Completo, parado', pausedDL: 'Incompleto, parado', queuedUP: 'Na fila para semear', forcedUP: 'Semeando', checkingUP: 'Conferindo arquivos', checkingResumeData: 'Conferindo arquivos', stalledDL: 'Baixando, sem fontes', downloading: 'Baixando', error: 'Erro no qBittorrent'};

let s, area = '', parte = 'verificar', limite = 50, abertos = new Set(), filtrosAbertos = false, desvio = 0, falhou = false;
const filtro = {seeds: '', pedidos: '', mensagens: '', app: '', categoria: '', genero: '', destino: ''};
let vistoAte = Number(localStorage.getItem('mensagensVistas') || 0), marcaNovas = vistoAte;

// ---------- montagem da página ----------
function el(tag, props = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'on') for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
    else if (k === 'class') e.className = v;
    else if (k in e && typeof v !== 'string') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...filhos.flat().filter(f => f != null && f !== false));
  return e;
}
const botao = (texto, fn, principal, props = {}) => el('button', {class: principal ? 'p' : '', on: {click: fn}, ...props}, texto);

// Troca só os blocos cujo conteúdo mudou. Assim a tela atualiza sem perder foco, rolagem ou texto digitado.
function encaixar(raiz, blocos) {
  const velhos = new Map([...raiz.children].map(e => [e.dataset.k, e]));
  let pos = raiz.firstElementChild;
  for (const [k, conteudo, criar, atualizar] of blocos) {
    const sig = JSON.stringify(conteudo);
    let e = velhos.get(k);
    if (e && e._sig !== sig) {
      const novo = criar();
      if (pos === e) pos = novo;
      e.replaceWith(novo); e = novo;
    } else if (!e) e = criar();
    velhos.delete(k);
    e.dataset.k = k; e._sig = sig;
    if (e === pos) pos = pos.nextElementSibling; else raiz.insertBefore(e, pos);
    atualizar?.(e);
  }
  for (const e of velhos.values()) e.remove();
}
const lista = (k, itens) => [k, 'lista', () => el('div', {class: 'lista'}), e => encaixar(e, itens)];
const titulo = (k, t) => [k, t, () => el('h2', {}, t)];
const vazio = (k, t) => [k, t, () => el('p', {class: 'vazio'}, t)];

// ---------- tempo ----------
const agora = () => Date.now() / 1000 + desvio;
function duracao(seg) {
  const m = Math.round(seg / 60);
  if (m < 1) return 'menos de 1 min';
  if (m < 60) return m + ' min';
  const h = Math.round(m / 60);
  if (h < 24) return h + ' h';
  const d = Math.round(h / 24);
  return d + (d === 1 ? ' dia' : ' dias');
}
function escreverHora(e) {
  const t = Number(e.dataset.t), d = t - agora();
  e.textContent = e.dataset.modo === 'hora' ? new Date(t * 1000).toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'})
    : e.dataset.modo === 'dia' ? new Date(t * 1000).toLocaleDateString('pt-BR', {day: '2-digit', month: '2-digit'}) + ' ' + new Date(t * 1000).toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'})
    : e.dataset.modo === 'futuro' ? (d < 30 ? 'em instantes' : 'em ' + duracao(d)) : 'há ' + duracao(Math.max(0, -d));
}
function hora(t, modo = '') {
  const e = el('time', {'data-t': String(t), 'data-modo': modo, title: new Date(t * 1000).toLocaleString('pt-BR')});
  escreverHora(e);
  return e;
}

// ---------- leitura dos dados ----------
const plural = (n, um, varios) => n.toLocaleString('pt-BR') + ' ' + (n === 1 ? um : varios);
const nomeSite = h => s.sites[h]?.name || h;
const mensagens = () => Object.entries(s.sites).flatMap(([site, d]) => (d.messages || []).map(m => ({...m, site, secao: m.secao || m.kind})));

function situacao(d) {
  const a = d.agenda || {};
  if (d.busy) return ['ambar', 'em uso agora'];
  if (a.ajuda === 'login') return ['verm', 'precisa entrar'];
  if (d.status === 'Sem sessão') return ['verm', 'falta entrar'];
  if (a.ajuda === 'falha') return ['verm', 'não responde'];
  if (a.falhas) return ['ambar', 'tentando de novo'];
  if (d.status === 'Consulta parcial') return ['ambar', 'leitura parcial'];
  if (!LIDO.includes(d.status)) return ['ambar', 'aguardando leitura'];
  return ['', null];
}

const semVaga = () => s.alerts.filter(a => a.kind === 'Limite de conexões' && a.desde && agora() - a.desde > 86400).length;

function gruposDeSeed() {
  const grupos = [], ms = mensagens();
  const linha = (m, i) => ({k: m.site + i + m.title, titulo: m.title, sub: nomeSite(m.site) + (RISCO.includes(m.secao) ? '' : ' • ' + m.secao)});
  const risco = ms.filter(m => RISCO.includes(m.secao)), historico = ms.filter(m => SEED.includes(m.secao) && !RISCO.includes(m.secao));
  if (risco.length) grupos.push({k: 'risco', cor: 'verm', titulo: 'H&R e avisos dos sites', sub: 'Torrents que os sites apontam como pendentes de seed.', itens: risco.map(linha)});
  const devendo = (d, i) => ({k: d.title + i, titulo: d.title, sub: d.site + ' • faltam ' + duracao(d.faltam) + ' de seed' + (d.confirmado ? ' • confirmado pelo site' : ' • pela regra, sem aviso do site') + (d.semeando ? '' : ' • ' + (ESTADOS[d.state] || d.state))});
  const travados = s.hr.filter(d => !d.semeando), correndo = s.hr.filter(d => d.semeando);
  if (travados.length) grupos.push({k: 'hrparado', cor: 'verm', titulo: 'H&R pendente e parado', sub: 'O tempo de H&R não corre enquanto estiverem assim.', itens: travados.map(devendo)});
  if (correndo.length) grupos.push({k: 'hrcorrendo', cor: '', titulo: 'Cumprindo H&R', sub: 'Semeando normalmente. O tempo que falta já inclui a margem das regras.', itens: correndo.map(devendo)});
  if (s.reseeds.length) grupos.push({k: 'reseeds', cor: 'ambar', titulo: 'Possíveis reseeds', sub: 'Nada baixado nem semeado por estes torrents, e nenhum aviso de H&R nos sites. O app confere tudo e semeia só o que der 100%, sem baixar.', itens: s.reseeds.map(r => ({k: r.hash, titulo: r.title,
    sub: nomeSite(r.site) + ' • ' + (r.resultado || (r.arquivos ? 'arquivos encontrados, falta conferir' : 'arquivos ausentes ou com tamanho diferente')), hash: r.arquivos && r.hash, ocupado: !!s.mao}))});
  const discos = new Map(), causas = new Map();
  for (const a of s.alerts) {
    const mapa = a.volume ? discos : causas, k = a.volume || a.kind;
    if (!mapa.has(k)) mapa.set(k, new Map());
    const g = mapa.get(k), chave = a.title + a.state;
    if (g.has(chave)) g.get(chave).sites.add(nomeSite(a.site)); else g.set(chave, {a, sites: new Set([nomeSite(a.site)])});
  }
  const itens = g => [...g.entries()].map(([k, {a, sites}]) => ({k, titulo: a.title, sub: [...sites].join(', ') + ' • ' + (ESTADOS[a.state] || a.state)}));
  for (const [v, n] of Object.entries(s.volumes)) grupos.push({k: 'disco' + v, cor: 'verm', n, titulo: 'Disco ' + v + (s.discos[v]?.estado && s.discos[v].estado !== 'fora' ? ' montado, torrents aguardando' : ' parece fora do ar'), sub: plural(n, 'torrent está sem arquivo', 'torrents estão sem arquivo') + '. Pedidos deste disco ficam pausados até ele voltar.', itens: itens(discos.get(v) || new Map())});
  for (const k of new Set([...Object.keys(CAUSAS), ...causas.keys()])) if (causas.has(k)) {
    const [t, sub] = CAUSAS[k] || [k, ''];
    grupos.push({k, cor: k === 'Limite de conexões' || k === 'Erro de anúncio' ? 'ambar' : 'verm', titulo: t, sub, itens: itens(causas.get(k))});
  }
  if (historico.length) grupos.push({k: 'historico', cor: '', titulo: 'Histórico de seed nos sites', sub: 'Registros antigos. Nem todos exigem ação.', itens: historico.map(linha)});
  for (const g of grupos) g.n ??= g.itens.length;
  const lento = grupos.find(g => g.k === 'Limite de conexões'), velhos = semVaga();
  if (lento && velhos) { lento.cor = 'verm'; lento.sub = plural(velhos, 'torrent espera', 'torrents esperam') + ' há mais de um dia. Confira no site se há conexões antigas presas.'; }
  return grupos;
}

const caixa = () => mensagens().filter(m => !SEED.includes(m.secao)).sort((a, b) => (b.visto || 0) - (a.visto || 0));
const semAno = t => t.replace(/\s*\((19|20)\d\d\)\s*$/, '') || t;
const sabePedir = (c, x) => !c?.tipos || c.tipos.includes(x.app);
const nomeItem = x => semAno(x.title) + (x.year ? ' (' + x.year + ')' : '') + (x.season ? ', temporada ' + x.season : '');

const livre = c => !c.approved && c.result === 'Sem correspondência';
const andando = c => ['Na fila', 'Em conferência', 'Publicando'].includes(c.result);
const num = n => n.toLocaleString('pt-BR');
const pontos = n => num(n) + (n === 1 ? ' ponto' : ' pontos');

const TROCAS = [
  ['juntar', {titulo: 'Trocar pela versão nova', acao: 'Trocar', conta: ['torrent removido tem versão nova', 'torrents removidos têm versão nova'], sub: 'Os arquivos que você já tem são reaproveitados.'}],
  ['apagar', {titulo: 'Apagar, não terminaram de baixar', acao: 'Apagar', conta: ['torrent removido não terminou de baixar', 'torrents removidos não terminaram de baixar'], sub: 'Nenhum outro torrent nem a biblioteca usa estes arquivos.'}],
  ['soltar', {titulo: 'Tirar do qBittorrent e manter os arquivos', acao: 'Tirar', conta: ['torrent removido está completo e sem versão nova', 'torrents removidos estão completos e sem versão nova'], sub: 'Trocas futuras ficam com o Radarr e o Sonarr.'}],
  ['conferir', {titulo: 'Para você conferir', conta: ['torrent removido precisa da sua conferência', 'torrents removidos precisam da sua conferência'], sub: 'O app não mexeu nestes. O motivo está em cada um.'}],
];
const aFazer = k => s.trocas.filter(p => !p.feito && p.acao === k);

function decisoes() {
  const out = [], ir = (a, abrir) => () => { if (abrir) abertos.add(abrir); location.hash = a; };
  for (const [site, d] of Object.entries(s.sites)) {
    const a = d.agenda || {}, entrar = () => agir('login', site);
    if (d.busy) continue;
    if (a.ajuda === 'login') out.push(['l' + site, 'A sessão do ' + d.name + ' expirou', 'As outras leituras continuam. Este site volta sozinho depois que você entrar.', [['Entrar', entrar, 1]]]);
    else if (d.status === 'Sem sessão') out.push(['l' + site, 'Entre no ' + d.name + ' para começar', 'O app só lê o site depois do primeiro login.', [['Entrar', entrar, 1]]]);
    else if (a.ajuda === 'falha') out.push(['l' + site, d.name + ' não responde', plural(a.falhas, 'tentativa falhou', 'tentativas falharam') + '. Pode ser o site fora do ar ou uma verificação de segurança.', [['Entrar', entrar], ['Tentar agora', () => agir('collect', site), 1]]]);
  }
  const verPedidos = p => () => { parte = p; location.hash = 'pedidos'; }, livres = s.checks.filter(livre);
  if (livres.length > 3) out.push(['livres', livres.length + ' pedidos prontos para revisar', 'Nenhum tem pedido aberto no site. Os rascunhos estão prontos.', [['Ver pedidos', verPedidos('prontos'), 1]]]);
  else for (const c of livres) out.push(['c' + c.token, nomeItem(c.item) + ' não tem pedido aberto', 'Conferido no ' + nomeSite(c.site) + '. O rascunho está pronto.', [['Descartar', () => agir('descartar', c.site, null, c.token)], ['Revisar pedido', () => abrirAprovacao(c), 1]]]);
  const semEnvio = s.checks.filter(c => c.approved && !c.sent && !andando(c) && (c.result === 'Envio não confirmado' || agora() - c.approved > 3600)).length;
  if (semEnvio) out.push(['envio', plural(semEnvio, 'pedido aprovado sem envio confirmado', 'pedidos aprovados sem envio confirmado'), 'Você chegou a enviar no site?', [['Conferir', verPedidos('enviados'), 1]]]);
  for (const [h, c] of Object.entries(s.custos)) if (c.travado && s.modos.publicar === 'ligada') out.push(['pt' + h, 'Os pedidos automáticos no ' + nomeSite(h) + ' pararam', 'Dois envios seguidos foram recusados ou um ficou sem confirmação. Veja o motivo na lista.', [['Ver pedidos', verPedidos(semEnvio ? 'enviados' : 'prontos'), 1]]]);
  for (const h of s.busca_travada) out.push(['bt' + h, 'A busca de pedidos no ' + nomeSite(h) + ' parou', 'Três buscas seguidas não chegaram a uma conclusão. Veja o motivo em Conferidos.', [['Ver pedidos', verPedidos('prontos'), 1]]]);
  const g = Object.fromEntries(gruposDeSeed().map(x => [x.k, x]));
  for (const [v, n] of Object.entries(s.volumes)) {
    const e = s.discos[v]?.estado, ver = ['Ver lista', ir('seeds', 'disco' + v)], qtd = plural(n, 'torrent', 'torrents');
    if (s.mao === v) out.push(['v' + v, 'Retomando o disco ' + v, 'Conferindo os arquivos de ' + qtd + '. Pode levar alguns minutos.', [ver]]);
    else if (e === 'voltou') out.push(['v' + v, 'O disco ' + v + ' voltou', qtd + ' podem ser retomados. O app confere os arquivos antes.', [ver, ['Retomar agora', () => agir('retomar', '', null, null, {alvo: v}), 1]]]);
    else if (e === 'preso') out.push(['v' + v, 'O qBittorrent não enxerga o disco ' + v, 'O disco está montado. Reiniciar interrompe todos os torrents por alguns minutos.', [ver, ['Reiniciar e retomar', () => agir('retomar', '', null, null, {alvo: v}), 1]]]);
    else out.push(['v' + v, 'O disco ' + v + ' parece fora do ar', qtd + ' sem arquivo. Confira se ele está ligado e montado.', [[...ver, 1]]]);
  }
  if (s.parados) out.push(['parados', plural(s.parados, 'torrent parado deveria semear', 'torrents parados deveriam semear'), 'Têm H&R pendente ou pedido de reseed, e estão completos.', [s.mao === 'parados' ? ['Ver lista', ir('seeds', 'hrparado')] : ['Retomar agora', () => agir('retomar', '', null, null, {alvo: 'parados'}), 1]]]);
  const prontos = s.reseeds.filter(r => r.arquivos && !r.resultado).length;
  if (s.mao === 'reseed') out.push(['reseeds', 'Conferindo possíveis reseeds', s.conferindo + '. Pode levar vários minutos.', [['Ver lista', ir('seeds', 'reseeds')]]]);
  else if (prontos) out.push(['reseeds', plural(prontos, 'torrent parado pode voltar a semear', 'torrents parados podem voltar a semear'), 'Os arquivos existem. O app confere tudo e semeia só o que der 100%, sem baixar nada.', [['Ver lista', ir('seeds', 'reseeds')], ['Conferir e semear', () => agir('reseed', '', null, null, {alvo: 'todos'}), 1]]]);
  if (semVaga()) out.push(['vaga', plural(semVaga(), 'torrent sem vaga no tracker há mais de um dia', 'torrents sem vaga no tracker há mais de um dia'), 'O site ainda conta conexões antigas.', [['Ver lista', ir('seeds', 'Limite de conexões'), 1]]]);
  if (g.risco) out.push(['risco', plural(g.risco.n, 'aviso de H&R nos sites', 'avisos de H&R nos sites'), 'Confira o que ainda precisa semear.', [['Ver lista', ir('seeds', 'risco'), 1]]]);
  const verTrocas = ['Ver lista', ir('mensagens'), 1];
  for (const [k, t] of TROCAS) { const n = aFazer(k).length; if (n && (k === 'conferir' || s.modos[k] !== 'ligada')) out.push(['tr' + k, plural(n, ...t.conta), t.sub, [verTrocas]]); }
  const fora = (g['Exclusão confirmada']?.n || 0) + (g['Não registrado']?.n || 0);
  if (fora && !s.trocas.some(p => !p.feito)) out.push(['fora', plural(fora, 'torrent não existe mais no tracker', 'torrents não existem mais no tracker'), 'Foram excluídos ou não são mais reconhecidos.', [['Ver lista', ir('seeds', g['Exclusão confirmada'] ? 'Exclusão confirmada' : 'Não registrado'), 1]]]);
  if (g['Arquivo ausente']) out.push(['ausente', plural(g['Arquivo ausente'].n, 'torrent está sem arquivo', 'torrents estão sem arquivo'), 'O qBittorrent não achou os arquivos no disco.', [['Ver lista', ir('seeds', 'Arquivo ausente'), 1]]]);
  const reseed = caixa().filter(m => m.kind === 'Reseed' && !m.match && m.visto > agora() - 7 * 86400).length;
  if (reseed) out.push(['reseed', plural(reseed, 'pedido de reseed recente', 'pedidos de reseed recentes'), 'Não encontrei um seed ativo correspondente.', [['Ver mensagens', ir('mensagens'), 1]]]);
  return out;
}

// ---------- áreas ----------
const item = ([k, t, sub, acoes]) => [k, [t, sub, acoes.map(a => a[0])], () => el('div', {class: 'item'}, el('div', {}, t, el('small', {}, sub)), el('div', {class: 'acoes'}, acoes.map(([n, fn, p]) => botao(n, fn, p))))];

function hoje(ds) {
  const meia = new Date(agora() * 1000).setHours(0, 0, 0, 0) / 1000, ev = s.eventos.filter(e => e.quando >= meia);
  const recentes = ev.length ? ev : s.eventos.slice(0, 5);
  return [
    ['sites', 0, () => el('div', {class: 'sites'}), e => encaixar(e, Object.entries(s.sites).map(([site, d]) => {
      const [cor, texto] = situacao(d);
      return [site, [cor, texto, d.at], () => el('div', {class: 'site'}, el('i', {class: 'e ' + cor}), d.name, el('small', {}, texto || (d.at ? hora(d.at) : 'sem leitura')))];
    }))],
    ...(ds.length ? [titulo('td', 'Para decidir'), lista('decidir', ds.map(item))] : []),
    titulo('tf', ev.length || !recentes.length ? 'Feito sozinho hoje' : 'Feito sozinho, mais recentes'),
    recentes.length ? lista('feito', recentes.map((e, i) => [e.quando + e.texto + i, [e, ev.length], () => el('div', {class: 'item baixo'}, hora(e.quando, ev.length ? 'hora' : 'dia'), el('div', {}, e.texto))]))
      : vazio('nada', 'Nada a registrar hoje. Falhas, novas tentativas e retornos aparecem aqui.'),
  ];
}

function busca(k, rotulo) {
  return el('input', {type: 'search', placeholder: rotulo, 'aria-label': rotulo, value: filtro[k], on: {input: e => { filtro[k] = e.target.value; limite = 50; desenhar(); }}});
}
const contem = (texto, k) => texto.toLocaleLowerCase('pt-BR').includes(filtro[k].trim().toLocaleLowerCase('pt-BR'));
const mais = total => total > limite ? [['mais', total - limite, () => botao('Mostrar mais ' + Math.min(50, total - limite), () => { limite += 50; desenhar(); }, false, {class: 'mais'})]] : [];

function seeds() {
  const todos = gruposDeSeed(), grupos = todos.map(g => ({...g, achados: filtro.seeds ? g.itens.filter(i => contem(i.titulo + ' ' + i.sub, 'seeds')) : g.itens})).filter(g => !filtro.seeds || g.achados.length);
  return [
    ['busca', 0, () => el('div', {class: 'barra'}, busca('seeds', 'Buscar torrent ou site'))],
    ...grupos.map(g => {
      const aberto = abertos.has(g.k), n = filtro.seeds ? g.achados.length : g.n;
      return ['g' + g.k, [n, aberto, g.titulo, g.sub], () => el('section', {class: 'grupo'},
        el('button', {'aria-expanded': String(aberto), on: {click: () => { aberto ? abertos.delete(g.k) : abertos.add(g.k); desenhar(); $('pagina').querySelector(`[data-k="${CSS.escape('g' + g.k)}"]>button`)?.focus(); }}},
          el('i', {class: 'e ' + g.cor}), el('span', {}, el('strong', {}, g.titulo), el('small', {}, g.sub)), el('b', {}, n.toLocaleString('pt-BR'))),
        aberto && el('div', {class: 'lista'})),
      e => aberto && encaixar(e.querySelector('.lista'), [
        ...g.achados.slice(0, limite).map(i => [i.k, i, () => el('div', {class: 'item baixo'}, el('div', {}, i.titulo, el('small', {}, i.sub)), i.hash && el('div', {class: 'acoes'}, botao('Conferir e semear', () => agir('reseed', '', null, null, {alvo: i.hash}), false, {disabled: i.ocupado})))]),
        ...(g.achados.length > limite ? [['mais', g.achados.length, () => el('div', {class: 'item baixo'}, botao('Mostrar mais', () => { limite += 50; desenhar(); }))]] : [])])];
    }),
    ...(grupos.length ? [] : [vazio('nada', filtro.seeds ? 'Nenhum torrent com esse texto.' : 'Nenhum problema encontrado nos torrents.')]),
    ...(s.guard.length ? [['tg', s.guard, () => el('p', {class: 'fraco mais'}, frasesDoGuarda(s.guard[0]))]] : []),
  ];
}

function frasesDoGuarda(l) {
  const m = /Radarr=(\d+), Sonarr=(\d+)/.exec(l);
  return m ? 'O hnr-guard protege ' + plural(Number(m[1]), 'filme', 'filmes') + ' e ' + plural(Number(m[2]), 'série', 'séries') + ' contra troca de arquivo até o H&R ser cumprido.' : l;
}

function faixas(ns) {
  const out = [];
  for (const n of ns) { const u = out.at(-1); if (u && u[1] === n - 1) u[1] = n; else out.push([n, n]); }
  return out.map(([a, b]) => a === b ? a : b === a + 1 ? a + ', ' + b : a + ' a ' + b).join(', ');
}
function capa(x) {
  const letra = () => el('div', {class: 'capa', 'aria-hidden': 'true'}, (x.title[0] || '?').toUpperCase());
  const img = el('img', {class: 'capa', alt: '', loading: 'lazy', width: '40', height: '60', src: '/capa/' + x.app + '/' + x.local});
  img.addEventListener('error', () => img.replaceWith(letra()));
  return img;
}
function escolha(k, rotulo, valores) {
  const lista = [...new Set(valores.filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pt-BR'));
  if (filtro[k] && !lista.includes(filtro[k])) filtro[k] = '';
  return [k, [lista, filtro[k]], () => { const e = el('select', {'aria-label': rotulo, on: {change: ev => { filtro[k] = ev.target.value; limite = 50; desenhar(); }}}, el('option', {value: ''}, rotulo), lista.map(v => el('option', {value: v}, k === 'app' ? (v === 'radarr' ? 'Filmes (Radarr)' : 'Séries (Sonarr)') : v))); e.value = filtro[k]; return e; }];
}

function secaoCustos() {
  return [lista('custos', s.pedidos.map(h => {
    const c = s.custos[h] || {}, sabe = c.limite && c.abertos != null, partes = [];
    if (c.custo) partes.push(pontos(c.custo) + ' por pedido');
    if (c.saldo != null) partes.push('você tem ' + num(c.saldo));
    if (c.at) partes.push(c.abertos == null ? 'não consegui contar seus pedidos abertos' : plural(c.abertos, 'pedido aberto', 'pedidos abertos') + (sabe ? ' de ' + num(c.limite) + ', ' + (c.limite > c.abertos ? (c.limite - c.abertos === 1 ? 'cabe mais 1' : 'cabem mais ' + num(c.limite - c.abertos)) : 'não cabe mais nenhum') : ''));
    return [h, c, () => {
      const e = el('input', {type: 'number', min: '1', max: '999', placeholder: c.meu_limite ? '' : c.limite ? String(c.limite) : '?', value: c.meu_limite ? String(c.meu_limite) : '', 'aria-label': 'Limite de pedidos abertos no ' + nomeSite(h), on: {change: ev => { const n = ev.target.value === '' ? null : Number(ev.target.value); agir('limite', h, null, null, {n}); }}});
      return el('div', {class: 'item'}, el('i', {class: 'e ' + (c.impede ? 'ambar' : '')}), el('div', {}, nomeSite(h),
        partes.length ? el('small', {}, partes.join(' • ')) : null,
        c.impede ? el('small', {}, c.impede + (c.at && !c.custo ? '. Peça por Verificar e use o rascunho.' : '.')) : null,
        !c.impede && c.tipos?.length === 1 ? el('small', {}, 'O teste do formulário só passou para ' + (c.tipos[0] === 'radarr' ? 'filmes. Séries' : 'séries. Filmes') + ' neste site: use Verificar e o rascunho.') : null,
        c.limite_texto ? el('small', {}, 'O site diz: “' + c.limite_texto + '”') : c.at && !c.limite ? el('small', {}, 'O site não informa um limite de pedidos abertos. Se você souber, anote ao lado.') : null,
        c.erro && !c.at ? el('small', {}, 'Última tentativa: ' + c.erro) : null, c.at ? el('small', {}, 'Lido ', hora(c.at)) : null),
      el('div', {class: 'acoes'}, el('label', {class: 'limite'}, 'Limite', e), botao(c.lendo ? 'Lendo…' : 'Ler custo', () => agir('formulario', h), false, {disabled: c.lendo || s.sites[h].busy})));
    }];
  }))];
}

function pedidos() {
  filtro.destino ||= s.pedidos[0];
  // Cada site tem o seu pedido: o que está parado em um não impede o outro.
  const data = s.pending.data || [], porItem = new Map(s.checks.filter(c => c.site === filtro.destino).map(c => [c.item.id, c])), existe = new Set(data.map(x => x.id));
  const enviados = s.checks.filter(c => c.approved), prontos = s.checks.filter(c => !c.approved && !andando(c)).sort((x, y) => livre(y) - livre(x));
  const pendentes = data.filter(x => !porItem.has(x.id) || andando(porItem.get(x.id)));
  const partes = [['verificar', 'Pendências', pendentes.length], ['prontos', 'Conferidos', prontos.length], ['enviados', 'Pedidos feitos', enviados.length]];
  const topo = ['partes', [parte, partes], () => el('div', {class: 'partes'}, partes.map(([k, t, n]) => el('button', {'aria-pressed': String(parte === k), on: {click: () => { parte = k; limite = 50; desenhar(); }}}, t + ' (' + n.toLocaleString('pt-BR') + ')')))];
  if (parte !== 'verificar') {
    const cs = parte === 'prontos' ? prontos : enviados;
    const acoes = c => {
      const f = (acao, id) => () => agir(acao, c.site, id, c.token);
      const custo = s.custos[c.site], pedir = !custo?.impede && sabePedir(custo, c.item) && ['Pedir por ' + pontos(custo?.custo || 0), () => agir('pedir-pronto', c.site, null, c.token, {custo: custo.custo}), 1];
      if (c.result === 'Publicando') return [];
      if (c.result === 'Envio não confirmado') return [['Não está no site', f('cancelar')], ['Está no site', f('enviado'), 1]];
      if (c.approved) return c.sent ? (c.link ? [['Ver no site', () => window.open(c.link, '_blank', 'noopener')]] : []) : [['Cancelar', f('cancelar')], ['Abrir formulário', () => abrirFormulario(c)], ['Já enviei', f('enviado'), 1]];
      if (livre(c)) return [['Descartar', f('descartar')], ...(pedir ? [pedir] : [['Revisar pedido', () => abrirAprovacao(c), 1]])];
      if (c.result === 'Não publicado') return [['Descartar', f('descartar')], ['Conferir de novo', f('reconferir')], ...(pedir ? [pedir] : [])];
      return [['Descartar', f('descartar')], ['Procurar no computador', f('review', c.item.id)], ...(['Inconclusivo', 'Já existe'].includes(c.result) ? [['Tentar de novo', f('reconferir')]] : [])];
    };
    const texto = c => c.result === 'Publicando' ? 'Publicando agora' : c.result === 'Envio não confirmado' ? 'Enviado, mas ' + (c.motivo || 'sem confirmação').replace(/^./, l => l.toLowerCase()) + '. Confira no site' : c.publicado ? 'Pedido por ' + pontos(c.custo) + (existe.has(c.item.id) ? '' : ', e já saiu das pendências') : c.sent ? (existe.has(c.item.id) ? 'Enviado' : 'Enviado, e já saiu das pendências') : c.approved ? 'Aprovado, falta confirmar o envio' : livre(c) ? 'Sem pedido aberto' : c.result === 'Possível duplicata' ? 'Já parece ter pedido' : (c.motivo || 'Não deu para concluir');
    return [topo, cs.length ? lista(parte, cs.slice(0, limite).map(c => [c.token, [c.result, c.approved, c.sent, c.matches, c.motivo, existe.has(c.item.id), s.custos[c.site]?.impede, s.custos[c.site]?.custo], () => el('div', {class: 'item'}, capa(c.item),
      el('div', {}, nomeItem(c.item), el('small', {}, nomeSite(c.site) + ' • ' + texto(c) + ' • ', hora(c.approved || c.at)), (c.matches || []).slice(0, 3).map(m => el('small', {class: 'achado'}, m))),
      el('div', {class: 'acoes'}, acoes(c).map(([n, fn, p]) => botao(n, fn, p))))]))
      : vazio('nada' + parte, parte === 'prontos' ? 'Nada conferido ainda. O app confere alguns por dia.' : 'Nenhum pedido feito ainda.'), ...mais(cs.length)];
  }
  const fora = x => s.checks.filter(c => c.item.id === x.id && c.site !== filtro.destino && (c.approved || andando(c))).map(c => nomeSite(c.site) + ': ' + (c.publicado || c.sent ? 'pedido feito' : c.result === 'Publicando' ? 'publicando' : andando(c) ? 'na fila' : 'falta confirmar'));
  // Duas obras com o mesmo nome e ano ficam iguais na tela: o gênero e o código separam.
  const chave = x => nomeItem(x).toLowerCase(), iguais = new Map(); for (const x of data) iguais.set(chave(x), (iguais.get(chave(x)) || 0) + 1);
  const qual = x => iguais.get(chave(x)) > 1 ? 'Há outra obra com este nome. Esta é ' + [(x.genres || []).slice(0, 3).join(', '), x.tvdb ? 'TVDB ' + x.tvdb : x.tmdb ? 'TMDB ' + x.tmdb : ''].filter(Boolean).join(', ') : '';
  let v = pendentes.filter(x => !filtro.app || x.app === filtro.app);
  const sApp = escolha('app', 'Filmes e séries', pendentes.map(x => x.app)), sCat = escolha('categoria', 'Todas as categorias', v.map(x => x.category));
  v = v.filter(x => !filtro.categoria || x.category === filtro.categoria);
  const sGen = escolha('genero', 'Todos os gêneros', v.flatMap(x => x.genres || []));
  v = v.filter(x => (!filtro.genero || (x.genres || []).includes(filtro.genero)) && contem(x.title + ' ' + (x.original || ''), 'pedidos'));
  const quantos = [filtro.app, filtro.categoria, filtro.genero].filter(Boolean).length;
  const destino = s.custos[filtro.destino] || {}, rotulo = h => nomeSite(h) + (s.custos[h]?.custo ? ', ' + pontos(s.custos[h].custo) : '');
  return [topo, ...secaoCustos(),
    ['barra', s.pedidos.map(rotulo), () => el('div', {class: 'barra'}, busca('pedidos', 'Buscar título'),
      el('button', {id: 'abrir-filtros', on: {click: () => { filtrosAbertos = !filtrosAbertos; desenhar(); }}}), el('div', {class: 'filtros'}),
      el('label', {}, 'Pedir em', el('select', {on: {change: e => { filtro.destino = e.target.value; desenhar(); }}}, s.pedidos.map(h => el('option', {value: h, selected: h === filtro.destino}, rotulo(h)))))),
    e => {
      const b = e.querySelector('#abrir-filtros'); b.textContent = 'Filtrar' + (quantos ? ' (' + quantos + ')' : ''); b.setAttribute('aria-expanded', String(filtrosAbertos));
      const f = e.querySelector('.filtros'); f.classList.toggle('on', filtrosAbertos); encaixar(f, [sApp, sCat, sGen]);
    }],
    v.length ? lista('itens', v.slice(0, limite).map(x => [x.id, [x, porItem.get(x.id)?.result, fora(x), qual(x), filtro.destino, destino.impede, destino.custo, destino.tipos], () => el('div', {class: 'item pedido'}, capa(x),
      el('div', {}, semAno(x.title) + (x.year ? ' (' + x.year + ')' : ''), el('small', {}, x.season ? 'Temporada ' + x.season + ' • ' + (x.episodes.length === 1 ? 'falta o episódio ' : 'faltam os episódios ') + faixas(x.episodes) : x.original !== x.title ? 'Original: ' + x.original : x.category || 'Filme'), qual(x) ? el('small', {}, qual(x)) : null, fora(x).length ? el('small', {}, fora(x).join(' • ')) : null),
      el('div', {class: 'acoes'}, porItem.has(x.id) ? botao(({'Na fila': 'Na fila', Publicando: 'Publicando…'})[porItem.get(x.id).result] || 'Conferindo…', () => {}, false, {disabled: true}) : !destino.impede && sabePedir(destino, x) ? botao('Pedir por ' + pontos(destino.custo), () => agir('pedir', filtro.destino, x.id, null, {custo: destino.custo}), false, {'aria-label': 'Pedir ' + nomeItem(x) + ' no ' + nomeSite(filtro.destino) + ' por ' + pontos(destino.custo)}) : botao('Verificar', () => agir('buscar', filtro.destino, x.id), false, {'aria-label': 'Verificar pedidos de ' + nomeItem(x)})))]))
      : vazio('nada', pendentes.length ? 'Nenhum título com esses filtros.' : 'Nada pendente no Radarr nem no Sonarr.'),
    ...mais(v.length)];
}

function caixaDeEntrada() {
  const todas = caixa(), v = todas.filter(m => contem(m.title + ' ' + nomeSite(m.site) + ' ' + m.kind, 'mensagens'));
  const fim = s.troca_fim, partes = !fim ? [] : fim.erro ? ['Não consegui começar: ' + fim.erro + '.'] : [
    fim.certos ? plural(fim.certos, 'torrent resolvido', 'torrents resolvidos') + '.' : '', fim.ruins ? plural(fim.ruins, 'torrent não deu certo', 'torrents não deram certo') + '. O motivo está em cada um.' : ''].filter(Boolean);
  return [
    ...(s.trocando ? [['tagora', s.trocando_em, () => el('p', {class: 'mais', role: 'status'}, s.trocando_em ? 'Trabalhando agora: ' + s.trocando_em + '. Conferir os arquivos leva alguns minutos.' : 'Olhando os torrents removidos…')]]
      : partes.length ? [['tfim', fim, () => el('p', {class: 'mais', role: 'status'}, partes.join(' '), ' ', hora(fim.at))]] : []),
    ...TROCAS.flatMap(([k, t]) => {
      const ps = aFazer(k), ligada = s.modos[k] === 'ligada';
      if (!ps.length) return [];
      const fazer = alvo => () => { if (k !== 'apagar' || confirm('Apagar ' + (alvo === k ? plural(ps.length, 'torrent incompleto', 'torrents incompletos') : 'este torrent') + ' e os arquivos? Não dá para desfazer.')) agir('troca', '', null, null, {alvo, n: alvo === k ? ps.length : 1}); };
      return [['tt' + k, [ps.length, ligada, s.trocando], () => el('div', {class: 'topo-troca'}, el('h2', {}, t.titulo + ' (' + num(ps.length) + ')'), t.acao && botao(s.trocando ? 'Trabalhando…' : t.acao + ' todos', fazer(k), !ligada, {disabled: s.trocando}))],
        lista('tl' + k, ps.slice(0, limite).map(p => [p.hash, [p, s.trocando], () => el('div', {class: 'item'}, el('div', {}, p.title,
          el('small', {}, nomeSite(p.site) + ' • ' + (k === 'juntar' ? 'aproveita ' + Math.round(p.reuso * 100) + '% de ' + p.novo.nome : p.motivo)),
          p.falha && el('small', {class: 'achado'}, 'Não deu certo ', hora(p.falhou), ': ' + p.falha)),
          el('div', {class: 'acoes'}, t.acao ? botao(p.falha ? 'Tentar de novo' : t.acao, fazer(p.hash), false, {disabled: s.trocando}) : botao('Rever', () => agir('rever-troca', '', null, null, {alvo: p.hash}), false, {disabled: s.trocando})))])), ...(ps.length > limite ? [['tm' + k, ps.length, () => botao('Mostrar mais', () => { limite += 50; desenhar(); }, false, {class: 'mais'})]] : [])];
    }),
    ...(s.trocas.some(p => p.feito) ? [titulo('tfeito', 'Torrents removidos já resolvidos'), lista('tlfeito', s.trocas.filter(p => p.feito).slice(0, 10).map(p => [p.hash, p, () => el('div', {class: 'item baixo'}, el('div', {}, p.title, el('small', {}, nomeSite(p.site) + ' • ' + p.resultado + ' • ', hora(p.feito))))]))] : []),
    ...(s.trocas.length ? [titulo('tcaixa', 'Caixa dos sites')] : []),
    ['barra', 0, () => el('div', {class: 'barra'}, busca('mensagens', 'Buscar mensagem ou site'))],
    v.length ? lista('itens', v.slice(0, limite).map((m, i) => { const nova = m.visto > marcaNovas; return [m.site + m.secao + m.title + i, [m, nova], () => el('div', {class: 'item'}, el('div', {}, m.title,
      el('small', {}, nova && el('span', {class: 'novo'}, 'Nova • '), nomeSite(m.site) + ' • ' + m.kind + (m.kind === 'Reseed' ? (m.match ? ' • provável seed ativo' : ' • sem seed ativo encontrado') : ''), ...(m.visto ? [' • ', hora(m.visto)] : [])), m.feito && el('small', {}, m.feito)))]; }))
      : vazio('nada', todas.length ? 'Nenhuma mensagem com esse texto.' : 'Nenhuma mensagem lida ainda.'),
    ...mais(v.length)];
}

const AUTOMACOES = [
  ['disco', 'Retomar torrents quando um disco volta', 'Confere se é o disco certo e se os arquivos estão completos antes de retomar.'],
  ['reinicio', 'Reiniciar o qBittorrent se ele não enxergar o disco', 'Interrompe todos os torrents por alguns minutos. Só age se a opção acima estiver ligada.'],
  ['parados', 'Retomar torrents parados que devem seed', 'Vale para H&R pendente e pedido de reseed. Inclui os que você parou à mão.'],
  ['busca', 'Conferir títulos em segundo plano', 'Até 4 por dia em cada site. Confirma no Radarr ou no Sonarr que o título não existe e se já há pedido aberto.'],
  ['publicar', 'Pedir sozinho o que não existe', 'Publica pela sua conta, com o custo mostrado em Pedidos. Na dúvida, não publica. Precisa da opção acima ligada.'],
  ['juntar', 'Trocar torrent removido pela versão nova', 'Reaproveita os arquivos iguais e baixa só o que falta. Vale também para episódios que viraram pacote.'],
  ['apagar', 'Apagar torrent removido que não terminou de baixar', 'Apaga o torrent e os arquivos, só se nenhum outro torrent nem a biblioteca usar o que foi baixado.'],
  ['soltar', 'Tirar do qBittorrent o removido completo e sem versão nova', 'Os arquivos ficam. Trocas futuras são do Radarr e do Sonarr.'],
];
function automacoes() {
  return [titulo('ta', 'Automações'), lista('auto', AUTOMACOES.map(([k, t, sub]) => [k, s.modos[k], () => {
    const e = el('select', {'aria-label': t, on: {change: ev => agir('automacao', '', null, null, {nome: k, modo: ev.target.value})}}, [['observar', 'Só observar'], ['ligada', 'Ligada'], ['desligada', 'Desligada']].filter(([v]) => !['busca', 'publicar'].includes(k) || v !== 'observar').map(([v, n]) => el('option', {value: v}, n)));
    e.value = s.modos[k];
    return el('div', {class: 'item'}, el('div', {}, t, el('small', {}, sub)), el('div', {class: 'acoes'}, e));
  }]).concat([['por-dia', s.por_dia, () => {
    const e = el('select', {'aria-label': 'Pedidos automáticos por dia em cada site', on: {change: ev => agir('por-dia', '', null, null, {n: Number(ev.target.value)})}}, [1, 2, 3, 4, 5, 10].map(n => el('option', {value: String(n)}, String(n))));
    e.value = String(s.por_dia);
    return el('div', {class: 'item'}, el('div', {}, 'Pedidos automáticos por dia em cada site', el('small', {}, 'O botão Pedir não entra nesta conta. O limite de cada site vale para os dois.')), el('div', {class: 'acoes'}, e));
  }]])), ['nota-auto', 0, () => el('p', {class: 'fraco mais'}, 'Em “Só observar”, o app anota na tela Hoje o que faria, sem fazer.')]];
}

function secaoAvisos() {
  const a = s.avisos, chave = (k, t, sub) => [k, a[k], () => { const e = el('select', {'aria-label': t, on: {change: ev => agir('avisos', '', null, null, {[k]: ev.target.value === 'sim'})}}, el('option', {value: 'nao'}, 'Desligado'), el('option', {value: 'sim'}, 'Ligado')); e.value = a[k] ? 'sim' : 'nao'; return el('div', {class: 'item'}, el('div', {}, t, el('small', {}, sub)), el('div', {class: 'acoes'}, e)); }];
  return [titulo('tv', 'Avisos no celular'), lista('avisos', [
    chave('avisos', 'Avisar quando algo precisar de você', 'Login expirado, site ou disco fora do ar e H&R parado. Entre 22h e 8h, espera a manhã.'),
    ...(a.avisos ? [chave('resumo', 'Resumo diário às 9h', 'Uma frase com o que está pendente.'),
      ['canal', a.topico, () => el('div', {class: 'item'}, el('div', {}, 'Canal: ', el('code', {}, a.topico), el('small', {}, 'Instale o app ntfy no celular, toque em + e digite este canal. Ele funciona como senha: não compartilhe.')), el('div', {class: 'acoes'}, botao('Copiar', () => recado(copiar(a.topico) ? 'Canal copiado.' : 'Selecione e copie o canal.')), botao('Enviar teste', () => agir('testar-aviso', ''), 1)))]] : [])]),
  ['nota-av', 0, () => el('p', {class: 'fraco mais'}, 'Os avisos passam pelo ntfy.sh, um serviço externo. O texto nunca cita sites, títulos ou torrents.')]];
}

function ajustes() {
  return [titulo('ts', 'Sites'), lista('sites', Object.entries(s.sites).map(([site, d]) => {
    const [cor, texto] = situacao(d), a = d.agenda || {}, precisa = d.status === 'Sem sessão' || a.ajuda === 'login';
    const lido = d.at ? ['Lido ', hora(d.at)] : ['Sem leitura'];
    return [site, [cor, texto, d.at, a, d.busy, d.failed], () => el('div', {class: 'item'}, el('i', {class: 'e ' + cor}),
      el('div', {}, d.name, el('small', {}, ...(texto ? [texto[0].toUpperCase() + texto.slice(1), ' • '] : []), ...lido, ...(a.proxima && !d.busy ? [' • próxima ', hora(a.proxima, 'futuro')] : [])),
        d.failed?.length ? el('small', {}, 'Não consegui ler: ' + d.failed.join(', ')) : null, a.erro ? el('small', {}, 'Último erro: ' + a.erro) : null),
      el('div', {class: 'acoes'}, d.at && botao('Abrir caixa', () => agir('inbox', site), false, {disabled: d.busy}), d.status !== 'Sem sessão' && botao('Ler agora', () => agir('collect', site), false, {disabled: d.busy}), botao('Entrar', () => agir('login', site), precisa, {disabled: d.busy})))];
  })),
  ['nota', 0, () => el('p', {class: 'fraco mais'}, 'Entrar e Abrir caixa abrem uma janela no computador onde o app está instalado. Marque “Lembrar” no login para a sessão durar mais.')], ...automacoes(), ...secaoAvisos()];
}

// ---------- desenho ----------
function desenhar() {
  if (!s) return;
  const ds = decisoes(), novas = caixa().filter(m => m.visto > vistoAte).length;
  const total = gruposDeSeed().filter(g => !['historico', 'hrcorrendo', 'hrparado', 'reseeds'].includes(g.k)).reduce((n, g) => n + g.n, 0);
  const conta = {hoje: ds.length, seeds: total, pedidos: s.checks.filter(livre).length, mensagens: novas, ajustes: 0};
  encaixar($('menu'), AREAS.map(([k, t]) => [k, [area === k, conta[k]], () => el('a', {href: '#' + k, ...(area === k ? {'aria-current': 'page'} : {})}, t, el('span', {}, conta[k] ? conta[k].toLocaleString('pt-BR') : ''))]));

  const avisos = [];
  if (falhou) avisos.push('Sem contato com o painel. Os dados abaixo são da última leitura.');
  else if (s.ciclo && s.agora - s.ciclo > 180) avisos.push('As leituras automáticas pararam há ' + duracao(s.agora - s.ciclo) + '. Reinicie o serviço tracker-watch.');
  if (s.qerror) avisos.push('Não consegui ler o qBittorrent. Mostro a última leitura e tento de novo sozinho.');
  if (s.pending.error) avisos.push('Não consegui atualizar as pendências. Mostro a última leitura e tento de novo sozinho.');
  if (!s.regras) avisos.push('Não encontrei as regras de H&R (trackers.json). Copie trackers.example.json e ajuste. A contagem de seed está desligada.');
  if (s.falhas.length) avisos.push('Sem dados de: ' + s.falhas.join(', ') + '.');
  encaixar($('avisos'), avisos.map(a => [a, a, () => el('p', {}, a)]));

  const proxima = Math.min(...Object.values(s.sites).map(d => d.agenda?.proxima || Infinity));
  const lidoEm = t => t ? ['lido ', hora(t)] : ['ainda sem leitura'];
  const cabeca = {
    hoje: [ds.length ? (ds.length === 1 ? 'Uma coisa precisa de você' : ds.length + ' coisas precisam de você') : 'Tudo em ordem', ['Acervo: ', ...lidoEm(s.pending.at), ...(isFinite(proxima) ? ['. Próxima leitura dos sites ', hora(proxima, 'futuro')] : []), '.']],
    seeds: ['Seeds', ['qBittorrent: ', ...lidoEm(s.qtime), '.']],
    pedidos: ['Pedidos', ['Só entra o que é monitorado, já foi lançado e não está baixando.']],
    mensagens: ['Mensagens', ['Primeira página de cada caixa. Ler aqui não marca nada como lido no site.']],
    ajustes: ['Ajustes', ['Sites, automações e avisos.']],
  }[area];
  if ($('titulo').textContent !== cabeca[0]) $('titulo').textContent = cabeca[0];
  $('sub').replaceChildren(...cabeca[1]);
  $('atualizar').disabled = s.busy; $('atualizar').textContent = s.busy ? 'Atualizando…' : 'Atualizar agora';
  $('atualizar').hidden = area === 'ajustes' || area === 'mensagens';
  encaixar($('pagina'), {hoje: () => hoje(ds), seeds, pedidos, mensagens: caixaDeEntrada, ajustes}[area]());
  if ($('aprovar').open) pintarAprovacao();
  document.querySelectorAll('time[data-t]').forEach(escreverHora);
  document.title = (ds.length ? '(' + ds.length + ') ' : '') + 'Tracker Watch';
}
function navegar() {
  const nova = AREAS.some(([k]) => k === location.hash.slice(1)) ? location.hash.slice(1) : 'hoje', primeira = !area;
  if (nova === area) return;
  area = nova; limite = 50; $('pagina').replaceChildren(); window.scrollTo(0, 0);
  marcarVistas();
  desenhar();
  if (!primeira) $('titulo').focus({preventScroll: true});
}
// Ao abrir Mensagens, o destaque "Nova" vale para esta visita; o número do menu zera.
function marcarVistas() {
  if (area !== 'mensagens' || !s) return;
  marcaNovas = vistoAte;
  vistoAte = Math.max(vistoAte, ...caixa().map(m => m.visto || 0));
  localStorage.setItem('mensagensVistas', vistoAte);
}

// ---------- ações ----------
let sumir;
function recado(t) { $('recado').textContent = t; clearTimeout(sumir); sumir = setTimeout(() => { $('recado').textContent = ''; }, 7000); }
async function agir(action, site, id, token, extra = {}) {
  recado('Conferindo…');
  try {
    const r = await fetch('/action', {method: 'POST', headers: {'X-Review': document.querySelector('meta[name=review]').content, 'Content-Type': 'application/json'}, body: JSON.stringify({action, site, id, token, confirm: action === 'approve', ...extra})});
    const d = await r.json();
    if (!d.ok) throw Error(d.error || 'O painel foi reiniciado. Recarregue a página.');
    const quieto = {buscar: 'Procurando no ' + (s.sites[site]?.name || '') + '. O resultado aparece em Conferidos.', reconferir: 'Conferindo de novo.', descartar: 'Descartado.', enviado: 'Envio anotado.', cancelar: 'Aprovação cancelada.', avisos: 'Ajuste salvo.', 'testar-aviso': 'Teste enviado. Veja o celular.', pedir: 'Conferindo antes de pedir. O resultado aparece em Pedidos feitos ou em Conferidos.', 'pedir-pronto': 'Conferindo de novo antes de pedir.', limite: 'Limite salvo.', 'por-dia': 'Ajuste salvo.', troca: 'Trabalhando nisso. O resultado aparece aqui.', formulario: 'Lendo o custo no ' + (s.sites[site]?.name || '') + '. Leva até dois minutos.', approve: extra.onde ? null : 'Pedido aprovado.'}[action];
    recado(quieto || (action === 'automacao' ? 'Ajuste salvo.' : action === 'reseed' ? 'Conferindo os arquivos. Pode levar vários minutos; o resultado aparece em Seeds.' : action === 'retomar' ? 'Retomando. O resultado aparece em Feito sozinho.' : action === 'refresh' ? 'Atualizando o acervo.' : action === 'collect' ? 'Lendo o ' + nomeSite(site) + '. Leva até dois minutos.' : 'A janela do ' + nomeSite(site) + ' abriu no computador.'));
    await carregar();
    return true;
  } catch (e) { recado(e instanceof TypeError ? 'Sem contato com o painel. Tente de novo.' : e.message); return false; }
}
let emAprovacao, repetir;
const FRESCO = 13 * 60;   // o servidor aceita até 15 minutos
function copiar(texto) {
  // navigator.clipboard só existe em HTTPS; o painel também atende em HTTP na rede de casa.
  if (navigator.clipboard && isSecureContext) { navigator.clipboard.writeText(texto).catch(() => {}); return true; }
  const t = el('textarea', {class: 'fora'}); t.value = texto;
  ($('aprovar').open ? $('aprovar') : document.body).append(t); t.select();
  const ok = document.execCommand('copy'); t.remove();
  return ok;
}
function abrirAprovacao(c) {
  emAprovacao = c.token;
  $('ap-titulo').textContent = 'Pedir no ' + nomeSite(c.site) + '?'; $('ap-texto').textContent = c.draft;
  if (agora() - c.at > FRESCO) agir('reconferir', c.site, null, c.token);
  pintarAprovacao(); $('aprovar').showModal();
  clearInterval(repetir); repetir = setInterval(carregar, 3000);
}
function pintarAprovacao() {
  const c = s.checks.find(x => x.token === emAprovacao);
  if (!c) return;
  const velho = livre(c) && agora() - c.at > FRESCO, espera = andando(c) || velho;
  $('ap-estado').textContent = espera ? 'Conferindo de novo se ninguém pediu. Leva até um minuto.'
    : livre(c) ? 'Conferido agora há pouco, sem pedido aberto. O formulário abre com o rascunho copiado; a recompensa e o envio são com você.'
    : c.result === 'Possível duplicata' ? 'Alguém já parece ter pedido: ' + (c.matches || []).join(' / ') : (c.motivo || 'Não deu para concluir') + '. Tente mais tarde ou procure no computador.';
  $('ap-sim').disabled = $('ap-pc').disabled = !livre(c) || espera;
}
// A aba abre já no clique, senão o navegador bloqueia; se o painel recusar, ela é fechada.
function abrirFormulario(c, antes) {
  const aba = window.open('about:blank', '_blank'), copiou = copiar(c.draft);
  const ir = ok => {
    if (!ok) { aba?.close(); return; }
    if (aba) { aba.opener = null; aba.location.href = s.formularios[c.site]; } else { recado('O navegador bloqueou a nova aba. Use Abrir formulário em Aprovados.'); return; }
    recado(copiou ? 'Rascunho copiado. Cole no formulário do site.' : 'Copie o rascunho em Aprovados e cole no formulário.');
  };
  antes ? antes().then(ir) : ir(true);
}
$('aprovar').addEventListener('close', () => clearInterval(repetir));
$('ap-nao').onclick = () => $('aprovar').close();
$('ap-sim').onclick = () => { const c = s.checks.find(x => x.token === emAprovacao); abrirFormulario(c, () => agir('approve', c.site, null, c.token)); $('aprovar').close(); };
$('ap-pc').onclick = () => { const c = s.checks.find(x => x.token === emAprovacao); $('aprovar').close(); agir('approve', c.site, null, c.token, {onde: 'computador'}); };
$('atualizar').onclick = () => agir('refresh');

async function carregar() {
  try {
    const r = await fetch('/state');
    if (!r.ok) throw Error();
    const primeira = !s;
    s = await r.json(); desvio = s.agora - Date.now() / 1000; falhou = false;
    if (primeira) marcarVistas();
  } catch {
    falhou = true;
    if (!s) { $('titulo').textContent = 'Sem contato com o painel'; $('sub').textContent = 'Tento de novo a cada 12 segundos.'; }
  }
  desenhar();
}
addEventListener('hashchange', navegar);
document.addEventListener('visibilitychange', () => { if (!document.hidden) carregar(); });
navegar();
carregar();
setInterval(() => { if (!document.hidden) carregar(); }, 12000);
