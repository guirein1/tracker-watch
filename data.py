from pathlib import Path
import requests,sqlite3,json,os,time,datetime,re,threading,collections,urllib.parse as url,xml.etree.ElementTree as et
from client import qlist
import seeds,trocas,config
os.umask(0o077)
HOME=Path(__file__).resolve().parent
BASE=config.BASE
CFG=BASE/'config'
sites={'capybarabr.com':'CapybaraBR','samaritano.cc':'Samaritano','amigos-share.club':'Amigos Share Club','dirtybytes.net':'DirtyBytes','digitalcore.club':'DigitalCore'}
lock=threading.RLock()
def save(name,value):
 with lock:
  p=HOME/name
  tmp=p.with_name(p.name+f'.{os.getpid()}.tmp')
  tmp.write_text(json.dumps(value,ensure_ascii=False))
  tmp.replace(p)
def read(name,default):
 p=HOME/name
 try:return json.loads(p.read_text())
 except FileNotFoundError:return default
 except ValueError:
  # Arquivo corrompido: guarda uma cópia para análise e segue com o valor padrão.
  try:p.replace(p.with_name(p.name+'.corrompido'))
  except OSError:pass
  return default
def api(a,path,espera=65):
 port={'sonarr':8989,'radarr':7878}[a]
 key=et.parse(CFG/a/'config.xml').findtext('ApiKey')
 r=requests.get(f'http://127.0.0.1:{port}/api/v3/{path}',headers={'X-Api-Key':key},timeout=espera)
 r.raise_for_status()
 return r.json()
def pages(a,p):
 for k in range(1,501):
  v=api(a,p+('&' if '?' in p else '?')+f'page={k}&pageSize=500')
  yield from v['records']
  if k*500>=v['totalRecords']:return
 raise RuntimeError()
def released(d):
 if not d:return False
 return datetime.datetime.fromisoformat(d.replace('Z','+00:00')).timestamp()<=time.time()
def queue(a):
 field='movieId' if a=='radarr' else 'seriesId'
 return {x.get(field) for x in pages(a,'queue')}
def unavailable():
 t=read('torrents.json',{})
 if t.get('error') or time.time()-t.get('at',0)>4200:raise RuntimeError('Fila indisponível')
 return t['data']['volumes']
def candidate(a,m,n=0,eps=None):
 if not m['monitored']:return
 if a=='radarr':
  if m['hasFile'] or not any(released(m.get(k)) for k in ['digitalRelease','physicalRelease']):return
 else:
  if not n or not eps or not any(s['seasonNumber']==n and s['monitored'] for s in m['seasons']):return
 path=m['path'].lower()
 cat='Filmes' if a=='radarr' else 'Doramas' if '/doramas/' in path or m['qualityProfileId'] in config.PERFIS_ORIGINAL else 'Programas de TV' if '/programas de tv/' in path else 'Desenhos' if '/desenhos/' in path or '/novos desenhos animados/' in path else 'Séries'
 return dict(category=cat,genres=sorted(m.get('genres') or []),id=f"{a}-{m['id']}-{n}",app=a,local=m['id'],title=m['title'],original=m.get('originalTitle') or m['title'],year=m.get('year'),season=n,episodes=sorted(set(eps or [])),tmdb=m.get('tmdbId'),tvdb=m.get('tvdbId'),imdb=m.get('imdbId'),profile=m['qualityProfileId'])
def missing(e):
 return e['monitored'] and not e['hasFile'] and e['seasonNumber']>0 and released(e.get('airDateUtc'))
def current(x):
 a=x['app'];i=x['local'];n=x['season']
 if i in queue(a):return
 m=api(a,('movie/' if a=='radarr' else 'series/')+str(i))
 if any(m['path'].startswith(v+'/') for v in unavailable()):return
 if a=='radarr':return candidate(a,m)
 return candidate(a,m,n,[e['episodeNumber'] for e in api(a,f'episode?seriesId={i}') if e['seasonNumber']==n and missing(e)])
def pending():
 blocked=unavailable()
 rows=[]
 for a in ['radarr','sonarr']:
  skip=queue(a)
  if a=='radarr':
   rows.extend(candidate(a,m) for m in api(a,'movie') if m['id'] not in skip and not any(m['path'].startswith(v+'/') for v in blocked))
  else:
   series={s['id']:s for s in api(a,'series') if s['id'] not in skip and not any(s['path'].startswith(v+'/') for v in blocked)}
   groups=collections.defaultdict(list)
   for e in pages(a,'wanted/missing?monitored=true&sortKey=airDateUtc&sortDirection=descending'):
    if e['seriesId'] in series and missing(e):groups[e['seriesId'],e['seasonNumber']].append(e['episodeNumber'])
   rows.extend(candidate(a,series[i],n,eps) for (i,n),eps in groups.items())
 return sorted(filter(None,rows),key=lambda x:(x['app'],x['title'],x['season']))
def existem(q,t):
 try:return seeds.arquivos_ok(q,t)
 except Exception:return False
def torrents():
 q=qlist();out=[];active=[];devendo=[];fora=set();removidos=[];agora=int(time.time())
 antes=read('torrents.json',{}).get('data',{})
 desde={(a['site'],a['title'],a['kind']):a['desde'] for a in antes.get('alerts',[]) if a.get('desde')}
 try:regras=json.loads(config.REGRAS.read_text('utf-8-sig'))
 except (OSError,ValueError):regras=None
 ts=json.load(q('torrents/info'));reseeds=[];avisos_hr=[m['title'] for s in sites for m in read(s+'.json',{}).get('messages',[]) if m.get('secao',m['kind']) in ('Risco','Pré-avisos','H&R')]
 missing=collections.Counter('/'.join(t['content_path'].split('/')[:3]) for t in ts if t['state']=='missingFiles' and t['content_path'].startswith('/mnt/'))
 volumes={v:n for v,n in missing.items() if n>=20}
 disco=lambda t:next((v for v in volumes if t['content_path'].startswith(v+'/')),'')
 for t in ts:
  if not t.get('private'):continue
  hosts=[];saiu=[];site_dele=''
  provado=seeds.confirmado(t['name'],avisos_hr);talvez=t['state'] in seeds.PARADO and seeds.sem_historico(t) and not provado
  for tr in json.load(q('torrents/trackers?hash='+t['hash'])):
   if not tr['url'].startswith(('http','udp')):continue
   host=(url.urlsplit(tr['url']).hostname or '').lower();hosts.append(host)
   site=next((d for d in sites if host==d or host.endswith('.'+d)),host)
   msg=tr['msg'];site_dele=site_dele or site
   kind='Exclusão confirmada' if 'torrent has been deleted' in msg.lower() else 'Não registrado' if re.search('unregistered|not registered|not found|não registrado',msg,re.I) else 'Limite de conexões' if re.search(r'already have \d+ peers|limite de \d+ peers',msg,re.I) else 'Erro de anúncio' if tr['status'] in [4,5] else 'Arquivo ausente' if t['state']=='missingFiles' else 'Parado' if t['state'].startswith('stopped') else ''
   saiu.append((kind,site) if kind in ('Exclusão confirmada','Não registrado') else None)
   if saiu[-1]:fora.add(t['hash'])
   if kind=='Parado' and talvez:continue
   if kind:out.append(dict(site=site,title=t['name'],kind=kind,state=t['state'],volume=disco(t) if kind=='Arquivo ausente' else '',desde=desde.get((site,t['name'],kind),agora)))
   elif tr['status']==2 and t['state'] in ['stalledUP','uploading']:active.append([site,t['name']])
  # Só conta como removido se nenhum dos trackers do torrent ainda o reconhece.
  if saiu and all(saiu) and t['state']!='missingFiles':
   kind,site=saiu[0]
   if kind=='Exclusão confirmada' or agora-desde.get((site,t['name'],kind),agora)>=trocas.CERTEZA:removidos.append(dict(hash=t['hash'],title=t['name'],site=site,kind=kind))
  if talvez and hosts and t['hash'] not in fora:
   reseeds.append(dict(hash=t['hash'],title=t['name'],site=site_dele,arquivos=existem(q,t)))
  if regras and hosts and (provado or not seeds.sem_historico(t)):
   r=seeds.regra(hosts,regras);f=seeds.faltam(t,r,regras)
   if f and t['hash'] not in fora:devendo.append(dict(hash=t['hash'],title=t['name'],site=r.get('nome') or hosts[0],faltam=f,state=t['state'],semeando=t['state'] in seeds.SEMEANDO,confirmado=provado))
 pedidos=[m['title'] for s in sites for m in read(s+'.json',{}).get('messages',[]) if m['kind']=='Reseed']
 return dict(removidos=removidos,reseeds=reseeds,alerts=out,active=active,volumes=volumes,hr=sorted(devendo,key=lambda d:(d['semeando'],d['faltam'])),regras=bool(regras),parados=seeds.retomaveis([t for t in ts if t.get('private')],{d['hash'] for d in devendo},pedidos,fora))
def refresh():
 if not busy.acquire(False):return
 try:
  for name,func in [('torrents',torrents),('pending',pending)]:
   try:save(name+'.json',dict(at=int(time.time()),data=func()))
   except Exception as e:
    d=read(name+'.json',{});d['error']=type(e).__name__;save(name+'.json',d)
 finally:busy.release()
busy=threading.Lock()
