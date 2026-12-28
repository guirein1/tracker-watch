from data import *
import leitura,seeds,pedidos,avisos,trocas,painel_config,acesso,diagnostico
import subprocess,secrets,http.server,sys,socketserver,gzip
PORT=int(os.environ.get('TRACKERWATCH_PORTA','8796'))
ESCUTAR=os.environ.get('TRACKERWATCH_ESCUTAR','127.0.0.1')
ENDERECO=os.environ.get('TRACKERWATCH_URL','')  # link que vai nos avisos do celular
class AceitamPedidos:
 """Trackers em que os pedidos estão ligados agora."""
 __iter__=lambda self:iter(cfg.com_pedidos())
 __contains__=lambda self,x:x in cfg.com_pedidos()
PEDIDOS=AceitamPedidos()
csrf=secrets.token_urlsafe(28)
active={}  # site -> ação em andamento
gate=threading.RLock()
registro=None
vida=dict(ciclo=0,erro='',discos={},mao='')
def anotar(texto,site=''):
 # O registro é um apoio: se falhar, a leitura continua.
 try:
  if registro and texto:registro.anotar(texto,site)
 except Exception:pass
def agendar(site,status):
 with gate:
  agenda=read('agenda.json',{});antes=agenda.get(site,{});agora=int(time.time())
  agenda[site]=depois=leitura.proxima(antes,status,agora,cfg.limite('leitura_min')*60)
  save('agenda.json',agenda)
 anotar(leitura.narrar(sites[site],antes,depois,agora),site)
def portal(site,action,token=None):
 with gate:
  if site not in sites or site in active:raise ValueError('Site ocupado. Finalize a janela aberta ou aguarde a leitura.')
  if action!='login' and not cfg.legivel(site):raise ValueError('A leitura deste site está desligada ou o app não sabe lê-lo.')
  p=subprocess.Popen([sys.executable,str(cfg.CODIGO/'portal.py'),site,action]+([token] if token else []),cwd=cfg.CODIGO,stdout=subprocess.DEVNULL,stderr=None if cfg.DOCKER else subprocess.DEVNULL)  # no Docker, o motivo de uma falha da janela vai para o registro
  active[site]=action
  inicio=int(time.time())
 def wait():
  try:code=p.wait(timeout=150 if action=='collect' else 280 if action in ('buscar','formulario','publicar') else 1800)
  except subprocess.TimeoutExpired:
   p.terminate()
   try:p.wait(timeout=10)
   except subprocess.TimeoutExpired:p.kill();p.wait()
   code=1
  try:
   st=read(site+'.json',{})
   if action=='collect' and (code or st.get('checked',0)<inicio):
    st.update(status='Falha ao abrir ou consultar o site',checked=int(time.time()));save(site+'.json',st)
   status=read(site+'.json',{}).get('status')
   if action=='collect':agendar(site,status)
   elif action=='buscar':encerrar_busca(token)
   elif action=='publicar':encerrar_publicacao(token)
   elif code and action!='formulario':anotar('A janela do '+sites[site]+' fechou com erro ou passou de 30 minutos',site)
   elif action=='login' and status=='Conectado':
    if cfg.definir_sistema(site,read(site+'.json',{}).get('sistema')):
     anotar(f'{sites[site]}: '+('reconheci o sistema do site' if cfg.legivel(site) else 'não conheço o sistema do site. Acompanho só pelo qBittorrent'),site)
    with gate:
     agenda=read('agenda.json',{});agenda[site]=dict(agenda.get(site,{}),proxima=0,ajuda='');save('agenda.json',agenda)
  finally:
   with gate:active.pop(site,None)
  if action in ('buscar','publicar'):despachar()
  if action=='login' and not code and status=='Conectado':
   with gate:
    try:portal(site,'collect')
    except ValueError:pass
 threading.Thread(target=wait,daemon=True).start()
def formularios():return {x:'https://'+t['endereco']+('/pedidos' if t['sistema']=='asc' else '/requests/create') for x in PEDIDOS if (t:=cfg.tracker(x))}
def checks():
 """Conferências guardadas. As que ninguém aprovou saem depois de 90 dias. As de um tracker removido ficam guardadas, fora da lista."""
 conhecidos=set(sites)
 for f in HOME.glob('check-*.json'):
  v=read(f.name,{})
  if not v or v['site'] not in conhecidos:continue
  v.setdefault('criado',v['at'])
  if v.get('approved') or time.time()-v['criado']<pedidos.GUARDAR:yield v
  else:f.unlink(missing_ok=True)
def nome_do_item(x):return pedidos.com_ano(x)+(f", temporada {x['season']}" if x['season'] else '')
def encerrar_busca(token):
 f='check-'+token+'.json';d=read(f,{})
 if not d:return
 if d['result']==pedidos.BUSCANDO:
  d.update(result=pedidos.INCERTO,motivo='A busca foi interrompida',at=int(time.time()));save(f,d)
 if d.get('auto') and not d.get('narrado'):
  d['narrado']=True;save(f,d)
  anotar(f"Procurei {nome_do_item(d['item'])} no {sites[d['site']]}: "+{pedidos.LIVRE:'sem pedido aberto, rascunho pronto',pedidos.DUPLICATA:'já parece ter pedido',pedidos.EXISTE:'já existe para baixar'}.get(d['result'],'não deu para concluir'),d['site'])
def limite_de(site):
 """O limite que você informou vale mais que o lido no site."""
 return read('ajustes.json',{}).get('limites',{}).get(site) or read('formulario-'+site+'.json',{}).get('limite')
def impedimento(site):
 if read(site+'.json',{}).get('status') not in leitura.LIDO:return 'Entre no site primeiro'
 return pedidos.cabe(read('formulario-'+site+'.json',{}),limite_de(site))
def por_dia():
 n=read('ajustes.json',{}).get('por_dia');return n if isinstance(n,int) and 1<=n<=pedidos.MAXIMO_DIA else pedidos.PADRAO_DIA
def pode_publicar_sozinho(site,todos,agora):
 return modos()['publicar']=='ligada' and site in cfg.com_pedidos('sozinho') and not impedimento(site) and pedidos.feitos_hoje(todos,site,agora)<por_dia() and not pedidos.publicacao_travada(todos,site)
def encerrar_publicacao(token):
 f='check-'+token+'.json';d=read(f,{})
 if not d:return
 if d['result']==pedidos.PUBLICANDO:
  # A janela caiu no meio. Se o envio já tinha sido clicado, pode existir um pedido no site.
  d.update(result=pedidos.DUVIDA if d.get('clicou') else pedidos.RECUSADO,motivo='A publicação foi interrompida',at=int(time.time()));save(f,d)
 nome=nome_do_item(d['item']);onde=sites[d['site']]
 anotar({pedidos.PUBLICADO:f"Pedi {nome} no {onde} por {d.get('custo')} pontos",pedidos.DUVIDA:f'Enviei o pedido de {nome} no {onde}, mas não consegui confirmar'}.get(d['result'],f"Não publiquei o pedido de {nome} no {onde}: {d.get('motivo','')}"),d['site'])
def novo_check(x,site,result,auto=False,**extra):
 token=secrets.token_hex(16);agora=int(time.time())
 name=pedidos.com_ano(x)
 if x['season']:name+=' • Temporada '+str(x['season'])+' • Faltam episódios '+', '.join(map(str,x['episodes']))
 ids=' • '.join(k.upper()+' '+str(x[k]) for k in ['imdb','tvdb','tmdb'] if x.get(k))
 t=cfg.dados()['titulos'];pref=t['texto_original' if x['app']=='sonarr' and x['profile'] in t['perfis_original'] else 'texto_padrao']
 # Uma conferência nova do mesmo item no mesmo site substitui a anterior. Cada site tem a sua.
 for c in checks():
  if c['item']['id']==x['id'] and c['site']==site and not c.get('approved'):(HOME/('check-'+c['token']+'.json')).unlink(missing_ok=True)
 save('check-'+token+'.json',dict(token=token,item=x,site=site,at=agora,criado=agora,draft=name+'\n'+ids+'\n'+pref,result=result,auto=auto,leitor=LEITOR,**extra))
 return token
lupa=threading.Lock()
def procurar_no_acervo(token):
 """Busca interativa do Radarr ou do Sonarr. Só consulta: não manda baixar nada."""
 f='check-'+token+'.json'
 try:
  c=read(f,{});x=c['item'];a=x['app'];falhou=''
  try:
   r=api(a,f"release?movieId={x['local']}" if a=='radarr' else f"release?seriesId={x['local']}&seasonNumber={x['season']}",espera=240)
   onde,saude=api(a,'indexer'),api(a,'health')
  except (requests.RequestException,ValueError,KeyError,TypeError):falhou='O Radarr ou o Sonarr não respondeu à busca'
  prontos=[]
  with gate:
   # A mesma busca serve para todos os sites em que o título está na fila. Algum pode ter sido descartado enquanto ela corria.
   for c in list(checks()):
    if c['item']['id']!=x['id'] or c['result']!=pedidos.FILA or c.get('descartado'):continue
    try:result,motivo=(pedidos.INCERTO,falhou) if falhou else pedidos.no_acervo(c['site'],r,onde,saude)
    except (KeyError,TypeError,AttributeError):result,motivo=pedidos.INCERTO,'O Radarr ou o Sonarr respondeu algo que não reconheço'
    if result:c.update(result=result,motivo=motivo,at=int(time.time()));prontos.append(c['token'])
    else:c.update(acervo=int(time.time()),sem_busca=motivo==pedidos.SEM_BUSCA)
    save('check-'+c['token']+'.json',c)
  for t in prontos:encerrar_busca(t)
 finally:lupa.release()
 despachar()
def despachar():
 """Inicia o próximo passo da fila em cada site livre. Um site parado não segura os outros. Pedidos feitos por você passam na frente."""
 with gate:
  for c in list(checks()):
   if c['site'] not in PEDIDOS:
    if c['result']==pedidos.FILA or c['result']==pedidos.LIVRE and c.get('publicar'):c.update(result=pedidos.RECUSADO,publicar=False,motivo='Os pedidos neste site foram desligados',at=int(time.time()));save('check-'+c['token']+'.json',c)
    continue
   if c['result']==pedidos.LIVRE and c.get('publicar') and not c.get('approved') and not c.get('descartado') and c['site'] not in active:
    publicar_agora(c)
  fila=sorted((c for c in checks() if c['result']==pedidos.FILA),key=lambda c:(bool(c.get('auto')),c['at']))
  for c in fila:
   if time.time()-c.get('acervo',0)>86400:
    # Antes de olhar a lista de pedidos, confirma que o título não existe para baixar.
    if lupa.acquire(False):threading.Thread(target=procurar_no_acervo,args=(c['token'],),daemon=True).start()
    continue
   if c['site'] in active:continue
   c['result']=pedidos.BUSCANDO;save('check-'+c['token']+'.json',c)
   portal(c['site'],'buscar',c['token'])
def publicar_agora(c):
 """Último passo antes de publicar. Devolve True se a publicação começou."""
 agora=int(time.time());site=c['site'];motivo=impedimento(site)
 if not motivo and agora-c['at']>=pedidos.VALE:motivo='A conferência venceu'
 if not motivo and c.get('auto') and not pode_publicar_sozinho(site,list(checks()),agora):motivo='O limite de pedidos automáticos mudou'
 if not motivo and not pedidos.aceita(read('formulario-'+site+'.json',{}),c['item']):motivo=pedidos.nao_aceita(c['item'])
 # O botão vale por site. Sozinho, o app pede cada título em um site só.
 if not motivo and any(d.get('approved') and d['item']['id']==c['item']['id'] and (c.get('auto') or d['site']==site) for d in checks()):motivo='Este título já foi pedido'
 if not motivo:
  try:validate(c['item'])
  except ValueError:motivo='O item mudou ou saiu das pendências'
  except Exception:motivo='O Radarr ou o Sonarr não respondeu'
 info=read('formulario-'+site+'.json',{});c['publicar']=False
 if not motivo and info['custo']>c['custo']:motivo=f"O custo mudou de {c['custo']} para {info['custo']}"
 if motivo:c.update(result=pedidos.RECUSADO,motivo=motivo,at=agora)
 else:c.update(result=pedidos.PUBLICANDO,custo=info['custo'],limite=limite_de(site),tentou=agora)
 save('check-'+c['token']+'.json',c)
 if motivo:return False
 portal(site,'publicar',c['token']);return True
def levantar_custos(agora):
 """Uma vez por dia em cada site; depois de uma falha, de novo em 6 horas. Só lê."""
 for site in PEDIDOS:
  i=read('formulario-'+site+'.json',{})
  if site in active or read(site+'.json',{}).get('status') not in leitura.LIDO or agora-i.get('at',0)<86400 and 'tipos' in i or agora-i.get('tentado',0)<21600:continue
  portal(site,'formulario');return
def procurar_sozinho(agora):
 """No máximo quatro buscas por dia em cada site, com intervalo. Só consulta a lista."""
 if modos()['busca']!='ligada':return
 pend=read('pending.json',{})
 if pend.get('error'):return
 todos=list(checks())
 for site in cfg.com_pedidos('sozinho'):
  if read(site+'.json',{}).get('status') not in leitura.LIDO:continue
  publica=pode_publicar_sozinho(site,todos,agora);andando=any(c['site']==site and c['result'] in (pedidos.FILA,pedidos.BUSCANDO,pedidos.PUBLICANDO) for c in todos)
  if andando:continue
  serve=lambda x:not publica or pedidos.aceita(read('formulario-'+site+'.json',{}),x)
  extra=dict(publicar=True,custo=read('formulario-'+site+'.json',{})['custo']) if publica else {}
  # Títulos já conferidos vão primeiro: confere de novo e publica.
  pedidos_ja={c['item']['id'] for c in todos if c.get('approved')}
  pronto=min((c for c in todos if publica and c['item']['id'] not in pedidos_ja and serve(c['item']) and c['site']==site and c['result']==pedidos.LIVRE and c.get('auto') and not c.get('approved') and not c.get('descartado')),key=lambda c:c['criado'],default=None)
  if pronto:
   with gate:pronto.update(extra,result=pedidos.FILA,at=int(agora));save('check-'+pronto['token']+'.json',pronto)
   return
  x=pedidos.escolher([i for i in pend.get('data',[]) if serve(i)],todos,site,agora)
  if not x:continue
  if current(x)!=x:continue
  with gate:novo_check(x,site,pedidos.FILA,auto=True,**extra)
  return
def validate(x):
 if current(x)!=x:raise ValueError('O item mudou, saiu das pendências ou entrou na fila. Atualize a lista.')
def blocked(x,site):
 return any(d.get('approved') and d['item']['id']==x['id'] and d['site']==site for d in checks())
def operate(req):
 act=req['action'];site=req.get('site')
 if act.startswith('cfg-'):return painel_config.operar(req,sys.modules[__name__])
 if act=='refresh':
  threading.Thread(target=atualizar_acervo,daemon=True).start();return
 if act=='automacao':
  if req.get('nome') not in PADRAO or req.get('modo') not in (seeds.MODOS if req['nome'] not in ('busca','publicar') else ('ligada','desligada')):raise ValueError('Automação inválida')
  with gate:save('ajustes.json',dict(read('ajustes.json',{}),**{req['nome']:req['modo']}))
  observado.pop(req['nome'],None);return
 if act=='por-dia':
  if req.get('n') not in range(1,pedidos.MAXIMO_DIA+1):raise ValueError('Escolha de 1 a 10 por dia.')
  with gate:save('ajustes.json',dict(read('ajustes.json',{}),por_dia=req['n']))
  return
 if act=='limite':
  n=req.get('n')
  if site not in PEDIDOS or n is not None and (type(n) is not int or not 1<=n<=999):raise ValueError('Limite inválido.')
  with gate:
   a=read('ajustes.json',{});l=dict(a.get('limites',{}));l.pop(site,None)
   if n:l[site]=n
   save('ajustes.json',dict(a,limites=l))
  return
 if act=='troca':mandar_trocar(req.get('alvo'),req.get('n'));return
 if act=='rever-troca':rever_troca(req.get('alvo'));return
 if act=='avisos':
  with gate:
   a=read('ajustes.json',{})
   for k in ('avisos','resumo'):
    if isinstance(req.get(k),bool):a[k]=req[k]
   if a.get('avisos') and not a.get('topico'):a['topico']=avisos.novo_topico()
   if req.get('trocar'):a['topico']=avisos.novo_topico()
   save('ajustes.json',a)
  return
 if act=='testar-aviso':
  a=read('ajustes.json',{})
  if not a.get('avisos'):raise ValueError('Ligue os avisos primeiro.')
  try:avisos.enviar(requests,a['topico'],'Teste: os avisos estão funcionando.',ENDERECO)
  except requests.RequestException:raise ValueError('Não consegui enviar. Confira a internet e tente de novo.')
  return
 if act=='retomar':
  alvo=req.get('alvo')
  if alvo!='parados' and alvo not in vida['discos']:raise ValueError('Não há mais o que retomar. Atualize a página.')
  executar(alvo,pedido=True);return
 if act=='reseed':
  conferir_reseeds(req.get('alvo'));return
 if site not in sites:raise ValueError('Site inválido')
 if act in ['login','collect','inbox']:portal(site,act);return
 if act=='formulario':
  if site not in PEDIDOS:raise ValueError('Este site não recebe pedidos.')
  portal(site,act);return
 if act in ('reconferir','descartar','enviado','cancelar','pedir-pronto'):cuidar_do_pedido(act,req,site);return
 state=read(site+'.json',{})
 if state.get('status') not in ('Conectado','Consulta parcial'):raise ValueError('Conecte o tracker primeiro.')
 if site not in PEDIDOS:raise ValueError('Este destino não recebe pedidos do Radarr ou Sonarr.')
 with gate:
  if act not in ('buscar','pedir') and site in active and not (act=='approve' and req.get('onde')!='computador'):raise ValueError('O site está em uso agora. Tente de novo em um minuto.')
  if act in ('review','buscar','pedir'):
   items=read('pending.json',{})
   if items.get('error'):raise ValueError('Falha na coleta. Atualize primeiro.')
   x=next((i for i in items['data'] if i['id']==req['id']),None)
   if not x or blocked(x,site):raise ValueError('Este título já foi pedido neste site ou saiu das pendências.')
   validate(x);extra=ordem(req,site,x) if act=='pedir' else {}
   token=novo_check(x,site,pedidos.BUSCANDO if act=='review' else pedidos.FILA,**extra)
   if act=='review':portal(site,'review',token)
   else:despachar()
   return
  if act!='approve':raise ValueError('Ação inválida')
  d=achar(req,site)
  if d['result']!=pedidos.LIVRE or blocked(d['item'],site) or not req.get('confirm'):raise ValueError('Aprovação bloqueada ou consulta vencida.')
  validate(d['item'])
  if time.time()-d['at']>=pedidos.VALE:raise ValueError('Refaça a consulta.')
  d.update(approved=int(time.time()))
  save('check-'+d['token']+'.json',d)
  if req.get('onde')=='computador':portal(site,'approved',d['token'])
def ordem(req,site,x):
 """O clique em Pedir vale para o custo que estava na tela, não para um maior."""
 motivo=impedimento(site)
 if motivo:raise ValueError(motivo+'.')
 if not pedidos.aceita(read('formulario-'+site+'.json',{}),x):raise ValueError(pedidos.nao_aceita(x)+'.')
 custo=read('formulario-'+site+'.json',{})['custo']
 if req.get('custo')!=custo:raise ValueError('O custo mudou. Confira o valor novo e peça de novo.')
 return dict(publicar=True,custo=custo)
def achar(req,site):
 d=next((z for z in checks() if z['token']==req.get('token') and z['site']==site),None)
 if not d:raise ValueError('Esta conferência não existe mais. Atualize a página.')
 return d
def cuidar_do_pedido(act,req,site):
 """Ações sobre um pedido já conferido. Nenhuma delas fala com o site, exceto reconferir, que só lê."""
 with gate:
  d=achar(req,site);aprovado=bool(d.get('approved'))
  if act in ('reconferir','pedir-pronto'):
   if aprovado or d['result'] in (pedidos.FILA,pedidos.BUSCANDO,pedidos.PUBLICANDO):raise ValueError('Este pedido já está em andamento.')
   extra=ordem(req,site,d['item']) if act=='pedir-pronto' else dict(publicar=False)
   validate(d['item']);d.update(extra,result=pedidos.FILA,at=int(time.time()),auto=False,descartado=0)
  elif act=='descartar':
   if aprovado:raise ValueError('Este pedido já foi aprovado.')
   d['descartado']=int(time.time())
  elif act=='enviado':
   if not aprovado:raise ValueError('Aprove o pedido primeiro.')
   d['sent']=True
   if d['result']==pedidos.DUVIDA:d.update(result=pedidos.PUBLICADO,motivo='')
  elif act=='cancelar':
   if not aprovado or d.get('sent'):raise ValueError('Não há aprovação para cancelar.')
   d.pop('approved')
   # Você olhou no site e o pedido não estava lá: volta a ficar disponível.
   if d['result']==pedidos.DUVIDA:d.pop('clicou',None);d.update(result=pedidos.RECUSADO,motivo='O envio não chegou ao site',tentou=0)
  save('check-'+d['token']+'.json',d)
  if act in ('reconferir','pedir-pronto'):despachar()
def ultimas(arquivo,n=2):
 """Últimas linhas de um log, sem ler o arquivo inteiro."""
 with open(arquivo,'rb') as f:
  f.seek(0,2);f.seek(max(0,f.tell()-8192))
  return f.read().decode('utf-8','replace').splitlines()[-n:]
def buscas_travadas():
 todos=sorted((c for c in checks() if c.get('auto')),key=lambda c:-c['criado'])
 return [s for s in PEDIDOS if pedidos.travado([c for c in todos if c['site']==s])]
def state():
 falhas=[]
 def fonte(nome,func,padrao):
  # Uma fonte com defeito não derruba as outras.
  try:return func()
  except Exception:falhas.append(nome);return padrao
 t=fonte('qBittorrent',lambda:read('torrents.json',{}),{});p=fonte('Radarr e Sonarr',lambda:read('pending.json',{}),{})
 agenda=fonte('Agenda',lambda:read('agenda.json',{}),{})
 info={s:dict(fonte(n,lambda:read(s+'.json',{'status':'Sem sessão'}),{'status':'Sem leitura'}),name=n,busy=s in active,agenda=agenda.get(s,{}) if cfg.legivel(s) else {},**{k:tr[k] for k in ('endereco','sistema','ler')}) for s,n in sites.items() if (tr:=cfg.tracker(s))}
 dados=t.get('data') or {}
 def reseed():
  norm=lambda s:re.sub('[^a-z0-9]','',s.lower())
  ativos=collections.defaultdict(list)
  for host,n in dados.get('active',[]):
   if len(norm(n))>16:ativos[host].append(norm(Path(n).stem))
  for s,d in info.items():
   for m in d.get('messages',[]):
    if m['kind']=='Reseed':
     alvo=norm(m['title']);m['match']=any(n in alvo for n in ativos[s])
 fonte('Pedidos de reseed',reseed,None)
 trocados=fonte('Torrents removidos',lambda:resumo_trocas(info),[])
 def custos():
  a=read('ajustes.json',{}).get('limites',{});todos=list(checks());agora=time.time();saida={}
  for x in PEDIDOS:
   i=read('formulario-'+x+'.json',{})
   saida[x]=dict({k:i.get(k) for k in ('at','custo','saldo','abertos','limite_texto','erro','tipos')},limite=limite_de(x),meu_limite=a.get(x),impede=impedimento(x),hoje=pedidos.feitos_hoje(todos,x,agora),travado=pedidos.publicacao_travada(todos,x),lendo=active.get(x)=='formulario')
  return saida
 return dict(sites=info,pending=p,alerts=dados.get('alerts',[]),volumes=dados.get('volumes',{}),qtime=t.get('at'),qerror=t.get('error'),checks=fonte('Aprovações',lambda:sorted((c for c in checks() if not c.get('descartado')),key=lambda x:-x['at'])[:200],[]),busy=busy.locked(),
  falhas=falhas,eventos=sorted(fonte('Histórico',lambda:registro.recentes() if registro else [],[]),key=lambda e:-e['quando'])[:40],agora=int(time.time()),ciclo=vida['ciclo'],ciclo_erro=vida['erro'],pedidos=list(PEDIDOS),config_problema=cfg.problema,tela=acesso.TEM_TELA,docker=cfg.DOCKER,versao=cfg.VERSAO,
  hr=[{k:v for k,v in d.items() if k!='hash'} for d in dados.get('hr',[])],regras=dados.get('regras',True),parados=len(dados.get('parados',[])),reseeds=fonte('Reseeds',lista_reseeds,[]),conferindo=vida.get('conferindo',''),discos=vida['discos'],mao=vida['mao'],modos=fonte('Ajustes',modos,{}),avisos=fonte('Avisos',lambda:{k:read('ajustes.json',{}).get(k) for k in ('avisos','resumo','topico')},{}),formularios=formularios(),trocas=trocados,trocando=troca.locked(),trocando_em=vida.get('trocando',''),troca_fim=vida.get('troca_fim'),custos=fonte('Custos',custos,{}),por_dia=fonte('Ajustes',por_dia,1),busca_travada=fonte('Buscas',buscas_travadas,[]))
def capa(app,local):
 """Pôster que o Radarr ou o Sonarr já tem, guardado em disco. A chave de API não sai daqui."""
 if not any(x['app']==app and x['local']==int(local) for x in read('pending.json',{}).get('data',[])):return
 f=HOME/'capas'/f'{app}-{int(local)}.jpg'
 if not f.exists():
  r=requests.get(f'{cfg.url(app)}/api/v3/mediacover/{int(local)}/poster-250.jpg',headers={'X-Api-Key':cfg.chave(app)},timeout=15)
  if r.status_code!=200 or not r.content.startswith(b'\xff\xd8'):return
  f.parent.mkdir(exist_ok=True)
  tmp=f.with_suffix(f'.{secrets.token_hex(4)}.tmp');tmp.write_bytes(r.content);tmp.replace(f)
 return f.read_bytes()
class Handler(http.server.BaseHTTPRequestHandler):
 timeout=60  # uma conexão parada não segura uma linha de execução para sempre
 def entrar(self):
  if not self.valid() or self.headers.get('Origin') not in self.origens():return self.reply({},status=403)
  try:
   n=int(self.headers.get('Content-Length',0))
   if not 0<n<2048:raise ValueError('Tamanho inválido')
   ficha=acesso.entrar(json.loads(self.rfile.read(n)).get('senha'))
  except (ValueError,AttributeError) as e:return self.reply({'error':str(e)[:140] if type(e) is ValueError else 'Pedido inválido.'},status=401)
  self.reply({'ok':True},extra=[('Set-Cookie',acesso.biscoito(ficha,self.headers['Origin'].startswith('https://')))])
 def log_message(self,*a):pass
 def reply(self,b,kind='application/json',status=200,extra=()):
  if kind=='application/json':b=json.dumps(b).encode()
  zipar=len(b)>2048 and kind!='image/jpeg' and 'gzip' in self.headers.get('Accept-Encoding','')
  if zipar:b=gzip.compress(b,5)
  self.send_response(status);self.send_header('Content-Type',kind if kind=='image/jpeg' else kind+'; charset=utf-8');self.send_header('Cache-Control','private, max-age=604800' if kind=='image/jpeg' else 'no-store');self.send_header('Content-Length',str(len(b)))
  if zipar:self.send_header('Content-Encoding','gzip')
  for k,v in extra:self.send_header(k,v)
  self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; connect-src 'self' ws: wss:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
  self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(b)
 def valid(self):
  return self.headers.get('Host') and (self.headers.get('Sec-Fetch-Site') in (None,'same-origin','none') or self.path in ('/','/tela') and self.command=='GET')
 def origens(self):
  # HTTPS quando há um proxy na frente.
  return ['http://'+self.headers['Host'],'https://'+self.headers['Host']]
 def do_GET(self):
  if not self.valid():return self.reply({},status=403)
  if self.path=='/saude':return self.reply({'ok':True})
  if self.path=='/style.css':return self.reply((cfg.CODIGO/'style.css').read_bytes(),'text/css')
  if self.path=='/entrar.js':return self.reply((cfg.CODIGO/'entrar.js').read_bytes(),'text/javascript')
  if not acesso.dentro(self.headers.get('Cookie')):
   return self.reply((cfg.CODIGO/'entrar.html').read_bytes(),'text/html') if self.path in ('/','/tela') else self.reply({'error':'Entre de novo no painel.'},status=401)
  if self.path=='/tela/ws':
   self.close_connection=True
   return acesso.tunel(self) if self.headers.get('Origin') in self.origens() else self.reply({},status=403)
  if self.path.startswith('/novnc/'):
   b=acesso.novnc(self.path)
   return self.reply(b,'text/javascript') if b else self.reply({},status=404)
  if self.path=='/diagnostico':
   try:return self.reply(diagnostico.montar(sys.modules[__name__]).encode(),'text/plain')
   except Exception as e:return self.reply(('Não consegui montar o relatório: '+type(e).__name__).encode(),'text/plain')
  if self.path=='/state':
   try:return self.reply(state())
   except Exception:return self.reply({'error':'Falha ao montar o painel'},status=500)
  if self.path=='/config':
   try:return self.reply(painel_config.para_tela(api,read))
   except Exception:return self.reply({'error':'Falha ao montar a configuração'},status=500)
  m=re.fullmatch('/capa/(radarr|sonarr)/([0-9]{1,9})',self.path)
  if m:
   try:img=capa(*m.groups())
   except Exception:img=None
   return self.reply(img,'image/jpeg') if img else self.reply({},status=404)
  files={'/':('index.html','text/html'),'/ui.js':('ui.js','text/javascript'),'/tela':('tela.html','text/html'),'/tela.js':('tela.js','text/javascript'),'/ajustes.js':('ajustes.js','text/javascript'),'/style.css':('style.css','text/css')}
  if self.path not in files:return self.reply({},status=404)
  f,m=files[self.path];self.reply((cfg.CODIGO/f).read_bytes().replace(b'__TOKEN__',csrf.encode()),m)
 def do_POST(self):
  if self.path=='/entrar':return self.entrar()
  if self.path!='/action' or not self.valid() or not acesso.dentro(self.headers.get('Cookie')) or self.headers.get('Origin') not in self.origens() or self.headers.get('X-Review')!=csrf:return self.reply({},status=403)
  try:
   n=int(self.headers.get('Content-Length',0))
   if not 0<n<16384:raise ValueError('Tamanho inválido')
   r=operate(json.loads(self.rfile.read(n)));self.reply(dict(r or {},ok=True))
  except ValueError as e:self.reply({'error':str(e)[:220]},status=409)
  except Exception:self.reply({'error':'Não consegui confirmar os dados. Ação bloqueada.'},status=503)
# ---------- seeds: observa, propõe e, se a automação estiver ligada, executa
mao=threading.Lock()
observado={}
tentativas={}
def pasta_bt():return cfg.pasta_config()/'qbittorrent/qBittorrent/BT_backup'
# Nada age sozinho até você ligar em Ajustes.
PADRAO=dict({n:'observar' for n in seeds.AUTOMACOES},busca='desligada',publicar='desligada',juntar='observar',apagar='observar',soltar='observar')
def modos():
 a=read('ajustes.json',{})
 return {n:a.get(n) if a.get(n) in seeds.MODOS else p for n,p in PADRAO.items()}
def n_torrents(n):return f'{n} torrent' if n==1 else f'{n} torrents'
def situacao_dos_discos():
 """fora: o disco não está montado; voltou: pronto para retomar; preso: só falta o qBittorrent enxergar."""
 saida={}
 for v,n in read('torrents.json',{}).get('data',{}).get('volumes',{}).items():
  try:e='fora' if not seeds.disco_certo(v) else 'voltou' if seeds.container_ve(v) else 'preso'
  except Exception:e='fora'
  saida[v]=dict(estado=e,n=n)
 return saida
def executar(alvo,pedido=False):
 """Retoma em segundo plano. alvo é "parados" ou o caminho de um disco."""
 if not mao.acquire(False):
  if pedido:raise ValueError('Já estou retomando torrents. Aguarde terminar.')
  return
 vida['mao']=alvo
 def fazer():
  try:
   if alvo=='parados':
    q=qlist();vivos={t['hash'] for t in json.load(q('torrents/info')) if t['state'] in ('stoppedUP','pausedUP')}
    ok,ruim=seeds.retomar(q,[h for h in read('torrents.json',{}).get('data',{}).get('parados',[]) if h in vivos])
    texto=f'Voltei a semear {n_torrents(ok)} que estavam parados'
   else:
    if not seeds.disco_certo(alvo):raise RuntimeError('o disco não está montado ou não é o esperado')
    if seeds.container_ve(alvo):q=qlist()
    else:
     anotar('Reiniciei o qBittorrent para ele enxergar o disco '+alvo);q=seeds.reiniciar_qbit(qlist)
     if not seeds.container_ve(alvo):raise RuntimeError('o qBittorrent ainda não enxerga o disco')
    ok,ruim=seeds.retomar_disco(q,alvo,pasta_bt())
    texto=f'Disco {alvo} voltou: {n_torrents(ok)} retomados'
   anotar(texto+(f'. {n_torrents(ruim)} para você conferir' if ruim else ''))
  except Exception as e:
   anotar(f'Não consegui retomar {"os torrents parados" if alvo=="parados" else "o disco "+alvo}: {str(e)[:120] or type(e).__name__}')
  finally:
   vida['mao']='';mao.release()
  acervo['proxima']=0  # relê o qBittorrent para a tela refletir o resultado
 threading.Thread(target=fazer,daemon=True).start()
def lista_reseeds():
 """Torrents sem histórico no qBittorrent, com o resultado da última conferência."""
 feito=read('reseeds.json',{})
 return [dict(r,resultado=feito.get(r['hash'],{}).get('texto',''),quando=feito.get(r['hash'],{}).get('at')) for r in read('torrents.json',{}).get('data',{}).get('reseeds',[])]
def conferir_reseeds(alvo):
 """alvo é o hash de um torrent, ou "todos" os que têm arquivos e ainda não foram conferidos."""
 fila=[r for r in lista_reseeds() if (r['arquivos'] and not r['resultado'] if alvo=='todos' else r['hash']==alvo)]
 if not fila:raise ValueError('Não há mais o que conferir. Atualize a página.')
 if not mao.acquire(False):raise ValueError('Já estou retomando ou conferindo torrents. Aguarde terminar.')
 vida['mao']='reseed'
 def fazer():
  try:
   q=qlist()
   for i,r in enumerate(fila,1):
    vida['conferindo']=f'{i} de {len(fila)}: '+r['title']
    # Um torrent com problema não interrompe os outros, e o motivo fica no histórico.
    try:ok,texto=seeds.conferir_e_semear(q,r['hash'],pasta_bt())
    except Exception as e:texto='Não consegui conferir: '+trocas.explicar(e)
    else:save('reseeds.json',dict(read('reseeds.json',{}),**{r['hash']:dict(at=int(time.time()),texto=texto)}))
    anotar(r['title']+': '+texto[0].lower()+texto[1:],r['site'])
  except Exception as e:anotar('Parei de conferir os possíveis reseeds ('+trocas.explicar(e)+')')
  finally:vida.update(mao='',conferindo='');mao.release()
  acervo['proxima']=0
 threading.Thread(target=fazer,daemon=True).start()
def observar(nome,chave,texto):
 """Anota uma vez o que a automação faria."""
 if observado.get(nome)!=chave:observado[nome]=chave;anotar('Só observando: '+texto)
def falhar(nome,chave,texto):
 if observado.get(nome)!=chave:observado[nome]=chave;anotar(texto[0].upper()+texto[1:])
def cuidar(agora):
 m=modos();vida['discos']=discos=situacao_dos_discos()
 for v in [v for v in tentativas if v!='parados' and v not in discos]:del tentativas[v]
 def pode(alvo):
  # No máximo três tentativas, com meia hora entre elas.
  n,quando=tentativas.get(alvo,(0,0))
  if n>=3 or agora-quando<leitura.INTERVALO:return False
  tentativas[alvo]=(n+1,agora);return True
 for v,d in discos.items():
  if d['estado']=='fora':tentativas.pop(v,None);continue
  nome='disco' if d['estado']=='voltou' else 'reinicio'
  # Reiniciar só faz sentido se a retomada também estiver ligada.
  modo=m[nome] if nome=='disco' or m['disco']=='ligada' else min(m['disco'],m[nome],key=('desligada','observar','ligada').index)
  if modo=='ligada':
   if not vida['mao'] and pode(v):executar(v)
  elif modo=='observar':observar(nome,v,('retomaria ' if nome=='disco' else 'reiniciaria o qBittorrent e retomaria ')+f'{n_torrents(d["n"])} do disco {v}')
 parados=read('torrents.json',{}).get('data',{}).get('parados',[])
 if not parados:tentativas.pop('parados',None)
 elif m['parados']=='ligada':
  if not vida['mao'] and pode('parados'):executar('parados')
 elif m['parados']=='observar':observar('parados',sorted(parados),f'retomaria {n_torrents(len(parados))} com H&R pendente ou pedido de reseed')
# ---------- torrents removidos pelos sites: ver trocas.py
troca=threading.Lock()
visto_em=dict(at=0)
def cliente_do_site(site):
 t=cfg.tracker(site)
 if not t or t['sistema']!='unit3d':return None
 c=trocas.chave(site)
 if not c:
  if not t['prowlarr']:return None
  raise trocas.Recusado('o Prowlarr não tem a chave deste site')
 return trocas.Site(requests,site,*c)
def bibliotecas():return [r['path'] for a in ('radarr','sonarr') for r in api(a,'rootfolder')]
def frase_troca(p):return {'juntar':'trocaria '+p['title']+' por '+p.get('novo',{}).get('nome','')+', reaproveitando os arquivos','apagar':'apagaria '+p['title']+', que não terminou de baixar','soltar':'tiraria '+p['title']+' do qBittorrent, mantendo os arquivos'}[p['acao']]
def trocar(alvo=None):
 """Planeja e executa. Sem alvo, segue os Ajustes; com alvo, faz só o que você pediu."""
 certos=ruins=0;erro=''
 if alvo:vida['troca_fim']=None
 try:
  q=qlist();raizes=bibliotecas();agora=int(time.time())
  planos=read('trocas.json',{})
  if alvo is None:  # um clique faz só o que estava na tela, nada planejado depois
   planos=trocas.planejar(q,read('torrents.json',{}).get('data',{}).get('removidos',[]),planos,raizes,cliente_do_site,agora,erros=(erros:=[]))
   if erros:falhar('procura',erros,'não consegui procurar versões novas no '+' e no '.join(sites.get(e,e) for e in erros)+'. Os torrents removidos desses sites ficam como estão')
   else:observado.pop('procura',None)
  try:planos.update(trocas.limpar_trocados(q,planos))
  except Exception as e:falhar('limpar',type(e).__name__,'não consegui tirar do qBittorrent os torrents já trocados ('+trocas.explicar(e)+')')
  save('trocas.json',planos)
  m=modos();novos=collections.Counter();vez=set()
  for h in list(planos):
   p=planos[h]
   if p.get('feito') or p['acao'] not in trocas.ACOES:continue
   if alvo is None and m[p['acao']]=='observar' and not p.get('narrado'):p['narrado']=True;novos[p['acao']]+=1
   # Sozinho, não insiste no que falhou: só volta a tentar quando o plano for refeito, um dia depois.
   if h in vez or not (alvo in (h,p['acao']) if alvo else m[p['acao']]=='ligada' and not p.get('falhou')):continue
   vida['trocando']=p.get('novo',{}).get('nome') or p['title']
   mudou,frase=trocas.executar(q,planos,h,raizes,cliente_do_site,int(time.time()),renovar=qlist)
   planos.update(mudou);vez.update(mudou);save('trocas.json',planos)
   if frase:certos+=len(mudou)
   else:ruins+=len(mudou)
   outros=len(mudou)-1
   anotar(frase or 'Não mexi em '+p['title']+(f' e em mais {outros}' if outros else '')+': '+(planos[h].get('falha') or planos[h]['motivo']),p['site'])
  save('trocas.json',planos)
  for k,n in novos.items():anotar('Só observando: '+{'juntar':'trocaria pela versão nova','apagar':'apagaria','soltar':'tiraria do qBittorrent, mantendo os arquivos,'}[k]+' '+n_torrents(n)+(' removido' if n==1 else ' removidos')+' pelos sites')
 except Exception as e:
  erro=trocas.explicar(e);texto='não consegui cuidar dos torrents removidos ('+erro+')'
  if alvo:anotar(texto[0].upper()+texto[1:])
  else:falhar('troca',erro,texto)
 else:observado.pop('troca',None)
 finally:
  vida['trocando']=''
  if alvo:vida['troca_fim']=dict(at=int(time.time()),certos=certos,ruins=ruins,erro=erro)
  troca.release()
  if certos:acervo['proxima']=0  # relê o qBittorrent para a tela refletir o resultado
def rever_troca(alvo):
 """Refaz agora o plano de um torrent que ficou para você conferir."""
 if not troca.acquire(False):raise ValueError('Já estou cuidando dos torrents removidos. Aguarde terminar.')
 planos=read('trocas.json',{});p=planos.get(alvo)
 if not p or p.get('feito') or p['acao']!='conferir':troca.release();raise ValueError('A lista mudou. Atualize a página.')
 p['visto']=0;save('trocas.json',planos)
 threading.Thread(target=trocar,daemon=True).start()
def mandar_trocar(alvo,n):
 quantos=sum(alvo in (h,p['acao']) and p['acao'] in trocas.ACOES and not p.get('feito') for h,p in read('trocas.json',{}).items())
 if not quantos or quantos!=n:raise ValueError('A lista mudou. Confira de novo antes de continuar.')
 if not troca.acquire(False):raise ValueError('Já estou cuidando dos torrents removidos. Aguarde terminar.')
 threading.Thread(target=trocar,args=(alvo,),daemon=True).start()
def cuidar_removidos():
 t=read('torrents.json',{})
 # Uma volta por leitura do qBittorrent, e nunca sobre uma leitura que falhou.
 if t.get('error') or not t.get('at') or t['at']==visto_em['at'] or vida['mao'] or not troca.acquire(False):return
 visto_em['at']=t['at'];threading.Thread(target=trocar,daemon=True).start()
def resumo_trocas(info):
 planos=read('trocas.json',{});norm=trocas.norma
 for d in info.values():
  for m in d.get('messages',[]):
   if m['kind']!='Exclusão':continue
   alvo=norm(m['title']);p=next((p for p in planos.values() if len(norm(p['title']))>12 and norm(re.sub(r'\.(mkv|mp4|avi)$','',p['title'],flags=re.I)) in alvo),None)
   if p:m['feito']=p.get('resultado') or ('Falta você conferir: '+p['motivo'] if p['acao']=='conferir' else 'Aguardando: '+frase_troca(p))
 return sorted(({k:v for k,v in p.items() if k not in ('nova','narrado')} for p in planos.values()),key=lambda p:-(p.get('feito') or 2e9))
acervo=dict(falhas=0,proxima=0)
def atualizar_acervo():
 refresh()
 erros=[n for n,f in (('qBittorrent','torrents.json'),('Radarr e Sonarr','pending.json')) if read(f,{}).get('error')]
 antes=dict(acervo)
 acervo.update(leitura.proxima(antes,'Falha' if erros else 'Conectado',int(time.time())))
 if erros and not antes['falhas']:anotar('Leitura de '+' e '.join(erros)+' falhou. O app vai tentar de novo')
 if antes['falhas'] and not erros:anotar('Acervo voltou a ser lido')
cuidado=dict(quando=0)
def passo(agora):
 """Uma volta do ciclo: dispara o que estiver na hora, um site por vez."""
 if agora>=acervo['proxima'] and not busy.locked():
  acervo['proxima']=agora+leitura.INTERVALO
  threading.Thread(target=atualizar_acervo,daemon=True).start()
 if agora-cuidado['quando']>=60:
  cuidado['quando']=agora
  try:cuidar(agora)
  except Exception as e:falhar('erro',type(e).__name__,'não consegui avaliar os seeds ('+type(e).__name__+')')
  try:avisar(agora)
  except Exception as e:falhar('avisos',type(e).__name__,'não consegui mandar o aviso ao celular ('+type(e).__name__+')')
  try:cuidar_removidos()
  except Exception as e:falhar('troca',type(e).__name__,'não consegui cuidar dos torrents removidos ('+type(e).__name__+')')
  try:levantar_custos(agora)
  except Exception as e:falhar('custos',type(e).__name__,'não consegui ler o custo dos pedidos ('+type(e).__name__+')')
  try:procurar_sozinho(agora)
  except Exception as e:falhar('busca',type(e).__name__,'não consegui preparar a próxima busca de pedidos ('+type(e).__name__+')')
 despachar()
 with gate:
  if 'collect' in active.values():return
  agenda=read('agenda.json',{})
  for site in sites:
   if site in active or not cfg.legivel(site) or not (HOME/(site+'.json')).exists():continue
   quando=agenda.get(site,{}).get('proxima',0)
   if quando is not None and agora>=quando:portal(site,'collect');return
def avisar(agora):
 a=read('ajustes.json',{})
 if not a.get('avisos'):return
 e=state();h=time.localtime(agora);hoje=time.strftime('%Y-%m-%d',h);m=read('avisados.json',{})
 frases,m['itens']=avisos.decidir(avisos.pendencias(e),m.get('itens',{}),agora,h.tm_hour)
 textos=[' '.join(frases)] if frases else []
 if a.get('resumo') and cfg.aviso('resumo_as')<=h.tm_hour<cfg.aviso('resumo_as')+3 and m.get('resumo')!=hoje:
  textos.append('Resumo do dia: '+avisos.resumo(e));m['resumo']=hoje
 for t in textos:avisos.enviar(requests,a['topico'],t,ENDERECO)
 save('avisados.json',m)  # só depois de enviar: se falhar, tenta na próxima volta
def recuperar_buscas():
 """Buscas que estavam em andamento quando o serviço parou."""
 for c in list(checks()):
  if c['result']==pedidos.PUBLICANDO:encerrar_publicacao(c['token'])
  elif c['result']==pedidos.BUSCANDO:c.update(result=pedidos.INCERTO,motivo='A busca foi interrompida');save('check-'+c['token']+'.json',c)
LEITOR=4  # aumenta quando a leitura das listas ou o preenchimento é corrigido
def arrumar_conferencias():
 """Fica só a conferência mais nova de cada título em cada site. As que não concluíram com o leitor antigo saem, para o título ser conferido de novo."""
 vistos=set()
 for c in sorted(checks(),key=lambda c:(not c.get('approved'),-c['criado'])):
  velha=c['result'] in (pedidos.INCERTO,pedidos.RECUSADO) and c.get('leitor',1)<LEITOR
  if not c.get('approved') and ((c['item']['id'],c['site']) in vistos or velha):(HOME/('check-'+c['token']+'.json')).unlink(missing_ok=True)
  else:vistos.add((c['item']['id'],c['site']))
def loop():
 recuperar_buscas()
 try:arrumar_conferencias()
 except Exception as e:anotar('Não consegui arrumar as conferências antigas ('+type(e).__name__+')')
 while True:
  try:
   passo(int(time.time()));vida['erro']=''
  except Exception as e:
   if not vida['erro']:anotar('O ciclo automático encontrou um erro ('+type(e).__name__+') e continuou')
   vida['erro']=type(e).__name__
  vida['ciclo']=int(time.time())
  time.sleep(20)
if __name__=='__main__':
 try:registro=leitura.Registro(HOME/'eventos.db')
 except Exception:registro=None
 cfg.garantir_arquivo()
 nova=acesso.preparar()
 if nova:print('\nTracker Watch: a senha do painel é  '+nova+'\nEla só aparece agora. Para trocar, veja o README.\n',flush=True)
 svc=http.server.ThreadingHTTPServer((ESCUTAR,PORT),Handler)
 print(f'Tracker Watch {cfg.VERSAO} na porta {PORT}',flush=True)
 threading.Thread(target=loop,daemon=True).start();svc.serve_forever()
