import json, pathlib, time, argparse, re, html, io
from urllib.parse import unquote
import unicodedata, hashlib
import requests
from PIL import Image
P=pathlib.Path('.'); M=P/'manifest.json'; m=json.loads(M.read_text()); targets=json.loads((P/'targets.json').read_text()); (P/'images').mkdir(exist_ok=True)
a=argparse.ArgumentParser(); a.add_argument('--limit',type=int,default=20); a.add_argument('--retry',action='store_true'); a.add_argument('--contact',required=True); args=a.parse_args()
s=requests.Session(); s.headers['User-Agent']='KidsPhotoLibrary/1.4 ('+args.contact+')'
def api(host,**kw):
 r=s.get('https://'+host+'/w/api.php',params=dict(format='json',formatversion=2,**kw),timeout=35); r.raise_for_status(); return r.json()
def clean(x): return html.unescape(re.sub('<[^>]+>','',x or ''))
def norm(x):
 return unicodedata.normalize('NFC',unquote(x or '').replace('_',' ')).removeprefix('File:').strip().casefold()
def candidates(t):
 title=t['name']; country=t.get('country_en',t['country']); country='' if country in ('世界','World','global') else country; query=t.get('search_en'); names=[]
 # Festivals and explicit corrections must not use generic article images.
 if not query and t['category']!='festival':
  try:
   page=api('ja.wikipedia.org',action='query',titles=title,redirects=1,prop='pageprops|pageimages',piprop='name',pilicense='free')['query']['pages'][0]
   pp=page.get('pageprops',{})
   if 'disambiguation' not in pp and pp.get('wikibase_item'):
    e=api('www.wikidata.org',action='wbgetentities',ids=pp['wikibase_item'],props='claims|labels',languages='en')['entities'][pp['wikibase_item']]
    query=e.get('labels',{}).get('en',{}).get('value',title)
    if t['category']=='animal':
     names.extend(c['mainsnak'].get('datavalue',{}).get('value') for c in e.get('claims',{}).get('P18',[])); names.append(page.get('pageimage'))
  except Exception as e: print('article:',e)
 for n in names:
  if isinstance(n,str): yield n
 q=query or title
 for term in dict.fromkeys([q+' '+country if country and country.casefold() not in q.casefold() else q, title+' '+t['country'] if country else title]):
  result=api('commons.wikimedia.org',action='query',list='search',srnamespace=6,srsearch=term,srlimit=15)
  for hit in result['query']['search']: yield hit['title'].removeprefix('File:')

def duplicate(t, name, digest=None):
 for k,v in m.items():
  if k==t['id'] or v.get('status') not in ('approved','review'): continue
  if norm(v.get('title'))==norm(name) or (digest and v.get('sha256')==digest):
   other=target_by_id.get(k,{})
   if t['category']=='animal' and other.get('category')=='animal' and t['name']==other.get('name') and (P/v.get('path','')).is_file(): return 'reuse',v
   return 'block',v
 return None,None

target_by_id={t['id']:t for t in targets}
# Compute hashes in memory only; no changes to existing approval records.
for v in m.values():
 path=P/v.get('path','')
 if path.is_file() and not v.get('sha256'): v['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
def acquire(t,old):
 rejected=set(old.get('rejected',[]))
 if old.get('status')=='missing' and old.get('title'): rejected.add(old['title'])
 seen={norm(n) for n in rejected}
 for name in candidates(t):
  if norm(name) in seen: continue
  seen.add(norm(name))
  if re.search(r'\b(map|logo|flag|icon|diagram|distribution|coat of arms)\b',name.replace('_',' '),re.I): continue
  try:
   info=api('commons.wikimedia.org',action='query',titles='File:'+name,prop='imageinfo',iiprop='url|extmetadata|mime',iiurlwidth=600)['query']['pages'][0]['imageinfo'][0]
   canonical=unquote(info['descriptionurl'].split('File:')[-1]).replace('_',' ')
   if norm(canonical) in {norm(n) for n in rejected}: continue
   action,existing=duplicate(t,canonical)
   if action=='block': continue
   if action=='reuse': return {**existing,'status':'review','rejected':sorted(rejected)}
   md=info['extmetadata']; val=lambda k:clean(md.get(k,{}).get('value','')); lic=val('LicenseShortName'); author=val('Artist'); license_url=val('LicenseUrl')
   if not re.fullmatch(r'CC BY(?:-SA)? [1-4]\.0',lic) or not author or 'no machine-readable author' in author.lower() or not license_url: continue
   if info['mime'] not in ['image/jpeg','image/png','image/webp']: continue
   r=s.get(info.get('thumburl',info['url']),timeout=45); r.raise_for_status(); im=Image.open(io.BytesIO(r.content)); im.thumbnail((600,600)); path='images/'+t['id']+'.webp'; buf=io.BytesIO(); im.convert('RGB').save(buf,'WEBP',quality=80); data=buf.getvalue(); digest=hashlib.sha256(data).hexdigest()
   action,existing=duplicate(t,canonical,digest)
   if action=='block': continue
   if action=='reuse': return {**existing,'status':'review','rejected':sorted(rejected)}
   # Never overwrite a file referenced by another card (including intentional reuse).
   if any(k!=t['id'] and v.get('path')==path for k,v in m.items()): path='images/'+t['id']+'-'+digest[:12]+'.webp'
   (P/path).write_bytes(data)
   return dict(status='review',path=path,source=info['descriptionurl'],author=author,license=lic,license_url=license_url,title=canonical,sha256=digest,rejected=sorted(rejected))
  except Exception as e: print('candidate:',e)
  finally: time.sleep(1)
 return dict(status='missing',reason='no suitable candidate',rejected=sorted(rejected))
queue=[t for t in targets if t['id'] not in m or (args.retry and m[t['id']].get('status')=='missing')]
if args.retry: queue.sort(key=lambda t: 0 if t['id'] in m else 1)
for t in queue[:args.limit]:
 key=t['id']; old=m.get(key,{}); print(key,t['name'],flush=True)
 try: m[key]=acquire(t,old)
 except Exception as e: m[key]={**old,'status':'missing','reason':str(e)[:250]}
 tmp=M.with_suffix('.tmp'); tmp.write_text(json.dumps(m,ensure_ascii=False,indent=2)); tmp.replace(M); time.sleep(2)
