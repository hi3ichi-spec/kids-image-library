import json, pathlib, time, argparse, re, html, io
import requests
from PIL import Image
P=pathlib.Path('.'); M=P/'manifest.json'; m=json.loads(M.read_text()); targets=json.loads((P/'targets.json').read_text()); (P/'images').mkdir(exist_ok=True)
a=argparse.ArgumentParser(); a.add_argument('--limit',type=int,default=20); a.add_argument('--retry',action='store_true'); a.add_argument('--contact',required=True); args=a.parse_args()
s=requests.Session(); s.headers['User-Agent']='KidsPhotoLibrary/1.0 ('+args.contact+')'
def api(host,**kw):
 r=s.get('https://'+host+'/w/api.php',params=dict(format='json',formatversion=2,**kw),timeout=35); r.raise_for_status(); return r.json()
def clean(x): return html.unescape(re.sub('<[^>]+>','',x or ''))
for t in [t for t in targets if t['id'] not in m or (args.retry and m[t['id']]['status']=='missing')][:args.limit]:
 key=t['id']; print(key,t['name'],flush=True)
 try:
  q=api('ja.wikipedia.org',action='query',titles=t['name'],redirects=1,prop='pageprops|pageimages',piprop='name',pilicense='free'); page=q['query']['pages'][0]; pp=page.get('pageprops',{}); name=page.get('pageimage')
  if pp.get('wikibase_item'):
   entity=api('www.wikidata.org',action='wbgetentities',ids=pp['wikibase_item'],props='claims')['entities'][pp['wikibase_item']]; claims=entity.get('claims',{}).get('P18',[]); name=claims[0]['mainsnak'].get('datavalue',{}).get('value',name) if claims else name
  if not name or 'disambiguation' in pp: raise ValueError('no exact article image')
  info=api('commons.wikimedia.org',action='query',titles='File:'+name,prop='imageinfo',iiprop='url|extmetadata|mime',iiurlwidth=600)['query']['pages'][0]['imageinfo'][0]; md=info['extmetadata']; val=lambda k:clean(md.get(k,{}).get('value','')); lic=val('LicenseShortName'); author=val('Artist'); source=info['descriptionurl']; license_url=val('LicenseUrl')
  if not (lic in ['Public domain','CC0','CC0 1.0'] or re.fullmatch(r'CC BY(?:-SA)? [1-4]\.0',lic)) or not author or not license_url: raise ValueError('license or author not accepted')
  if info['mime'] not in ['image/jpeg','image/png','image/webp']: raise ValueError('not raster photo')
  r=s.get(info.get('thumburl',info['url']),timeout=45); r.raise_for_status(); im=Image.open(io.BytesIO(r.content)); im.thumbnail((600,600)); path='images/'+key+'.webp'; im.convert('RGB').save(path,'WEBP',quality=80)
  m[key]=dict(status='review',path=path,source=source,author=author,license=lic,license_url=license_url,title=name,article=page.get('title'))
 except Exception as e: m[key]=dict(status='missing',reason=str(e)[:250])
 M.write_text(json.dumps(m,ensure_ascii=False,indent=2)); time.sleep(2)
