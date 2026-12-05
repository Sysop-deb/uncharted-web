import json, os, re, hashlib, time, urllib.parse as U, urllib.request as R, urllib.robotparser as RP, ipaddress, socket, random
from html.parser import HTMLParser
from collections import defaultdict, deque
from difflib import SequenceMatcher
from pathlib import Path
TRACK={'fbclid','gclid','mc_cid','mc_eid'}
def norm(url):
 p=U.urlsplit(url); host=(p.hostname or '').lower().removeprefix('www.'); q=U.urlencode(sorted((k,v) for k,v in U.parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in TRACK)); return host+((':'+str(p.port)) if p.port and p.port not in (80,443) else '')+p.path.rstrip('/')+('?' +q if q else '')
def domain(u): return (U.urlsplit(u).hostname or '').lower().removeprefix('www.')
def safe(u):
 p=U.urlsplit(u)
 if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.port not in (None,80,443): raise ValueError('Unsupported URL')
 if any(not ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(p.hostname,None)): raise ValueError('Non-public address')
class Redirect(R.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  safe(newurl); return super().redirect_request(req,fp,code,msg,headers,newurl)
class Page(HTMLParser):
 def __init__(self): super().__init__(convert_charrefs=True); self.links=[]; self.title=''; self.desc=''; self.canonical=''; self.text=[]; self.skip=0; self.intitle=False; self.href=None; self.anchor=[]
 def handle_starttag(self,t,a):
  a=dict(a)
  if t in ('script','style','nav','footer','header'): self.skip+=1
  if t=='title': self.intitle=True
  if t=='a': self.href=a.get('href'); self.anchor=[]
  if t=='meta' and a.get('name','').lower()=='description': self.desc=a.get('content','')
  if t=='link' and 'canonical' in a.get('rel','').lower().split(): self.canonical=a.get('href','')
 def handle_endtag(self,t):
  if t in ('script','style','nav','footer','header'): self.skip=max(0,self.skip-1)
  if t=='title': self.intitle=False
  if t=='a' and self.href: self.links.append((self.href,' '.join(self.anchor))); self.href=None
 def handle_data(self,d):
  if self.intitle:self.title+=d
  if self.href:self.anchor.append(d.strip())
  if not self.skip:self.text.append(d)
robots={}; opener=R.build_opener(R.ProxyHandler({}),Redirect()); agent='UnchartedWebDiscovery/1.0'; fetched=0; errors=[]
def fetch(u,cap):
 global fetched
 if fetched>=cap:return None
 fetched+=1
 try:
  safe(u); p=U.urlsplit(u); root=p.scheme+'://'+p.netloc
  if root not in robots:
   rp=RP.RobotFileParser(); ru=root+'/robots.txt'
   try:
    with opener.open(R.Request(ru,headers={'User-Agent':agent}),timeout=8) as r:rp.parse(r.read(200000).decode('utf-8','replace').splitlines())
   except R.HTTPError as e:
    if e.code in (404,410):rp.parse([])
    else:raise
   robots[root]=rp
  rp=robots[root]
  if not rp.can_fetch(agent,u):raise ValueError('robots.txt disallows URL')
  time.sleep(max(.3,rp.crawl_delay(agent) or 0))
  with opener.open(R.Request(u,headers={'User-Agent':agent}),timeout=10) as r:
   if 'html' not in r.headers.get('Content-Type',''):return None
   final=r.geturl(); safe(final)
   page=Page(); page.feed(r.read(1500000).decode(r.headers.get_content_charset() or 'utf-8','replace'))
  words=re.findall(r'\w+', ' '.join(page.text).lower()); text=' '.join(words); shingles=set(' '.join(words[i:i+5]) for i in range(len(words)-4)); signature=sorted(hashlib.sha256(s.encode()).hexdigest()[:16] for s in shingles)[:128]
  return dict(url=u,final=final,canonical=U.urljoin(final,page.canonical) if page.canonical else '',title=page.title.strip(),description=page.desc,words=len(words),hash=hashlib.sha256(text.encode()).hexdigest(),signature=signature,links=[(U.urljoin(final,x),a) for x,a in page.links])
 except Exception as e:errors.append({'url':u,'error':str(e)});return None
def entries(db):
 return [dict(kind='website',title=s.get('name',''),url=s['url'],id=s.get('id')) for s in db]+[dict(kind='essay',title=a.get('title',''),url=a['url'],id=s.get('id')) for s in db for a in s.get('articles',[])]
def inspect(rows,pages):
 groups=[]
 for field,fn in [('exact URL',lambda r:r['url']),('URL variant',lambda r:norm(r['url'])),('website hostname',lambda r:domain(r['url']) if r['kind']=='website' else ''),('title',lambda r:re.sub(r'\W+','',r['title'].lower())),('website ID',lambda r:str(r['id']) if r['kind']=='website' and r.get('id') is not None else '')]:
  d=defaultdict(list)
  for r in rows:
   k=fn(r)
   if k:d[k].append(r)
  groups.extend(dict(type=field,entries=v) for v in d.values() if len(v)>1)
 for i,a in enumerate(pages):
  for b in pages[i+1:]:
   reasons=[]
   if norm(a['final'])==norm(b['final']):reasons.append('redirect destination')
   if a['canonical'] and b['canonical'] and norm(a['canonical'])==norm(b['canonical']):reasons.append('canonical')
   if min(a['words'],b['words'])>=100:
    if a['hash']==b['hash']:reasons.append('exact text')
    else:
     x,y=set(a['signature']),set(b['signature']); score=len(x&y)/max(1,len(x|y))
     if score>=.75:reasons.append('possible similar text %.0f%%'%(score*100))
   if reasons:groups.append(dict(type=', '.join(reasons),entries=[{k:p[k] for k in ('url','title')} for p in (a,b)]))
 return groups
BLOCK={'facebook.com','instagram.com','youtube.com','twitter.com','x.com','reddit.com','linkedin.com','amazon.com','github.com','wikipedia.org','google.com','tiktok.com','pinterest.com'}
def main():
 db=json.loads(Path('data/websites.json').read_text(encoding='utf-8')); cfg=json.loads(os.environ['CONFIG']); cap=max(1,min(250,int(cfg.get('cap',50)))); depth=max(1,min(5,int(cfg.get('depth',2)))); mode=cfg.get('mode','discover'); rows=entries(db); known={domain(s['url']) for s in db}; ignored=set(cfg.get('ignored',[])); pages=[]; candidates={}; seen=set(); seeds=[s['url'] for s in db]; source=cfg.get('source','all')
 if source=='random':seeds=random.sample(seeds,min(1,len(seeds)))
 if source=='custom':seeds=[cfg['url']]
 q=deque((u,0,[]) for u in (list(dict.fromkeys(r['url'] for r in rows)) if mode=='deep' else seeds))
 while q and fetched<cap:
  u,d,trail=q.popleft()
  try:k=norm(u)
  except ValueError:continue
  if k in seen:continue
  seen.add(k); p=fetch(u,cap)
  if not p:continue
  pages.append(p); h=domain(p['final'])
  if mode=='deep':continue
  if h not in known and h not in ignored and not any(h==x or h.endswith('.'+x) for x in BLOCK):
   c=candidates.setdefault(h,dict(name=p['title'] or h,url=p['final'],description=p['description'],sources=[],articles=[],score=0)); c['sources']+= [trail] if trail and trail not in c['sources'] else []; c['score']=len(c['sources'])*10+min(20,p['words']//100)
   if p['words']>=350 and p['title'] and norm(p['final'])!=norm(c['url']):c['articles'].append(dict(title=p['title'],url=p['final']))
  links=sorted(p['links'],key=lambda x:not bool(re.search(r'blogroll|links|recommend|bookmark|archive|essays',x[0]+' '+x[1],re.I)))
  for v,a in links[:300]:
   try:
    if U.urlsplit(v).scheme not in ('http','https') or not domain(v) or re.search(r'\.(pdf|jpg|png|zip|svg|mp4|css|js)(\?|$)',v,re.I):continue
    vh=domain(v); nd=d+(vh!=h)
    if nd>depth or vh in ignored or any(vh==x or vh.endswith('.'+x) for x in BLOCK):continue
    if vh!=h and vh not in known:
     c=candidates.setdefault(vh,dict(name=a.strip()[:120] or vh,url=v,description='',sources=[],articles=[],score=0)); path=trail+[p['final']];
     if path not in c['sources']:c['sources'].append(path)
     c['score']=len(c['sources'])*10
    if len(q)<5000:q.append((v,nd,trail+[p['final']] if vh!=h else trail))
   except ValueError:continue
 new=sorted(candidates.values(),key=lambda x:-x['score'])[:1000]; allrows=rows+[dict(kind='website',title=c['name'],url=c['url']) for c in new]; result=dict(mode=mode,fetched=fetched,errors=errors,candidates=new,duplicates=inspect(allrows,pages),remaining=len(q)); Path('rabbit-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__':main()
