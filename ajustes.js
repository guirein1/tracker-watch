'use strict';
// Telas de configuração. Usa as peças da ui.js, que carrega depois deste arquivo.
let conf, confFalhou = false, confLendo = false, confVersao = 0, aba = 'trackers', editando = '', testes = {}, ocupado = '';
const ABAS = [['trackers', 'Trackers'], ['conexoes', 'Conexões'], ['pastas', 'Pastas e títulos'], ['regras', 'Regras e limites'], ['automacoes', 'Automações'], ['avisos', 'Avisos'], ['relatorio', 'Relatório']];

async function lerConfig() {
  if (confLendo) return;
  confLendo = true;
  try {
    const r = await fetch('/config');
    if (!r.ok) throw Error();
    conf = await r.json(); confFalhou = false; confVersao++;
  } catch { confFalhou = true; }
  confLendo = false;
  desenhar();
}
// Devolve a resposta do painel, ou null depois de mostrar o motivo.
async function pedirAoPainel(action, extra = {}) {
  try {
    const r = await fetch('/action', {method: 'POST', headers: {'X-Review': document.querySelector('meta[name=review]').content, 'Content-Type': 'application/json'}, body: JSON.stringify({action: 'cfg-' + action, ...extra})});
    const d = await r.json();
    if (!d.ok) throw Error(d.error || 'O painel foi reiniciado. Recarregue a página.');
    return d;
  } catch (e) { recado(e instanceof TypeError ? 'Sem contato com o painel. Tente de novo.' : e.message); return null; }
}
async function guardar(action, extra, frase = 'Salvo.') {
  recado('Salvando…');
  const d = await pedirAoPainel(action, extra);
  if (d) { recado(d.frase ? d.frase + ' Salvo.' : frase); await Promise.all([lerConfig(), carregar()]); }
  return d;
}

// ---------- peças de formulário ----------
let contador = 0;
function campo(rotulo, entrada, ajuda) {
  entrada.id ||= 'c' + ++contador;
  const dica = ajuda && el('small', {id: entrada.id + 'a'}, ajuda);
  if (dica) entrada.setAttribute('aria-describedby', dica.id);
  return el('div', {class: 'campo'}, el('label', {for: entrada.id}, rotulo), entrada, dica);
}
const texto = (valor, props = {}) => el('input', {type: 'text', autocomplete: 'off', spellcheck: false, value: valor ?? '', ...props});
const numero = (valor, min, max, props = {}) => el('input', {type: 'number', min: String(min), max: String(max), value: valor == null ? '' : String(valor), ...props});
const lerNumero = e => e.value.trim() === '' ? null : Number(e.value);
const lerLista = e => e.value.split(',').map(x => x.trim()).filter(Boolean);
function selecao(valor, opcoes, props = {}) {
  const e = el('select', props, opcoes.map(([v, t]) => el('option', {value: v}, t)));
  e.value = valor;
  return e;
}
function marca(rotulo, valor, ajuda) {
  const e = el('input', {type: 'checkbox', checked: !!valor}), id = 'c' + ++contador;
  e.id = id;
  const dica = ajuda && el('small', {id: id + 'a'}, ajuda);
  if (dica) e.setAttribute('aria-describedby', dica.id);
  return [e, el('div', {class: 'campo marca'}, e, el('label', {for: id}, rotulo), dica)];
}
// O botão fica travado enquanto o painel responde, para não salvar duas vezes.
function formulario(conteudo, enviar, rotulo, ...outros) {
  const b = el('button', {type: 'submit', class: 'p'}, rotulo);
  return el('form', {class: 'ficha', on: {submit: async e => { e.preventDefault(); b.disabled = true; try { await enviar(); } finally { b.disabled = false; } }}},
    el('div', {class: 'campos'}, conteudo), el('div', {class: 'acoes'}, outros, b));
}
const botaoSimples = (t, fn, props = {}) => botao(t, fn, false, {type: 'button', ...props});

// ---------- trackers ----------
const horas = n => n.toLocaleString('pt-BR') + (n === 1 ? ' hora' : ' horas');
function camposDaRegra(r) {
  const c = {
    min_seed_horas: numero(r.min_seed_horas, 0, 8760, {step: 'any', required: true}), limiar_pct: numero(r.limiar_pct, 0, 100, {step: 'any'}),
    ratio_alternativo: numero(r.ratio_alternativo, 0, 100, {step: 'any'}), upload_proprio_horas: numero(r.upload_proprio_horas, 0, 8760, {step: 'any'}),
  };
  const [sem, semCampo] = marca('Este site não tem H&R', r.sem_hr), [inclui, incluiCampo] = marca('A porcentagem exata já conta', r.inclui_limiar, 'Marque se a regra diz “a partir de”, e não “mais de”.');
  return {
    ler: () => ({...Object.fromEntries(Object.entries(c).map(([k, e]) => [k, lerNumero(e)])), sem_hr: sem.checked, inclui_limiar: inclui.checked}),
    linhas: [campo('Horas de seed exigidas', c.min_seed_horas), campo('Só conta depois de baixar (%)', c.limiar_pct, 'Vazio: conta sempre.'), campo('Ratio que dispensa o tempo', c.ratio_alternativo, 'Vazio: só o tempo vale.'),
      campo('Horas para o que você mesmo enviou', c.upload_proprio_horas, 'Vazio: igual aos outros.'), incluiCampo, semCampo],
  };
}

function fichaTracker(t, ideia = {}) {
  const novo = !t;
  t ||= {nome: ideia.nome || '', endereco: ideia.endereco || '', sistema: ideia.sistema || 'auto', ler: true, pedidos: 'nao', historico: ideia.historico || 'nada', cloudflare: !!ideia.cloudflare, anuncio: [], indexador: '', regra: null};
  const nome = texto(t.nome, {maxlength: '40', required: true}), endereco = texto(t.endereco, {placeholder: 'exemplo.org', required: true, inputmode: 'url'});
  const sistema = selecao(t.sistema, Object.entries(conf.sistemas));
  const pedidos = selecao(t.pedidos, [['nao', 'Não usar'], ['clique', 'Só quando eu clicar em Pedir'], ['sozinho', 'Também sozinho, pelas Automações']]);
  const historico = selecao(t.historico, [['nada', 'Mostrar tudo como pendência'], ['preavisos', 'Pré-avisos são só histórico'], ['tudo', 'Pré-avisos e risco são só histórico']]);
  const anuncio = texto(t.anuncio.join(', '), {placeholder: 'tracker.outro.org'}), indexador = texto(t.indexador, {placeholder: t.nome || 'Igual ao nome'});
  const [ler, lerCampo] = marca('Ler este site de tempos em tempos', t.ler, 'Desmarque para pausar sem perder nada.');
  const [cloud, cloudCampo] = marca('O site mostra a verificação do Cloudflare ao abrir', t.cloudflare, 'O app espera a página terminar. Se pedir um clique seu, só a janela de login resolve.');
  const avisoSistema = el('p', {class: 'nota', role: 'status'});
  const cPedidos = campo('Pedidos', pedidos, 'Sozinho: publica pela sua conta e gasta os seus pontos, até o limite por dia.');
  const cIndexador = campo('Nome no Radarr e no Sonarr', indexador, 'Parte do nome do indexador. É como o app sabe se o site foi incluído na busca.');
  const cHistorico = campo('Listas de seed do site', historico, 'Alguns sites mantêm ali torrents que já não devem nada.');
  const temRegras = !!conf.geral, propria = selecao(t.regra?.propria ? 'sim' : 'nao', [['nao', 'Regra geral' + (temRegras ? ' (' + horas(conf.geral.min_seed_horas ?? 0) + ')' : '')], ['sim', 'Regra própria deste site']]);
  const regra = camposDaRegra(t.regra || {...conf.geral, ...(ideia.horas ? {min_seed_horas: ideia.horas} : {})}), blocoRegra = el('div', {class: 'campos'}, regra.linhas);
  const regraAgora = () => propria.value === 'sim' ? {propria: true, ...regra.ler()} : {propria: false}, regraAntes = JSON.stringify(regraAgora());
  const ajustar = () => {
    const v = sistema.value, le = conf.legiveis.includes(v), pede = conf.com_pedidos.includes(v);
    lerCampo.hidden = cloudCampo.hidden = v === 'outro'; cPedidos.hidden = !pede; cIndexador.hidden = !pede || pedidos.value === 'nao'; cHistorico.hidden = v !== 'unit3d';
    blocoRegra.hidden = propria.value !== 'sim';
    avisoSistema.textContent = v === 'outro' ? conf.sem_leitura : v === 'auto' ? 'Salve e clique em Entrar. Depois do login, o app vê se conhece o sistema do site. Se conhecer, basta isto. Se não, ele acompanha só os torrents, e ler o site exigiria um módulo próprio.'
      : le && novo ? 'Depois de salvar, clique em Entrar e em Testar para confirmar que o app consegue ler o site.' : '';
    avisoSistema.hidden = !avisoSistema.textContent;
  };
  for (const e of [sistema, pedidos, propria]) e.addEventListener('change', ajustar);
  ajustar();
  const salvar = async () => {
    const valores = {nome: nome.value, endereco: endereco.value, sistema: sistema.value, ler: ler.checked, pedidos: conf.com_pedidos.includes(sistema.value) ? pedidos.value : 'nao', historico: historico.value, cloudflare: cloud.checked, anuncio: lerLista(anuncio), indexador: indexador.value};
    recado('Salvando…');
    const d = await pedirAoPainel('tracker', {site: novo ? '' : t.dominio, valores});
    if (!d) return;
    let deuRegra = true;
    if (temRegras && JSON.stringify(regraAgora()) !== regraAntes) deuRegra = await pedirAoPainel('regra', {site: d.site, valores: regraAgora()});
    delete testes[d.site];
    // Se só a regra falhou, o tracker já existe: segue editando o que foi criado, sem criar outro.
    editando = deuRegra ? '' : d.site;
    if (deuRegra) recado(novo ? 'Tracker adicionado.' + (sistema.value === 'outro' ? '' : ' Agora clique em Entrar.') : 'Tracker salvo.');
    await Promise.all([lerConfig(), carregar()]);
  };
  const [apagarLogin, apagarCampo] = marca('Apagar também o login salvo neste app', false), tirar = el('div', {class: 'remover', hidden: true}, el('p', {}, 'O app deixa de ler o ' + t.nome + '. Os torrents, os arquivos e a regra de H&R não são tocados.'), apagarCampo,
    el('div', {class: 'acoes'}, botaoSimples('Voltar', () => { tirar.hidden = true; }), botaoSimples('Remover ' + t.nome, async () => { if (await guardar('remover-tracker', {site: t.dominio, valores: {login: apagarLogin.checked}}, 'Tracker removido.')) { editando = ''; desenhar(); } }, {class: 'perigo'})));
  return el('div', {class: 'editor'}, formulario([campo('Nome', nome), campo('Endereço do site', endereco), campo('Sistema do site', sistema), cPedidos, cIndexador, cHistorico,
    campo('Outros endereços de anúncio', anuncio, 'Só se o tracker usa um domínio diferente do site. Separe com vírgula.'), lerCampo, cloudCampo, avisoSistema,
    temRegras ? campo('H&R', propria, (ideia.horas ? 'O Prowlarr indica ' + horas(ideia.horas) + ' para este site. Confira nas regras do site antes de usar. ' : '') + 'Confira o tempo nas regras do site.') : el('p', {class: 'nota'}, 'Não consegui ler as regras de H&R (trackers.json), então essa parte não aparece aqui.'), temRegras && blocoRegra],
  salvar, novo ? 'Adicionar' : 'Salvar', !novo && botaoSimples('Remover…', () => { tirar.hidden = false; tirar.querySelector('button').focus(); }, {class: 'esquerda'}), botaoSimples('Cancelar', () => { editando = ''; desenhar(); })), !novo && tirar);
}

async function testarTracker(site) {
  ocupado = site; desenhar();
  const d = await pedirAoPainel('testar-tracker', {site});
  ocupado = '';
  if (d) { testes[site] = d.passos; recado(''); }
  desenhar();
}
function resultadoDoTeste(site) {
  return el('div', {class: 'editor', role: 'status'}, testes[site].map(p => el('div', {class: 'passo'}, el('i', {class: 'e ' + (p.ok ? '' : p.ok === null ? 'ambar' : 'verm')}), el('div', {}, el('strong', {}, p.nome), el('small', {}, p.texto + '.')))),
    el('div', {class: 'acoes'}, botaoSimples('Fechar', () => { delete testes[site]; desenhar(); })));
}
let sugerido = {};
function adicionar(ideia) {
  sugerido = ideia; editando = ''; desenhar(); editando = 'novo'; desenhar();
  const e = $('pagina').querySelector('form input'); e?.focus(); e?.scrollIntoView({block: 'center'});
}
function abaTrackers() {
  const linhas = Object.entries(s.sites).flatMap(([site, d]) => {
    const t = conf.trackers.find(x => x.dominio === site);
    if (!t) return [];
    const [cor, estado] = situacao(d), a = d.agenda || {}, le = conf.legiveis.includes(t.sistema), abre = t.sistema !== 'outro';
    const precisa = abre && (d.status === 'Sem sessão' || a.ajuda === 'login'), aberto = editando === site;
    const lido = d.at ? ['lido ', hora(d.at)] : [], regra = t.regra && (t.regra.sem_hr ? 'sem H&R' : 'H&R de ' + horas(t.regra.min_seed_horas ?? 0) + (t.regra.propria ? '' : ', regra geral'));
    const partes = [estado, lido.length && lido, a.proxima && !d.busy && ['próxima ', hora(a.proxima, 'futuro')], regra].filter(Boolean);
    return [[site, [cor, estado, d.at, a, d.busy, d.failed, t, aberto, ocupado, confVersao], () => el('div', {class: 'item'}, el('i', {class: 'e ' + cor}),
      el('div', {}, d.name, el('small', {}, partes.flatMap((p, i) => i ? [' • ', p].flat() : p)),
        d.failed?.length && le ? el('small', {}, 'Não consegui ler: ' + d.failed.join(', ')) : null, a.erro ? el('small', {}, 'Último erro: ' + a.erro) : null),
      el('div', {class: 'acoes'}, le && d.at && botao('Abrir caixa', () => agir('inbox', site), false, {disabled: d.busy || !t.ler}), le && t.ler && d.status !== 'Sem sessão' && botao('Ler agora', () => agir('collect', site), false, {disabled: d.busy}),
        abre && botao('Entrar', () => agir('login', site), precisa, {disabled: d.busy}), botao(ocupado === site ? 'Testando…' : 'Testar', () => testarTracker(site), false, {disabled: !!ocupado, 'aria-label': 'Testar ' + d.name}),
        botao('Editar', () => { editando = aberto ? '' : site; delete testes[site]; desenhar(); }, false, {'aria-expanded': String(aberto), 'aria-label': 'Editar ' + d.name})))],
    ...(aberto ? [['e' + site, confVersao, () => fichaTracker(t)]] : testes[site] ? [['t' + site, testes[site], () => resultadoDoTeste(site)]] : [])];
  });
  return [
    ['topo-tr', editando === 'novo', () => el('div', {class: 'topo-troca'}, el('h2', {}, 'Trackers'), editando !== 'novo' && botao('Adicionar tracker', () => adicionar({}), true))],
    ...(editando === 'novo' ? [['novo', confVersao, () => el('div', {class: 'lista'}, fichaTracker(null, sugerido))]] : []),
    linhas.length ? lista('sites', linhas) : vazio('sem-tr', 'Nenhum tracker ainda. Adicione o primeiro.'),
    ...(conf.sugestoes.length ? [titulo('tsug', 'Sugestões'), lista('sugestoes', conf.sugestoes.map(x => [x.endereco, x, () => el('div', {class: 'item'},
      el('div', {}, x.nome, el('small', {}, x.endereco + (x.sistema === 'unit3d' ? ' • UNIT3D, o app já entende' : ' • o app confere o sistema depois do login'))),
      el('div', {class: 'acoes'}, botao('Adicionar', () => adicionar(x), false, {'aria-label': 'Adicionar ' + x.nome})))]))] : []),
    ['nota', 0, () => el('p', {class: 'fraco mais'}, (s.tela ? 'Entrar e Abrir caixa abrem o site em outra aba deste navegador. Se nada aparecer, libere os pop-ups.' : 'Entrar e Abrir caixa abrem uma janela no computador onde o app está instalado.') + ' Marque “Lembrar” no login para a sessão durar mais.')],
  ];
}

// ---------- conexões ----------
function fichaConexao(app) {
  const c = conf.conexoes[app], q = app === 'qbittorrent', arr = !q;
  const url = texto(c.url, {required: true, inputmode: 'url'}), modo = selecao(c.manual ? 'manual' : 'auto', [...(s.docker ? [] : [['auto', q ? 'Usar o login que está no Radarr' : 'Ler da pasta do ' + c.nome]]), ['manual', q ? 'Digitar usuário e senha' : 'Digitar a chave']]);
  const guardada = c.guardada ? 'Guardada. Preencha só para trocar' : '';
  const chave = el('input', {type: 'password', autocomplete: 'new-password', placeholder: guardada}), usuario = texto(c.usuario), conteiner = texto(c.conteiner);
  const cChave = campo(q ? 'Senha' : 'Chave de API', chave, arr ? 'No ' + c.nome + ': Settings, General, API Key.' : null), cUsuario = campo('Usuário', usuario);
  const ajustar = () => { cChave.hidden = modo.value !== 'manual'; cUsuario.hidden = !q || modo.value !== 'manual'; };
  modo.addEventListener('change', ajustar); ajustar();
  const valores = () => ({url: url.value, manual: modo.value === 'manual', ...(q ? {usuario: usuario.value, senha: chave.value, conteiner: conteiner.value} : {chave: chave.value})});
  const testar = async e => { const b = e.currentTarget; b.disabled = true; recado('Testando…'); const d = await pedirAoPainel('testar-conexao', {app, valores: valores()}); if (d) recado(d.frase); b.disabled = false; };
  return formulario([campo('Endereço', url), campo(q ? 'Login' : 'Chave', modo), cUsuario, cChave, q && !s.docker && campo('Nome do contêiner', conteiner, 'Usado para reiniciar o qBittorrent quando um disco volta.')],
    () => guardar('conexao', {app, valores: valores()}), 'Testar e salvar', botaoSimples('Só testar', testar));
}
function abaConexoes() {
  return [...Object.keys(conf.conexoes).flatMap(a => [titulo('tc' + a, conf.conexoes[a].nome), ['fc' + a, confVersao, () => el('div', {class: 'lista'}, fichaConexao(a))]]),
    titulo('tcp', 'Prowlarr'), ['np', 0, () => el('p', {class: 'vazio'}, 'Não precisa configurar. O app lê os indexadores direto da pasta dele, porque o Prowlarr não entrega as chaves dos sites pela API. Para ver se um site está ligado lá, use Testar em Trackers.')],
    ['nc', 0, () => el('p', {class: 'fraco mais'}, 'Só salva se a conexão funcionar. Chaves e senhas digitadas ficam na pasta de dados do app e não voltam para a tela.')]];
}

// ---------- pastas e títulos ----------
function fichaPastas() {
  const p = conf.pastas, base = texto(p.base, {required: true}), discos = texto(p.discos, {required: true}), categoria = texto(p.categoria, {required: true});
  return formulario([campo('Pasta dos programas', base, 'Onde fica a pasta config, com Radarr, Sonarr, Prowlarr e qBittorrent.'), campo('Onde os discos são montados', discos, 'O app nunca apaga nada fora daqui.'),
    campo('Pasta e categoria dos reaproveitados', categoria, 'Para os torrents trocados pela versão nova. Os que já existem não mudam de lugar.')], () => guardar('pastas', {valores: {base: base.value, discos: discos.value, categoria: categoria.value}}), 'Salvar');
}
function fichaTitulos() {
  const t = conf.titulos, pastas = Object.fromEntries(Object.entries(t.pastas).map(([c, ns]) => [c, texto(ns.join(', '))]));
  const perfis = (conf.perfis || []).map(p => { const [e, linha] = marca(p.nome, t.perfis_original.includes(p.id)); return {id: p.id, e, linha}; });
  const conhecidos = new Set(perfis.map(p => p.id)), original = texto(t.texto_original, {maxlength: '300'}), padrao = texto(t.texto_padrao, {maxlength: '300'});
  return formulario([
    ...Object.entries(pastas).map(([c, e]) => campo('Pastas de ' + c, e, 'Nomes de pasta da biblioteca, separados por vírgula.')),
    el('fieldset', {class: 'campo largo'}, el('legend', {}, 'Perfis do Sonarr com áudio original'), conf.perfis ? perfis.map(p => p.linha) : el('small', {}, 'O Sonarr não respondeu, então não dá para mostrar os nomes. A escolha atual continua valendo.'), conf.perfis && el('small', {}, 'Séries nestes perfis entram em Doramas e usam o texto de áudio original.')),
    campo('Texto do pedido, áudio original', original), campo('Texto do pedido, outros títulos', padrao),
  ], () => guardar('titulos', {valores: {pastas: Object.fromEntries(Object.entries(pastas).map(([c, e]) => [c, lerLista(e)])),
    // Perfis que o Sonarr não mostrou agora são mantidos.
    perfis_original: [...t.perfis_original.filter(i => !conhecidos.has(i)), ...perfis.filter(p => p.e.checked).map(p => p.id)], texto_original: original.value, texto_padrao: padrao.value}}), 'Salvar');
}
const abaPastas = () => [titulo('tp', 'Pastas'), ['fp', confVersao, () => el('div', {class: 'lista'}, fichaPastas())], titulo('tt', 'Categorias e texto dos pedidos'), ['ft', confVersao, () => el('div', {class: 'lista'}, fichaTitulos())]];

// ---------- regras e limites ----------
const LIMITES = {
  leitura_min: ['Ler os sites a cada (minutos)', 'Menos tempo pesa mais nos sites.'], buscas_dia: ['Buscas de pedidos por dia, em cada site', 'Só as que o app faz sozinho.'], busca_intervalo_min: ['Intervalo entre essas buscas (minutos)', ''],
  prontos_max: ['Parar de buscar com tantos pedidos prontos', 'Espera você revisar os que já estão prontos.'], aproveitar_pct: ['Trocar torrent só se aproveitar (%)', 'Abaixo disso, fica para você conferir.'],
  certeza_h: ['Confiar em “não registrado” depois de (horas)', 'Antes disso pode ser falha passageira do tracker.'], disco_torrents: ['Avisar que o disco caiu com tantos torrents sem arquivo', ''],
};
function fichaGeral() {
  const regra = camposDaRegra(conf.geral), margem = numero(conf.geral.margem_horas, 0, 720, {step: 'any', required: true});
  return formulario([campo('Margem de segurança (horas)', margem, 'Somada ao tempo de todos os trackers.'), ...regra.linhas.slice(0, -1)], () => guardar('regra', {site: '', valores: {...regra.ler(), margem_horas: lerNumero(margem)}}), 'Salvar');
}
function fichaLimites() {
  const c = Object.fromEntries(Object.entries(conf.limites).map(([k, l]) => [k, numero(l.valor, l.min, l.max, {required: true})]));
  return formulario(Object.entries(conf.limites).map(([k, l]) => campo(LIMITES[k]?.[0] || k, c[k], [LIMITES[k]?.[1], 'De ' + l.min + ' a ' + l.max + ', padrão ' + l.padrao + '.'].filter(Boolean).join(' '))),
    () => guardar('limites', {valores: Object.fromEntries(Object.entries(c).map(([k, e]) => [k, lerNumero(e)]))}), 'Salvar');
}
const abaRegras = () => [titulo('tg', 'H&R, regra geral'), conf.geral ? ['fg', confVersao, () => el('div', {class: 'lista'}, fichaGeral())] : vazio('sg', 'Não encontrei as regras de H&R (trackers.json).'),
  ['ng', 0, () => el('p', {class: 'fraco mais'}, 'Vale para trackers privados sem regra própria. A regra de cada site fica em Trackers, Editar.')],
  titulo('tl', 'Limites'), ['fl', confVersao, () => el('div', {class: 'lista'}, fichaLimites())]];

// ---------- avisos ----------
function fichaAvisos() {
  const a = conf.avisos, h = [...Array(24).keys()].map(i => [String(i), i + 'h']), servidor = texto(a.servidor, {required: true, inputmode: 'url'});
  const de = selecao(String(a.silencio_de), h), ate = selecao(String(a.silencio_ate), h), resumo = selecao(String(a.resumo_as), h.slice(0, 22)), confirmar = numero(a.confirmar_min, 1, 120, {required: true}), repetir = numero(a.repetir_h, 1, 168, {required: true});
  return formulario([campo('Silêncio a partir das', de), campo('Silêncio até as', ate, 'Com as duas horas iguais, não há silêncio.'), campo('Resumo diário às', resumo), campo('Só avisar se durar (minutos)', confirmar), campo('Repetir o mesmo aviso depois de (horas)', repetir), campo('Servidor do ntfy', servidor, 'Mude só se você tem um servidor próprio. No celular, use o mesmo.')],
    () => guardar('avisos', {valores: {servidor: servidor.value, silencio_de: Number(de.value), silencio_ate: Number(ate.value), resumo_as: Number(resumo.value), confirmar_min: lerNumero(confirmar), repetir_h: lerNumero(repetir)}}), 'Salvar');
}
const abaAvisos = () => [...secaoAvisos(), titulo('tav', 'Horários e servidor'), ['fav', confVersao, () => el('div', {class: 'lista'}, fichaAvisos())]];

// ---------- relatório de problema: nada sai daqui sozinho ----------
let relatorio = '';
async function montarRelatorio() {
  recado('Montando…');
  try { const r = await fetch('/diagnostico'); if (!r.ok) throw Error(); relatorio = await r.text(); recado(''); } catch { recado('Não consegui montar o relatório.'); }
  desenhar();
}
const abaRelatorio = () => [titulo('trel', 'Relatar um problema'),
  ['nrel', 0, () => el('p', {class: 'mais'}, 'O relatório não traz títulos, nomes de tracker, endereços, usuário nem chaves. Nada é enviado sozinho: leia, copie e cole no chamado. O chamado é público e mostra a sua conta do GitHub.')],
  ['brel', 0, () => el('div', {class: 'acoes mais'}, botao('Montar relatório', montarRelatorio, true), botao('Copiar', () => recado(relatorio && copiar(relatorio) ? 'Relatório copiado.' : 'Monte o relatório primeiro.')),
    el('a', {href: 'https://github.com/guirein1/tracker-watch/issues/new/choose', target: '_blank', rel: 'noopener noreferrer'}, 'Abrir um chamado'))],
  ...(relatorio ? [['rel', relatorio, () => el('div', {class: 'lista'}, el('pre', {class: 'relatorio'}, relatorio))]] : [])];

function ajustes() {
  const topo = ['abas', aba, () => el('div', {class: 'partes'}, ABAS.map(([k, t]) => el('button', {'aria-pressed': String(aba === k), on: {click: () => { aba = k; editando = ''; $('pagina').replaceChildren(); lerConfig(); }}}, t)))];
  if (aba === 'automacoes') return [topo, ...automacoes()];
  if (!conf) { if (!confLendo && !confFalhou) lerConfig(); return [topo, vazio('espera', confFalhou ? 'Não consegui abrir a configuração.' : 'Abrindo a configuração…'), ...(confFalhou ? [['dn', 0, () => botao('Tentar de novo', lerConfig, false, {class: 'mais'})]] : [])]; }
  return [topo, ...{trackers: abaTrackers, conexoes: abaConexoes, pastas: abaPastas, regras: abaRegras, avisos: abaAvisos, relatorio: abaRelatorio}[aba]()];
}
