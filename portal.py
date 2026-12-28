"""Perfil de navegação privativo. Nenhuma credencial passa ao servidor HTTP."""
import os
os.environ["WEBKIT_DISABLE_DMABUF_RENDERER"]="1"
os.environ["LIBGL_ALWAYS_SOFTWARE"]="1"
from data import *
import leitura,pedidos
import gi,sys
gi.require_version('Gtk','3.0')
gi.require_version('WebKit2','4.1')
from gi.repository import Gtk,WebKit2 as Web,GLib
domain,action=sys.argv[1:3]
assert domain in sites
T=cfg.tracker(domain);endereco=T['endereco'];base='https://'+endereco
private=HOME/'profiles'/domain
private.mkdir(parents=True,exist_ok=True)
manager=Web.WebsiteDataManager(base_data_directory=str(private/'data'),base_cache_directory=str(private/'cache'))
manager.get_cookie_manager().set_persistent_storage(str(private/'login.sqlite'),Web.CookiePersistentStorage.SQLITE)
ctx=Web.WebContext.new_with_website_data_manager(manager)
ctx.set_sandbox_enabled(os.environ.get('TRACKERWATCH_SANDBOX')!='0')
view=Web.WebView.new_with_context(ctx)
if action in ('buscar','formulario','publicar'):
 # Sem janela na tela, o navegador pode não desenhar quadros, e as páginas que esperam um quadro para mostrar campos ficam paradas.
 view.get_user_content_manager().add_script(Web.UserScript.new('window.requestAnimationFrame=f=>setTimeout(()=>f(performance.now()),16);window.cancelAnimationFrame=clearTimeout',Web.UserContentInjectedFrames.TOP_FRAME,Web.UserScriptInjectionTime.START,None,None))
view.get_settings().set_hardware_acceleration_policy(Web.HardwareAccelerationPolicy.NEVER)
win=Gtk.Window(title='Tracker Watch • '+sites[domain])
if action in ('buscar','formulario','publicar') or action=='collect' and T['sistema']=='asc':win=Gtk.OffscreenWindow()
win.set_default_size(1100,800)
v=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
bar=Gtk.Box(spacing=8);v.pack_start(bar,False,False,6)
label=Gtk.Label();label.set_line_wrap(True);bar.pack_start(label,True,True,6)
v.pack_start(view,True,True,0);win.add(v)
win.connect('destroy',lambda *_:Gtk.main_quit())
def button(title,cb):
 b=Gtk.Button(label=title);b.connect('clicked',lambda *_:cb());bar.pack_end(b,False,False,3);return b
def same(link):
 u=url.urlsplit(link)
 return u.scheme=='https' and u.netloc==endereco
def nav(_,decision,t):
 if t==Web.PolicyDecisionType.NAVIGATION_ACTION and not same(decision.get_navigation_action().get_request().get_uri()):
  link=decision.get_navigation_action().get_request().get_uri()
  if T['cloudflare'] and (link in ('about:blank','about:srcdoc') or link.startswith(('https://challenges.cloudflare.com/','https://hagen.challenges.cloudflare.com/','blob:https://challenges.cloudflare.com/'))):
   return False
  decision.ignore();return True
 return False
view.connect('decide-policy',nav)
def evaluate(script,callback):
 def done(w,res,*args):
  try:
   value=json.loads(w.evaluate_javascript_finish(res).to_string())
  except Exception:value=None
  callback(value if same(w.get_uri() or '') else None)
 if same(view.get_uri() or ''):view.evaluate_javascript('JSON.stringify((()=>{'+script+'})())',-1,'TrackerWatch',None,None,done,None)
 else:callback(None)
def after_load(fn):
 def changed(w,event):
  if event==Web.LoadEvent.FINISHED:
   w.disconnect(tid)
   GLib.timeout_add(4700,lambda:(fn(),False)[1])
 tid=view.connect('load-changed',changed)
def visit(path,fn):
 after_load(fn);view.load_uri(base+path)
sitefile=domain+'.json'
unit=T['sistema']=='unit3d'
asc=T['sistema']=='asc'
def state(status,**kw):
 d=read(sitefile,{})
 d.update(status=status,checked=int(time.time()),**kw);save(sitefile,d)
def auth(cb):
 evaluate("""let links=[...document.links].map(a=>a.pathname);
 let u=links.find(p=>/^\\/users\\/[^/]+\\/(notifications|conversations)$/.test(p));
 let logged=!!u||links.some(x=>['/mailbox','/mensagens','/logout'].includes(x))||!!document.querySelector('form[action$="/logout"]')
 let senha=!!document.querySelector('input[type=password]');
 let sistema=u?'unit3d':links.includes('/mensagens')?'asc':links.includes('/mailbox')?'caixa':'';
 return {logged:logged&&!senha,senha,sistema,prefix:u?u.split('/').slice(0,3).join('/'):''}""",cb)
def login():
 def checked(d):
  if d and d['logged']:
   state('Conectado',prefix=d['prefix'],sistema=d['sistema']);win.destroy()
  else:label.set_text('Não consegui confirmar a sessão. Volte à página inicial após entrar.')
 label.set_text('Entre no site, marque Lembrar se disponível e clique em Confirmar sessão.')
 def failed(*args):
  label.set_text('Falha ao carregar '+domain+'. Use Recarregar para tentar de novo.')
  return False
 view.connect('load-failed',failed)
 view.connect('web-process-terminated',failed)
 button('Recarregar',lambda:view.load_uri(base+'/'))
 button('Confirmar sessão',lambda:auth(checked));win.show_all();view.load_uri(base+'/')
def collect():
 if asc:win.show_all()
 d=read(sitefile,{})
 def auth_done(result):
  if not result or not result['logged']:
   # Sem formulário de senha não dá para afirmar que a sessão expirou: pode ser só lentidão.
   state(leitura.PRECISA_LOGIN if result and result.get('senha') else 'O site não respondeu');Gtk.main_quit();return
  p=result['prefix'] or d.get('prefix')
  if unit and not p:state('Perfil indisponível');Gtk.main_quit();return
  jobs=[('Mensagens',p+'/conversations'),('Notificações',p+'/notifications?perPage=50'),('Pré-avisos',p+'/torrents?prewarn=include&perPage=100'),('Risco',p+'/torrents?unsatisfied=include&active=exclude&perPage=100')] if unit else ([('Mensagens','/mensagens'),('Notificações','/mensagens'),('H&R','/atividade?aba=hit-and-run')] if asc else [('Mensagens','/mailbox'),('H&R','/hnr')])
  if T['historico']=='tudo':
   jobs=[(typ if typ not in ('Pré-avisos','Risco') else 'Histórico de seed',path) for typ,path in jobs]
  if T['historico']=='preavisos':
   jobs=[('Histórico de pré-avisos' if typ=='Pré-avisos' else typ,path) for typ,path in jobs]
  messages=[];fail=[]
  def step():
   if not jobs:
    state('Consulta parcial' if fail else 'Conectado',messages=leitura.juntar(d.get('messages',[]),messages,fail,int(time.time())),failed=fail,at=int(time.time()));Gtk.main_quit();return
   typ,path=jobs.pop(0)
   def extract():
    if url.urlsplit(view.get_uri() or '').path.rstrip('/')!=path.split('?')[0].rstrip('/'):receive(None);return
    if asc and typ=='Notificações':
     def menu(opened):
      if not opened:receive(None);return
      GLib.timeout_add(2400,lambda:(evaluate("""let rows=[...document.querySelectorAll('[role=menu] [role=menuitem]')].map(i=>(i.innerText.trim()||i.textContent.trim())).filter(x=>x&&!/^(Marcar como lidas|Ver todas|Preferências|Ativar notificações)/i.test(x));return rows.length?rows:null""",receive),False)[1])
     evaluate("""let b=[...document.querySelectorAll('button[aria-label]')].find(i=>/notifica/i.test(i.getAttribute('aria-label')));if(!b)return false;if(b.getAttribute('aria-haspopup')==='menu'){b.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0,pointerType:'mouse'}))}else b.click();return true""",menu);return
    evaluate("""let body=[...document.querySelectorAll('main,article,table,p,[role=main]')].map(e=>e.textContent).join(' ');
    if(document.querySelector('input[type=password]')||/just a moment|checking your browser/i.test(body))return null;
    let rows=[...document.querySelectorAll('tbody tr,[aria-label="Messages"] article,main a[href*="/mensagens/"]:not([href*="nova"])')];
    if(location.pathname.startsWith('/atividade'))rows=[...document.querySelectorAll('main a[href*="/torrent"]')];
    let items=rows.map(el=>(el.innerText.trim()||el.textContent.trim()).replace(/\\s+/g,' ').slice(0,650)).filter(Boolean).slice(0,100);
    if(!items.length&&document.querySelector('table thead,table th')&&location.pathname.endsWith('/torrents'))return [];if(!items.length&&!/no messages|no hnr|nenhuma conversa|no results|nenhum resultado|sem registros|no records|nothing to show|nenhuma notifica/i.test(body))return null;
    return items.filter(t=>!/^no hnr entries found|^no messages in this folder/i.test(t))""",receive)
   def receive(rows):
    if rows is None:fail.append(typ)
    else:
     for title in rows:
      kind='Reseed' if re.search('re-?seed|resseme',title,re.I) else 'Exclusão' if re.search('excluíd|deletad|removid|deleted',title,re.I) else typ
      messages.append(dict(kind=kind,title=title,site=domain,secao=typ))
    step()
   visit(path,extract)
  step()
 visit('/',lambda:GLib.timeout_add(12000,lambda:(auth(auth_done),False)[1]) if T['cloudflare'] else auth(auth_done))
# Só links de pedidos contam como linha: "Adicionar pedido" e o aviso de lista vazia não são pedidos.
JS_LISTA="""let text=document.body.innerText,l=new Map();
   for(const a of document.querySelectorAll('a[href*="/pedidos/"],a[href*="/requests/"]')){
    if(!/^\\/(pedidos|requests)\\/[^/]*\\d[^/]*\\/?$/.test(a.pathname)||a.closest('header,nav'))continue;
    let t=((a.closest('tr')||a).innerText||'').trim();if(t.length>(l.get(a.pathname)||'').length||!l.has(a.pathname))l.set(a.pathname,t)}
   if(document.querySelector('input[type=password]')||!/requests|pedidos|solicitaç/i.test(text))return null;
   return {queries:[...document.querySelectorAll('input[type=text],input[type=search],input:not([type])')].filter(i=>i.offsetWidth>0).map(i=>i.value).filter(Boolean),empty:/no results?\\b|(?:n[ãa]o h[áa]|sem|nenhum) resultados?|no records|nenhum pedido|no requests found|não foram encontrados|nada encontrado|nothing to show|nenhum[^.\\n]{0,40}encontrad/i.test(text),rows:[...l.values()].map(t=>t.replace(/\\s+/g,' ').slice(0,300)).slice(0,150)}"""
JS_CAMPO="""let field=[...document.querySelectorAll('main input[type=search],main input[type=text],input[wire\\\\:model],input[placeholder]')].find(el=>el.offsetWidth&&/title|título|nome|name|pedido|request/i.test([el.placeholder,el.name,el.id,...Array.from(el.attributes).filter(a=>a.name.startsWith('wire:model')).map(a=>a.value)].join(' '))&&!el.closest('header,nav'));
   if(!field)return false;Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,TERM);field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));return true"""
# No Amigos Share a busca da lista é um formulário: só o texto digitado não filtra.
CAMPO_ASC=JS_CAMPO.replace('return true','if(field.form)field.form.requestSubmit();return true')
def buscar():
 """Procura o item na lista de pedidos sem mostrar janela. Só lê: não abre formulário nem envia nada."""
 f='check-'+sys.argv[3]+'.json';d=read(f,{});x=d['item'];falta=pedidos.termos(x)
 assert d['site']==domain
 path='/pedidos' if asc else '/requests'
 visto={}
 def fim(result,matches=(),motivo=''):
  # Sem conclusão, guarda o que a página mostrava, para dar para corrigir. Só títulos de pedidos e o campo de busca.
  if result==pedidos.INCERTO:save('leitura-'+domain+'.json',dict(at=int(time.time()),motivo=motivo,rota=url.urlsplit(view.get_uri() or '').path,**visto))
  d.update(result=result,matches=list(matches),motivo=motivo,at=int(time.time()));save(f,d);Gtk.main_quit()
 def entrou(r):
  if not r or not r['logged']:fim(pedidos.INCERTO,motivo='A sessão expirou' if r and r.get('senha') else 'O site não respondeu');return
  procurar()
 def procurar():
  # Recarrega a cada termo: a lista cheia antes do filtro prova que o "vazio" é resposta à busca.
  visit(path,preencher)
 def preencher():
  if url.urlsplit(view.get_uri() or '').path.rstrip('/')!=path:fim(pedidos.INCERTO,motivo='A lista de pedidos não abriu');return
  evaluate(JS_LISTA,digitar)
 def digitar(dados):
  visto.clear();visto.update(termo=falta[0],antes=len(dados['rows']) if dados else 0,leituras=[])
  evaluate((CAMPO_ASC if asc else JS_CAMPO).replace('TERM',json.dumps(falta[0])),lambda ok:depois(1) if ok else fim(pedidos.INCERTO,motivo='Não achei o campo de busca'))
 def depois(n):
  GLib.timeout_add(6000,lambda:(evaluate(JS_LISTA,lambda dados:ler(dados,n)),False)[1])
 def ler(dados,n):
  if dados:
   anterior=visto['leituras'][-1] if visto['leituras'] else None
   dados.update(antes=visto['antes'],estavel=bool(anterior) and anterior['rows']==dados['rows'][:20])
  visto['leituras'].append(dados and dict(dados,rows=dados['rows'][:20]))
  r,iguais=pedidos.julgar(x,falta[0],dados)
  if r==pedidos.INCERTO:
   depois(n+1) if n<4 else fim(r,motivo=pedidos.por_que_incerto(falta[0],dados))
  elif r==pedidos.DUPLICATA:fim(r,iguais)
  else:
   falta.pop(0)
   procurar() if falta else fim(r)
 win.show_all();visit('/',lambda:GLib.timeout_add(12000,lambda:(auth(entrou),False)[1]) if T['cloudflare'] else auth(entrou))
JS_FORMULARIO="""if(document.querySelector('input[type=password]'))return null;
 let rotulo=e=>((e.labels&&e.labels[0]||e.closest('p,div,label')||{}).innerText||'').trim().replace(/\\s+/g,' ').slice(0,120);
 let atributos=e=>Object.fromEntries([...e.attributes].filter(a=>/^(wire:|x-model|name$|id$|type$|required$|min$|max$|step$|maxlength$|placeholder$|role$)/.test(a.name)).map(a=>[a.name,a.value.slice(0,120)]));
 let campos=[...document.querySelectorAll('main input,main select,main textarea,main [role=combobox],form input,form select,form textarea')];
 campos=[...new Set(campos)].filter(e=>e.type!=='hidden');
 return {titulo:document.title,rota:location.pathname,
  campos:campos.map(e=>({tag:e.tagName.toLowerCase(),rotulo:rotulo(e),visivel:e.offsetWidth>0,...atributos(e),opcoes:e.tagName==='SELECT'?[...e.options].slice(0,80).map(o=>[o.value,o.text.trim()]):undefined})),
  botoes:[...document.querySelectorAll('main button,main input[type=submit],main a[href*="create"],main a[href*="nov"],main a[href*="criar"]')].slice(0,40).map(b=>({texto:(b.innerText||b.value||'').trim().slice(0,60),tipo:b.type||'',destino:b.tagName==='A'?b.pathname:''})),
  avisos:[...document.querySelectorAll('main .alert,main .panel__body p,main form p,main aside')].map(p=>p.innerText.trim().slice(0,400)).filter(Boolean).slice(0,15)}"""
JS_CUSTO="""let f=[...document.querySelectorAll('form')].find(f=>f.querySelector('[name=bounty]')&&f.querySelector('[name=category_id]'));
 let b=f&&f.querySelector('input[name=bounty]:not([type=hidden])'),custo=null;
 if(b){let min=Number(b.min||1)||1,re=null;try{re=b.pattern?new RegExp('^(?:'+b.pattern+')$'):null}catch(e){}
  if(re){for(let n=min;n<=100000;n++)if(re.test(String(n))){custo=n;break}}else if(b.min)custo=min;else custo=Number(b.value)||null}
 let p=document.querySelector('.ratio-bar__points,[class*="ratio-bar"] a[href*="/earnings"],nav a[href*="/earnings"],a[href$="/bonus"]');
 let bruto=p?(p.innerText||p.textContent).trim().replace(/[.,]\\d{1,2}$/,'').replace(/[^0-9]/g,''):'';
 return {custo,saldo:bruto?Number(bruto):null,publica:!!(b&&f.querySelector('[name=name]')&&f.querySelector('textarea[name=description],[name=description]')),
  captcha:!!(f&&f.querySelector('.cf-turnstile,.h-captcha,.g-recaptcha,iframe[src*="captcha"],iframe[src*="challenges.cloudflare"]')),texto:(document.querySelector('main')||document.body).innerText.slice(0,20000)}"""
MEUS='/requests?myRequests=true&unfilled=true&claimed=true&pending=true&perPage=100&sortField=created_at&sortDirection=desc'
# O filtro "meus pedidos" precisa estar marcado na página; sem isso a contagem seria a do site inteiro.
JS_MEUS="""let m=[...document.querySelectorAll('input[type=checkbox]')].find(i=>[...i.attributes].some(a=>a.name.startsWith('wire:model')&&a.value==='myRequests'));
 if(!m||!m.checked)return null;
 let l=[...document.querySelectorAll('tbody tr')].map(r=>({a:r.querySelector('a[href*="/requests/"]'),t:r.innerText})).filter(r=>r.a);
 if(!l.length&&!/no results?\\b|(?:n[ãa]o h[áa]|sem|nenhum) resultados?|no records|nenhum pedido|no requests found|não foram encontrados|nada encontrado|nothing to show|nenhum[^.\\n]{0,40}encontrad/i.test(document.body.innerText))return null;
 return l.map(r=>({link:r.a.pathname,nome:r.a.innerText.trim(),texto:r.t.slice(0,300)}))"""
# Amigos Share: o formulário muda conforme a categoria e a obra. Aqui só se escolhe para ver os campos; nada é enviado.
JS_ASC_CATEGORIA="""let c=document.querySelector('select[name=category_id]');if(!c)return false;
 Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(c,'VALOR');c.dispatchEvent(new Event('input',{bubbles:true}));c.dispatchEvent(new Event('change',{bubbles:true}));return true"""
JS_ASC_FORM="""const D=DADOS;let f=(document.querySelector('select[name=category_id]')||{}).form;
 const q=s=>f&&f.querySelector(s);if(!f||!q('[name=description]'))return {erro:'Não reconheço o formulário deste site'};
 // Depois de escolher uma série, cada temporada marcada tem a sua recompensa.
 const temporadas=()=>[...f.querySelectorAll('li')].map(li=>({b:li.querySelector('[role=checkbox]'),n:Number((li.innerText.match(/^\\s*Temporada (\\d+)\\b/)||[])[1]),t:li.innerText.trim()})).filter(t=>t.b&&t.n>=0);
 const premio=()=>{if(D.filme)return q('[name=bounty]');let l=[...f.querySelectorAll('input')].filter(e=>e.offsetWidth&&!/max_size/.test(e.name+e.id)&&(e.type==='number'||/bount|recompensa|coins/i.test(e.name+' '+e.id+' '+(e.getAttribute('aria-label')||''))));return l.length===1?l[0]:null};
 const por=(e,v)=>{let p=e.tagName==='TEXTAREA'?HTMLTextAreaElement:HTMLInputElement;Object.getOwnPropertyDescriptor(p.prototype,'value').set.call(e,v);e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))};
"""
JS_ASC_OBRA=JS_ASC_FORM+"if(!q('#work'))return {erro:'O campo da obra não apareceu'};q('#work').focus();por(q('#work'),D.obra);return {ok:1}"
# Cada resultado traz uma linha "2008 · Drama · ... · 7 versões no site". Obra que o site ainda não tem vem do TMDB, numa linha com o link e o botão "Escolher"; às vezes só depois de "Buscar no TMDB".
JS_ASC_ESCOLHER=JS_ASC_FORM+"""let w=q('#work');if(!w)return {erro:'O campo da obra sumiu antes da escolha'};
 const n=s=>(s||'').normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g,''),anoDe=e=>Number((e.innerText.match(/(?:^|[\\s(])((?:19|20)\\d\\d)(?=[\\s)·,]|$)/m)||[])[1]);
 // Linha do TMDB: o link já traz o código da obra, então não precisa comparar nome nem ano.
 let doTmdb=[...f.querySelectorAll('button')].filter(b=>b.offsetWidth&&!b.disabled&&/^escolher$/i.test(b.innerText.trim())).map(b=>{let e=b,a=[];while(e.parentElement&&e!==f&&!(a=[...e.querySelectorAll('a[href*="themoviedb.org/"]')]).length)e=e.parentElement;
  let c=a.length===1&&a[0].href.match(/\\/(tv|movie)\\/(\\d+)/);return {b,e,tipo:c&&c[1],id:c&&c[2]}}).filter(r=>r.tipo===(D.filme?'movie':'tv'));
 let certa=doTmdb.filter(r=>D.tmdb?r.id===String(D.tmdb):!D.por_nome&&doTmdb.length===1&&Math.abs(anoDe(r.e)-D.ano)<=1);
 let l=[...f.querySelectorAll('button,a,[role=button],[role=option],[role=radio],label,li')].filter(e=>e.offsetWidth&&e.innerText.length<400&&!/tmdb|trocar obra|criar/i.test(e.innerText)&&e.innerText.trim()&&anoDe(e)&&!e.contains(w));
 l=l.filter(e=>!l.some(o=>o!==e&&e.contains(o)));
 // Pelo código, basta o ano. Pelo nome, o ano tem de ser o mesmo; o título desempata, porque o site traduz alguns. O código da obra é conferido de novo depois.
 let bons=l.filter(e=>!D.ano||Math.abs(anoDe(e)-D.ano)<=(D.por_nome?0:1));
 if(D.por_nome){let mesmo=bons.filter(e=>D.nomes.includes(n(e.innerText.trim().split('\\n')[0].replace(/\\s*\\((19|20)\\d\\d\\)\\s*$/,''))));if(mesmo.length)bons=mesmo}
 let caixa=w;for(let i=0;i<4&&caixa.parentElement&&caixa.parentElement!==f;i++)caixa=caixa.parentElement;
 let html=caixa.outerHTML.replace(/ class="[^"]*"/g,'').slice(0,5000);
 if(bons.length!==1&&certa.length===1){let t=certa[0].e.innerText;html=certa[0].e.outerHTML.slice(0,1500);certa[0].b.click();return {ok:1,html,texto:t.slice(0,300),do_tmdb:1}}
 if(bons.length!==1){let b=[...f.querySelectorAll('button')].find(b=>b.offsetWidth&&!b.disabled&&/buscar no tmdb/i.test(b.innerText));if(b&&!D.tentou){b.click();return {tmdb:1,html}}
  return {nao:1,quantas:l.length+doTmdb.length,html}}
 let t=bons[0].innerText,v=t.match(/(\\d+) vers(?:ão|ões) no site/i);
 if(D.nova&&!D.ensaio&&v&&Number(v[1]))return {existe:Number(v[1])};
 html=bons[0].outerHTML.slice(0,1500);bons[0].click();return {ok:1,html,texto:t.slice(0,300)}"""
JS_ASC_TEMPORADA=JS_ASC_FORM+"""if(D.filme)return {ok:1};
 let l=temporadas();if(!l.length&&!D.ultima)return {calma:1};
 let t=l.filter(t=>t.n===D.temporada);if(t.length!==1)return {erro:'A temporada '+D.temporada+' não aparece nesta obra do site',vistas:l.map(t=>t.t).slice(0,40)};
 if(t[0].b.disabled)return {erro:'O site não deixa pedir a temporada '+D.temporada,vistas:[t[0].t]};
 if(t[0].b.getAttribute('aria-checked')!=='true')t[0].b.click();return {ok:1,vistas:l.map(t=>t.t).slice(0,40)}"""
JS_ASC_PREENCHER=JS_ASC_FORM+"let p=premio();if(!p)return {erro:'Não achei o campo da recompensa'};por(q('[name=description]'),D.texto);por(p,String(D.custo));return {ok:1}"
JS_ASC_CONFERIR=JS_ASC_FORM+"""if(q('.cf-turnstile,.h-captcha,.g-recaptcha,iframe[src*="captcha"],iframe[src*="challenges.cloudflare"]'))return {erro:'O formulário tem verificação humana'};
 let titulo=(q('[name=title]')||q('[name=work_name]')||{}).value||'',codigo=q('[name=work_code]'),p=premio();
 if(!titulo.trim()||codigo&&!codigo.value)return {erro:'A obra não ficou selecionada'};
 // A obra escolhida tem de ser a mesma do Radarr ou do Sonarr.
 if(codigo){let c=codigo.value,tt=(c.match(/tt\\d+/)||[])[0],num=(c.match(/\\d+/)||[])[0],certo=tt?(D.imdb?tt===D.imdb:null):D.tmdb?num===String(D.tmdb):null;
  if(certo===false||certo===null&&D.por_nome)return {erro:'O site escolheu outra obra',codigo:c}}
 else if(D.por_nome)return {erro:'Não consegui confirmar a obra escolhida'};
 if(!D.filme){let m=temporadas().filter(t=>t.b.getAttribute('aria-checked')==='true');if(m.length!==1||m[0].n!==D.temporada)return {erro:'A temporada não ficou marcada'};
  let total=f.innerText.match(/(\\d+) pedidos?\\s*·\\s*([\\d.]+)\\s*no total/i);if(!total||total[1]!=='1'||Number(total[2].replace(/\\./g,''))!==D.custo)return {erro:'O total do site não bate com um pedido de '+D.custo+' coins',total:total&&total[0]}}
 let ruim=[...f.elements].filter(e=>e.willValidate&&!e.checkValidity()).map(e=>((e.labels&&e.labels[0]||{}).innerText||e.name).trim());
 if(ruim.length)return {erro:'O site pede campos que não sei preencher: '+ruim.slice(0,4).join(', ')};
 if(!p||p.value!==String(D.custo)||q('[name=description]').value!==D.texto||q('[name=category_id]').value!==D.categoria)return {erro:'O formulário não aceitou os dados'};
 let b=[...f.querySelectorAll('button')].filter(b=>b.type==='submit'&&/^criar( 1)? pedido$/i.test(b.innerText.trim()));if(b.length!==1||b[0].disabled)return {erro:'Não identifiquei o botão de envio'};
"""
JS_ASC_PRONTO=JS_ASC_CONFERIR+"return {ok:1,titulo}"
JS_ASC_ENVIAR=JS_ASC_CONFERIR+"setTimeout(()=>f.requestSubmit(b[0]),50);return {ok:1,titulo}"
JS_ASC_SALDO="""let m=(document.querySelector('main')||document.body).innerText.match(/saldo agora \\(([\\d.]+)(?:,\\d+)? coins/i);return m?Number(m[1].replace(/\\./g,'')):null"""
JS_ASC_MEUS="""let b=[...document.querySelectorAll('main button')].find(b=>/^que pedi$/i.test(b.innerText.trim()));if(!b)return false;b.click();return true"""
JS_ASC_CONTAR="""let b=[...document.querySelectorAll('main button')].find(b=>/^que pedi$/i.test(b.innerText.trim()));
 if(!b||!(b.getAttribute('aria-pressed')==='true'||b.getAttribute('aria-checked')==='true'||b.dataset.state==='on'))return null;
 if([...document.querySelectorAll('main button')].some(b=>b.innerText.trim()==='2'))return null;
 let l=new Map([...document.querySelectorAll('main a[href*="/pedidos/"]')].filter(a=>/\\/pedidos\\/[^/]*\\d/.test(a.pathname)).map(a=>[a.pathname,a.innerText]));
 if(!l.size&&!/nenhum/i.test(document.querySelector('main').innerText))return null;
 return [...l].map(([link,nome])=>({link,nome}))"""
# O que o formulário mostra depois do ensaio, para corrigir se algo não funcionar. Só nomes de campos e valores de teste.
JS_FOTO="""return {rota:location.pathname,campos:[...document.querySelectorAll('main input,main select,main textarea,form[action*="requests"] input,form[action*="requests"] select')].filter(e=>e.name!=='_token').slice(0,120).map(e=>[e.name||e.id,e.type,e.offsetWidth>0,e.required,String(e.value).slice(0,40)])}"""
JS_ASC_TRECHO="""let f=(document.querySelector('select[name=category_id]')||{}).form;if(!f)return '';let c=f.cloneNode(true);c.querySelectorAll('select[name=category_id],svg').forEach(e=>e.remove());return c.outerHTML.replace(/ class="[^"]*"/g,'').slice(0,9000)"""
def espera(ms,fn):GLib.timeout_add(ms,lambda:(fn(),False)[1])
def meus_asc(cb):
 visit('/pedidos',lambda:evaluate(JS_ASC_MEUS,lambda ok:espera(4000,lambda:evaluate(JS_ASC_CONTAR,cb)) if ok else cb(None)))
def montar_asc(dados,cb,vistos=None):
 """Abre o formulário, escolhe a obra e preenche. Não envia. cb recebe {ok}, {erro} ou {existe}."""
 rodar=lambda js,f:evaluate(js.replace('DADOS',json.dumps(dados),1),f)
 def ou_erro(fn,ms):
  def r(x):
   if vistos is not None and x:vistos.append(x)
   if not x or x.get('erro'):falhou(x or dict(erro='Não consegui preencher o formulário'));return
   if x.get('existe'):cb(x);return
   if x.get('calma'):
    # As temporadas de uma obra vinda do TMDB podem demorar a chegar.
    dados['esperas']=dados.get('esperas',0)+1;dados['ultima']=dados['esperas']>=5;espera(2500,temporada);return
   if x.get('tmdb'):dados['tentou']=True;espera(9000,lambda:rodar(JS_ASC_ESCOLHER,ou_erro(fn,ms)));return
   if x.get('nao'):proxima_obra(x);return
   espera(ms,fn)
  return r
 def falhou(x):
  # Guarda o formulário como ficou, para corrigir a partir do que o site mostrou.
  if x.get('html'):cb(x)
  else:evaluate(JS_ASC_TRECHO,lambda h:cb(dict(x,html=h or '')))
 def categoria(ok):
  if not ok:cb(dict(erro='O formulário de pedido não abriu'));return
  espera(2500,proxima_obra)
 # Do mais exato ao menos exato: código do IMDb, link do TMDB, nome.
 obras=[(o,False) for o in (dados['imdb'],f"https://www.themoviedb.org/{'movie' if dados['filme'] else 'tv'}/{dados['tmdb']}" if dados['tmdb'] else '') if o]+[(n,True) for n in dados.get('titulos',[])[:1]]
 def proxima_obra(x=None):
  if not obras:cb(dict(erro='O site não achou esta obra no cadastro dele nem no TMDB. Dá para pedir à mão, em "Não está no TMDB"',html=(x or {}).get('html','')));return
  dados['obra'],dados['por_nome']=obras.pop(0);dados['tentou']=False
  rodar(JS_ASC_OBRA,ou_erro(escolher,6000))
 escolher=lambda:rodar(JS_ASC_ESCOLHER,ou_erro(temporada,2500))
 temporada=lambda:rodar(JS_ASC_TEMPORADA,ou_erro(preencher,1500))
 preencher=lambda:rodar(JS_ASC_PREENCHER,ou_erro(lambda:rodar(JS_ASC_PRONTO,lambda x:cb(x) if x and x.get('ok') else falhou(x or dict(erro='O formulário não respondeu'))),1500))
 visit('/pedidos/novo',lambda:evaluate(JS_ASC_CATEGORIA.replace('VALOR',dados['categoria']),categoria))
def dados_asc(x,**kw):
 """O que montar_asc precisa saber sobre um item do Radarr ou do Sonarr."""
 imdb=str(x.get('imdb') or '');filme=x['app']=='radarr';nomes=pedidos.termos(x)
 return dict(categoria='4' if filme else '3',filme=filme,ano=x.get('year'),temporada=x['season'],imdb=imdb if re.fullmatch(r'tt\d+',imdb) else '',tmdb=x.get('tmdb') or '',titulos=nomes,nomes=[pedidos.norma(n) for n in nomes],**kw)
def ensaiar(info,fim):
 """Prova no próprio site, sem enviar, que a busca vazia e o formulário de filme funcionam. Só então libera a publicação."""
 prova=info.setdefault('ensaio',{});termo='zzqxv teste vazio'
 visit('/pedidos',lambda:evaluate(CAMPO_ASC.replace('TERM',json.dumps(termo)),lambda ok:espera(6000,lambda:evaluate(JS_LISTA,vazia))))
 def vazia(d):
  prova['busca']=d and dict(d,rows=d['rows'][:5]);r,_=pedidos.julgar(dict(title=termo),termo,d)
  if r!=pedidos.LIVRE:prova['erro']='Não reconheço a lista de pedidos vazia'
  evaluate("return (document.querySelector('main')||document.body).innerText.slice(0,1500)",texto)
 def texto(t):
  prova['lista']=t;v=prova['filme']=[]
  montar_asc(dados_asc(dict(app='radarr',title='Matrix',year=1999,season=0,imdb='tt0133093',tmdb=603),ensaio=True,texto='teste',custo=info['custo'] or 100),filme,v)
 def filme(r):
  prova['filme'].append(r);info['tipos']=['radarr'] if r.get('ok') and not prova.get('erro') else []
  if not r.get('ok'):info['aviso']=r.get('erro') or 'O formulário não respondeu como esperado'
  evaluate(JS_FOTO,lambda t:(prova.update(filme_campos=t),evaluate(JS_ASC_SALDO,saldo)))
 def saldo(n):
  if n is not None:info['saldo']=n
  v=prova['serie']=[]
  montar_asc(dados_asc(dict(app='sonarr',title='Breaking Bad',year=2008,season=1,imdb='tt0903747',tmdb=1396),ensaio=True,texto='teste',custo=info['custo'] or 100),serie,v)
 def serie(r):
  prova['serie'].append(r)
  if r.get('ok') and not prova.get('erro'):info['tipos'].append('sonarr')
  info['publica']=bool(info['tipos'])
  if info['publica']:info.pop('aviso','')
  elif prova.get('erro'):info['aviso']=prova['erro']
  evaluate(JS_FOTO,campos)
 def campos(c):
  prova['serie_campos']=c
  evaluate("let f=document.querySelector('#title');return {texto:document.querySelector('main').innerText.slice(0,3000),html:f?f.closest('form').innerHTML.replace(/ class=\"[^\"]*\"/g,'').slice(0,14000):''}",lambda h:(prova.update(serie_html=h),nova()))
 def nova():
  # Um título que falta de verdade: é o caso que importa, e o site trata diferente de uma obra que ele já tem.
  x=max((i for i in read('pending.json',{}).get('data',[]) if i['app']=='sonarr' and i.get('imdb') and i.get('tmdb')),key=lambda i:(i.get('year') or 0,i['id']),default=None)
  if not x:meus_asc(contar);return
  v=prova['nova']=[dict(titulo=x['title'],imdb=x['imdb'],tmdb=x['tmdb'])]
  montar_asc(dados_asc(x,ensaio=True,texto='teste',custo=info['custo'] or 100),lambda r:(v.append(r),evaluate(JS_ASC_TRECHO,lambda h:(prova.update(nova_html=h),meus_asc(contar)))),v)
 def contar(l):info['abertos']=None if l is None else len(l);fim()
def formulario():
 """Lê o custo, o saldo, o limite e quantos pedidos seus estão abertos. Não preenche nem envia nada."""
 paginas=['/pedidos'] if asc else ['/requests/create']
 lido=[];arq='formulario-'+domain+'.json';info={}
 def fim(motivo=''):
  antes=read(arq,{});agora=int(time.time())
  if lido:
   d=dict(site=domain,at=agora,tentado=agora,motivo=motivo,paginas=lido,**info)
   # Limite que o site informou numa recusa continua valendo enquanto a página não disser outro.
   if not d.get('limite') and antes.get('limite'):d.update(limite=antes['limite'],limite_texto=antes.get('limite_texto',''))
  else:d=dict(antes,site=domain,tentado=agora,erro=motivo)
  save(arq,d);Gtk.main_quit()
 def entrou(r):
  if not r or not r['logged']:fim('A sessão expirou' if r and r.get('senha') else 'O site não respondeu');return
  proxima()
 def proxima():
  if not paginas or len(lido)>=3:
   if info.get('publica'):ensaiar_unit(info,lambda:visit(MEUS,lambda:evaluate(JS_MEUS,contar)))
   elif asc and len(lido)>1:ensaiar(info,lambda:fim(info.pop('aviso','')))
   else:fim(info.pop('aviso','') or 'Não reconheço o formulário deste site')
   return
  visit(paginas.pop(0),lambda:evaluate(JS_FORMULARIO,guardar))
 def guardar(d):
  if not d:fim('Não consegui ler a página');return
  lido.append(d);evaluate(JS_CUSTO,lambda c:custo(c,d))
 def custo(c,d):
  if c:
   n,frase=pedidos.ler_limite(c.pop('texto'))
   info.update({k:v for k,v in c.items() if v is not None or k not in info})
   if frase:info.update(limite=n,limite_texto=frase)
   if c['captcha']:info.update(publica=False,aviso='O formulário tem verificação humana')
  # Onde o endereço do formulário não é conhecido, segue só um link de criação da própria lista.
  if asc and len(lido)==1:
   paginas.extend(sorted({b['destino'] for b in d['botoes'] if re.fullmatch(r'/pedidos/(novo|nova|criar|create|new)',b['destino'])})[:1])
  proxima()
 def contar(l):
  info['abertos']=None if l is None else len(l);fim()
 win.show_all();visit('/',lambda:GLib.timeout_add(12000,lambda:(auth(entrou),False)[1]) if T['cloudflare'] else auth(entrou))
JS_FORM="""const D=DADOS;let f=[...document.querySelectorAll('form')].find(f=>f.querySelector('[name=bounty]')&&f.querySelector('[name=category_id]'));
 if(!f||new URL(f.action,location.href).origin!==location.origin)return {erro:'Não reconheço o formulário deste site'};
 const campo=n=>[...f.querySelectorAll('[name="'+n+'"]')].find(e=>e.type!=='hidden');
 const por=(e,v)=>{let p=e.tagName==='SELECT'?HTMLSelectElement:e.tagName==='TEXTAREA'?HTMLTextAreaElement:HTMLInputElement;Object.getOwnPropertyDescriptor(p.prototype,'value').set.call(e,v);e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))};
"""
# A categoria vem antes: é ela que mostra ou esconde os outros campos.
JS_CATEGORIA=JS_FORM+"""let c=campo('category_id'),o=null;
 for(const r of D.categorias){o=[...c.options].find(o=>o.value&&new RegExp(r,'i').test(o.text.trim()));if(o)break}
 if(!o)return {erro:'Nenhuma categoria do site serve para este título'};por(c,o.value);return {ok:o.text.trim()}"""
JS_MARCAS=JS_FORM+"""for(const [n,v] of [['movie_exists_on_tmdb',D.tmdb],['tv_exists_on_tmdb',D.tmdb],['title_exists_on_imdb',D.imdb],['tv_exists_on_tvdb',D.tvdb],['anime_exists_on_mal','']]){let e=campo(n);if(e&&e.checked!==!!v)e.click()}
 return {ok:1}"""
# "required" também conta: o site liga e desliga conforme a categoria, mesmo que o campo ainda não tenha sido desenhado.
JS_PREENCHER=JS_FORM+"""const visivel=e=>e.offsetWidth>0||e.required;
 const texto=(n,v)=>{let e=campo(n);if(e&&(visivel(e)||n==='description'))por(e,v)};
 texto('name',D.nome);texto('description',D.texto);texto('bounty',String(D.custo));
 texto('season_number',String(D.temporada));texto('episode_number',String(D.episodio));
 for(const [n,v] of [['tmdb_movie_id',D.filme?D.tmdb:''],['tmdb_tv_id',D.filme?'':D.tmdb],['tmdb',D.tmdb],['imdb',D.imdb],['tvdb',D.tvdb],['mal','']]){let e=campo(n);if(e&&visivel(e))por(e,v||(e.required?'0':''))}
 // Qualquer tipo ou resolução serve; se o site obrigar a escolher, WEB-DL e 1080p.
 for(const [n,r] of [['type_id',/web-?dl/i],['resolution_id',/1080p/i]]){let e=campo(n);if(!e)continue;let q=[...e.options].find(o=>!o.value&&!o.disabled),m=[...e.options].find(o=>r.test(o.text));if(q&&!e.required)por(e,'');else if(m)por(e,m.value)}
 return {ok:1}"""
JS_CONFERIR=JS_FORM+"""if(f.querySelector('.cf-turnstile,.h-captcha,.g-recaptcha,iframe[src*="captcha"],iframe[src*="challenges.cloudflare"]'))return {erro:'O formulário tem verificação humana'};
 let prova=campo(D.filme?'movie_exists_on_tmdb':'season_number')||campo(D.filme?'tmdb_movie_id':'episode_number');
 if(!prova||!(prova.offsetWidth||prova.required))return {erro:'A categoria do site não combina com '+(D.filme?'filme':'série')};
 let ruim=[...f.elements].filter(e=>e.willValidate&&!e.checkValidity()).map(e=>((e.labels&&e.labels[0]||{}).innerText||e.name).trim());
 if(ruim.length)return {erro:'O site pede campos que não sei preencher: '+ruim.slice(0,4).join(', ')};
 let v=n=>(campo(n)||{}).value;
 if(v('name')!==D.nome||v('bounty')!==String(D.custo)||v('description')!==D.texto)return {erro:'O formulário não aceitou os dados'};
 let b=[...f.querySelectorAll('button,input[type=submit]')].filter(b=>b.type==='submit');
 if(b.length!==1)return {erro:'Não identifiquei o botão de envio'};
"""
JS_PRONTO=JS_CONFERIR+"return {ok:1}"
JS_ENVIAR=JS_CONFERIR+"setTimeout(()=>f.requestSubmit(b[0]),50);return {ok:1}"
def montar_unit(dados,cb):
 """Preenche o formulário já aberto. Não envia. cb recebe {ok} ou {erro}."""
 passos=[JS_CATEGORIA,JS_MARCAS,JS_PREENCHER,JS_PRONTO]
 def seguir(r):
  if not r or r.get('erro') or not passos:cb(r or dict(erro='Não consegui preencher o formulário'));return
  espera(1200,lambda:evaluate(passos.pop(0).replace('DADOS',json.dumps(dados)),seguir))
 seguir(dict(ok=1))
def ensaiar_unit(info,fim):
 """Preenche um filme e uma série no próprio site, sem enviar. Só libera o tipo que passou."""
 prova=info.setdefault('ensaio',{});info['tipos']=[]
 fila=[('radarr',dict(app='radarr',title='The Matrix',year=1999,season=0,episodes=[],category='Filmes',tmdb=603,imdb='tt0133093')),
  ('sonarr',dict(app='sonarr',title='Breaking Bad',year=2008,season=1,episodes=[1,2],category='Séries',tmdb=1396,tvdb=81189,imdb='tt0903747'))]
 def proximo():
  if not fila:
   if not info['tipos']:info.update(publica=False,aviso=prova['sonarr']['erro'])
   fim();return
  app,x=fila.pop(0)
  def pronto(r):
   prova[app]=r
   if r.get('ok'):info['tipos'].append(app)
   evaluate(JS_FOTO,lambda c:(prova.update({app+'_campos':c}),proximo()))
  visit('/requests/create',lambda:montar_unit(dict(pedidos.campos(x,'teste'),custo=info['custo'] or 100),pronto))
 proximo()
JS_RESPOSTA="""let e=[...document.querySelectorAll('.alert-danger,.alert--danger,.alert-error,[role=alert],.swal2-html-container,.swal2-title,form .form__hint--error,.panel__body .error')].map(e=>e.innerText.trim()).filter(Boolean);
 return {rota:location.pathname,avisos:[...new Set(e)].join(' / ').slice(0,300)}"""
def publicar():
 """Publica um pedido já conferido, pela sessão do dono. Diante de qualquer dúvida antes do envio, para sem enviar."""
 f='check-'+sys.argv[3]+'.json';d=read(f,{});x=d['item'];arq='formulario-'+domain+'.json'
 assert (unit or asc) and d['site']==domain and d['result']==pedidos.PUBLICANDO and not d.get('clicou') and time.time()-d['at']<pedidos.VALE+300
 dados=dict(pedidos.campos(x,d['draft']),custo=d['custo']);antes=[]
 rodar=lambda js,cb:evaluate(js.replace('DADOS',json.dumps(dados)),cb)
 def fim(result,motivo='',**kw):
  d.update(result=result,motivo=motivo,at=int(time.time()),**kw);save(f,d);Gtk.main_quit()
 def recusar(m):fim(pedidos.RECUSADO,m)
 def aprender(**kw):save(arq,dict(read(arq,{}),**kw))
 def entrou(r):
  if not r or not r['logged']:recusar('A sessão expirou' if r and r.get('senha') else 'O site não respondeu');return
  if asc:publicar_asc();return
  visit(MEUS,lambda:evaluate(JS_MEUS,meus))
 def publicar_asc():
  filme=x['app']=='radarr'
  if not x.get('imdb') and not x.get('tmdb'):recusar('Este título não tem código do IMDb nem do TMDB');return
  # Quando a busca do Radarr ou do Sonarr falhou, só pede se o próprio site disser que não tem nenhuma versão.
  da=dados_asc(x,nova=filme or bool(d.get('sem_busca')),texto=d['draft'],custo=d['custo']);passo=dict(n=0,titulo='')
  def abertos(l):
   if l is not None:
    aprender(abertos=len(l),at=int(time.time()))
    if d.get('limite') and len(l)>=d['limite']:recusar(f"Limite de pedidos abertos atingido ({len(l)} de {d['limite']})");return
   antes.extend(r['link'] for r in l or []);visit('/pedidos/novo',lambda:evaluate(JS_CUSTO,lambda c:evaluate(JS_ASC_SALDO,lambda n:custo_asc(c,n))))
  def custo_asc(c,n):
   if not c or not c['custo'] or c['custo']>d['custo']:recusar(f"O custo mudou para {c and c['custo'] or 'um valor que não consegui ler'}");return
   if n is not None and n<d['custo']:recusar('Pontos insuficientes');return
   montar_asc(da,pronto)
  def pronto(r):
   if not r or r.get('erro'):
    # Guarda o trecho do formulário para dar para corrigir. Não vai para a tela.
    save('leitura-'+domain+'.json',dict(at=int(time.time()),motivo='pedido',item=dict(titulo=x['title'],imdb=x.get('imdb'),tmdb=x.get('tmdb')),**(r or {})))
    recusar(r['erro'] if r else 'Não consegui preencher o formulário');return
   if r.get('existe'):
    n=f"O site já tem {r['existe']} "+('versão' if r['existe']==1 else 'versões')
    if filme:fim(pedidos.EXISTE,n+' deste filme')
    else:fim(pedidos.INCERTO,n+' desta série, e a busca do Sonarr neste site falhou. Não dá para saber se a temporada está lá')
    return
   passo['titulo']=r['titulo'];agora=int(time.time());d.update(clicou=agora,approved=agora);save(f,d)
   evaluate(JS_ASC_ENVIAR.replace('DADOS',json.dumps(da),1),enviado)
  def enviado(r):
   if r and r.get('erro'):d.pop('clicou');d.pop('approved');recusar(r['erro']);return
   espera(3000,olhar)
  def olhar():
   evaluate("let e=[...document.querySelectorAll('[role=alert],[data-slot=form-message],[aria-live] li,main .text-destructive')].map(e=>e.innerText.trim()).filter(t=>t.length>2);return {rota:location.pathname,avisos:[...new Set(e)].join(' / ').slice(0,300),texto:(document.querySelector('main')||document.body).innerText.slice(0,3000)}",ver)
  def ver(r):
   r=r or {};passo['n']+=1;rota=r.get('rota','')
   if re.fullmatch(r'/pedidos/[^/]*\d[^/]*',rota) and pedidos.norma(passo['titulo']) in pedidos.norma(r['texto']):
    fim(pedidos.PUBLICADO,sent=True,publicado=int(time.time()),link=base+rota);return
   if rota=='/pedidos/novo' and r.get('avisos') and passo['n']>2:
    # Continua no formulário e com aviso: em geral foi recusado, mas só a lista prova que nada foi criado.
    passo['aviso']=r['avisos'];meus_asc(provar_asc);return
   if passo['n']<10 and rota in ('','/pedidos/novo'):espera(2500,olhar);return
   meus_asc(provar_asc)
  def provar_asc(l):
   novo=next((r for r in l or [] if r['link'] not in antes and pedidos.norma(passo['titulo']) in pedidos.norma(r['nome'])),None)
   if novo:aprender(abertos=len(l),at=int(time.time()));fim(pedidos.PUBLICADO,sent=True,publicado=int(time.time()),link=base+novo['link']);return
   if l is not None and passo.get('aviso'):d.pop('clicou',None);d.pop('approved',None);recusar('O site recusou: '+passo['aviso']);return
   fim(pedidos.DUVIDA,'O site não mostrou o pedido na sua lista')
  meus_asc(abertos)
 def meus(l):
  if l is None:recusar('Não consegui ver seus pedidos abertos no site');return
  antes.extend(r['link'] for r in l);aprender(abertos=len(l),at=int(time.time()))
  if d.get('limite') and len(l)>=d['limite']:recusar(f"Limite de pedidos abertos atingido ({len(l)} de {d['limite']})");return
  if any(pedidos.norma(dados['nome'])==pedidos.norma(r['nome']) for r in l):fim(pedidos.DUPLICATA,'Você já tem este pedido aberto');return
  visit('/requests/create',lambda:evaluate(JS_CUSTO,custo))
 def custo(c):
  if not c or not c['publica']:recusar('O formulário de pedido não abriu');return
  if not c['custo'] or c['custo']>d['custo']:
   if c['custo']:aprender(custo=c['custo'])
   recusar(f"O custo mudou para {c['custo'] or 'um valor que não consegui ler'}");return
  if c['saldo'] is not None and c['saldo']<d['custo']:recusar('Pontos insuficientes');return
  montar_unit(dados,lambda r:recusar(r['erro']) if r.get('erro') else enviar())
 def enviar():
  # Gravado antes do clique: se algo cair aqui, o app sabe que pode ter enviado e não repete.
  agora=int(time.time());d.update(clicou=agora,approved=agora);save(f,d)
  after_load(lambda:evaluate(JS_RESPOSTA,resposta))
  def clicado(r):
   if r and r.get('erro'):
    d.pop('clicou');d.pop('approved');recusar(r['erro'])
  rodar(JS_ENVIAR,clicado)
 def resposta(r):
  r=r or {}
  if r.get('rota')=='/requests/create' and r.get('avisos'):
   # O site devolveu o formulário com o motivo: nada foi publicado.
   d.pop('clicou',None);d.pop('approved',None);n,_=pedidos.ler_limite(r['avisos'])
   if n or re.search(r'limit|máximo|maximum',r['avisos'],re.I):aprender(limite=n or len(antes) or None,limite_texto=r['avisos'][:160])
   recusar('O site recusou: '+r['avisos']);return
  visit(MEUS,lambda:evaluate(JS_MEUS,provar))
 def provar(l):
  novo=next((r for r in l or [] if r['link'] not in antes and pedidos.norma(dados['nome']) in pedidos.norma(r['texto'])),None)
  if not novo:fim(pedidos.DUVIDA,'O site não mostrou o pedido na sua lista');return
  aprender(abertos=len(l),at=int(time.time()));fim(pedidos.PUBLICADO,sent=True,publicado=int(time.time()),link=base+novo['link'])
 win.show_all();visit('/',lambda:GLib.timeout_add(12000,lambda:(auth(entrou),False)[1]) if T['cloudflare'] else auth(entrou))
def request_window():
 token=sys.argv[3];f='check-'+token+'.json';d=read(f,{})
 assert d['site']==domain and time.time()-d['at']<900
 x=d['item']
 title=pedidos.com_ano(x)+(f" • Temporada {x['season']}" if x['season'] else '')
 path='/requests' if not asc else '/pedidos'
 if action=='review':
  label.set_text('Procure na lista de pedidos por '+title+' e pelo título original. Confira também os IDs. Não publique nesta etapa.')
  def check():
   if url.urlsplit(view.get_uri() or '').path.rstrip('/')!=path:
    label.set_text('Abra a lista de pedidos e filtre pelo título antes de conferir.');return
   evaluate(JS_LISTA,result)
  def result(data):
   norm=pedidos.norma
   terms={norm(t) for t in pedidos.termos(x)}
   if not data or not terms.intersection(norm(z) for z in data['queries']):
    label.set_text('Digite o título exato na busca de pedidos e aguarde o resultado. '+title);return
   rows=[z for z in data['rows'] if any(t in norm(z) for t in terms)]
   d['matches']=rows[:8]
   if rows:d['result']='Possível duplicata'
   elif data['empty'] and not data['rows']:
    d['searched']=list(set(d.get('searched',[]))|terms.intersection(norm(z) for z in data['queries']))
    if terms-set(d['searched']):
     save(f,d);label.set_text('Confira também o outro título: '+' / '.join(pedidos.termos(x)));return
    d['result']='Sem correspondência'
   else:label.set_text('Resultado inconclusivo. Não foi possível comprovar uma lista vazia.');return
   save(f,d);win.destroy()
  def search(term):
   def filled(ok):
    if not ok:label.set_text('Filtre pelo título na lista de pedidos e confira os resultados. '+title);return
    label.set_text('Confira o filtro e aguarde a atualização da lista antes de conferir. '+title)
   evaluate(JS_CAMPO.replace('TERM',json.dumps(term)),filled)
  button('Título',lambda:search(pedidos.termos(x)[0]))
  if len(pedidos.termos(x))>1:button('Original',lambda:search(pedidos.termos(x)[1]))
  button('Conferir resultados',check)
 else:
  assert action=='approved' and d.get('approved')
  label.set_text('Aprovado • '+title+' • Confira a recompensa e envie somente este pedido no formulário oficial.')
  button('Copiar rascunho',lambda:Gtk.Clipboard.get_default(win.get_display()).set_text(d['draft'],-1))
  def sent():
   d['sent']=True;save(f,d);win.destroy()
  button('Já enviei',sent)
 view.load_uri(base+path);win.show_all()
if action=='login':login()
elif action=='collect':collect()
elif action=='buscar':buscar()
elif action=='formulario':formulario()
elif action=='publicar':publicar()
elif action=='inbox':
 prefix=read(sitefile,{}).get('prefix','')
 path=prefix+'/conversations' if unit and prefix else '/mensagens' if asc else '/mailbox' if not unit else '/'
 label.set_text('Caixa oficial • Abrir uma conversa pode marcá-la como lida.')
 button('Fechar',win.destroy);view.load_uri(base+path);win.show_all()
elif action=='smoke':
 after_load(lambda: (print('WebKit pronto',flush=True),Gtk.main_quit()))
 view.load_html('<html>Teste local</html>',base+'/')
else:request_window()
Gtk.main()
