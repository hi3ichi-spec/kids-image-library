import json, pathlib, time, argparse, re, html, io
import requests
from PIL import Image
P=pathlib.Path('.'); M=P/'manifest.json'; m=json.loads(M.read_text()); targets=json.loads((P/'targets.json').read_text()); (P/'images').mkdir(exist_ok=True)
a=argparse.ArgumentParser(); a.add_argument('--limit',type=int,default=20); a.add_argument('--retry',action='store_true'); a.add_argument('--contact',required=True); args=a.parse_args()
s=requests.Session(); s.headers['User-Agent']='KidsPhotoLibrary/1.1 ('+args.contact+')'
def api(host,**kw):
 r=s.get('https://'+host+'/w/api.php',params=dict(format='json',formatversion=2,**kw),timeout=35); r.raise_for_status(); return r.json()
def clean(x): return html.unescape(re.sub('<[^>]+>','',x or ''))
overrides={'sg-2':('海南鶏飯','Hainanese chicken rice Singapore'),'sg-4':('シンガポールの独立記念日','Singapore National Day Parade')}
def candidates(t):
 title,query=overrides.get(t['id'],(t['name'],t['name']+' '+t['country']))
 names=[]
 try:
  page=api('ja.wikipedia.org',action='query',titles=title,redirects=1,prop='pageprops|pageimages',piprop='name',pilicense='free')['query']['pages'][0]
  pp=page.get('pageprops',{})
  if 'disambiguation' not in pp:
   if pp.get('wikibase_item'):
    e=api('www.wikidata.org',action='wbgetentities',ids=pp['wikibase_item'],props='claims|labels',languages='en')['entities'][pp['wikibase_item']]
    names.extend(c['mainsnak'].get('datavalue',{}).get('value') for c in e.get('claims',{}).get('P18',[]))
    if t['id'] not in overrides: query=e.get('labels',{}).get('en',{}).get('value',title)+' '+t['country']
   names.append(page.get('pageimage'))
 except Exception as e: print('article:',e)
 for n in names:
  if n: yield n
 for q in dict.fromkeys([query,title+' '+t['country']]):
  result=api('commons.wikimedia.org',action='query',list='search',srnamespace=6,srsearch=q,srlimit=12)
  for hit in result['query']['search']: yield hit['title'].removeprefix('File:')

def acquire(t,old):
 rejected=set(old.get('rejected',[]))
 if old.get('status')=='missing' and old.get('title'): rejected.add(old['title'])
 seen=set(rejected)
 for name in candidates(t):
  if name in seen: continue
  seen.add(name)
  if re.search(r'\b(map|logo|flag|icon|diagram|distribution|coat of arms)\b',name,re.I): continue
  try:
   info=api('commons.wikimedia.org',action='query',titles='File:'+name,prop='imageinfo',iiprop='url|extmetadata|mime',iiurlwidth=600)['query']['pages'][0]['imageinfo'][0]
   md=info['extmetadata']; val=lambda k:clean(md.get(k,{}).get('value','')); lic=val('LicenseShortName'); author=val('Artist'); license_url=val('LicenseUrl')
   if not re.fullmatch(r'CC BY(?:-SA)? [1-4]\.0',lic) or not author or not license_url: continue
   if info['mime'] not in ['image/jpeg','image/png','image/webp']: continue
   r=s.get(info.get('thumburl',info['url']),timeout=45); r.raise_for_status(); im=Image.open(io.BytesIO(r.content)); im.thumbnail((600,600)); path='images/'+t['id']+'.webp'; im.convert('RGB').save(path,'WEBP',quality=80)
   return dict(status='review',path=path,source=info['descriptionurl'],author=author,license=lic,license_url=license_url,title=name,rejected=sorted(rejected))
  except Exception as e: print('candidate:',e)
  finally: time.sleep(1)
 return dict(status='missing',reason='no suitable candidate',rejected=sorted(rejected))
queue=[t for t in targets if t['id'] not in m or (args.retry and m[t['id']].get('status')=='missing')]
if args.retry: queue.sort(key=lambda t: 0 if t['id'] in m else 1)
for t in queue[:args.limit]:
 key=t['id']; old=m.get(key,{}); print(key,t['name'],flush=True)
 try: m[key]=acquire(t,old)
 except Exception as e: m[key]={**old,'status':'missing','reason':str(e)[:250]}
 M.write_text(json.dumps(m,ensure_ascii=False,indent=2)); time.sleep(2)
