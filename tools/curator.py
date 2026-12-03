import json, hashlib, secrets, webbrowser, threading, time, subprocess, shutil, os, re
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, urljoin, urldefrag
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.robotparser import RobotFileParser
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from collections import deque
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'data/websites.json'; TOKEN=secrets.token_urlsafe(24)
UA='UnchartedWebCurator/1.0'; LIMIT=2_000_000

def url(v):
    p=urlsplit(v.strip()); assert p.scheme in ('http','https') and p.hostname and not p.username and not p.password, 'Use an HTTP(S) URL'; return urldefrag(v.strip())[0]
def key(v): return url(v).rstrip('/')
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None
opener=build_opener(NoRedirect())
def fetch(u):
    with opener.open(Request(url(u),headers={'User-Agent':UA}),timeout=8) as r:
        b=r.read(LIMIT+1); assert len(b)<=LIMIT,'Response too large'; return b.decode(r.headers.get_content_charset() or 'utf-8',errors='replace')
class HTML(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.links=[]; self.href=None; self.buf=[]; self.title=''; self.intitle=False; self.article=False; self.feeds=[]
    def handle_starttag(self,t,a):
        a=dict(a)
        if t=='a': self.href=a.get('href'); self.buf=[]
        if t=='title': self.intitle=True
        if t=='article' or (t=='meta' and a.get('property')=='og:type' and a.get('content')=='article'): self.article=True
        if t=='link' and ('rss' in a.get('type','') or 'atom' in a.get('type','')) and a.get('href'): self.feeds.append(a['href'])
    def handle_data(self,d):
        if self.href: self.buf.append(d)
        if self.intitle: self.title+=d
    def handle_endtag(self,t):
        if t=='a' and self.href: self.links.append((self.href,' '.join(' '.join(self.buf).split()))); self.href=None
        if t=='title': self.intitle=False

def scan(start,scope,cap):
    start=url(start); origin=urlsplit(start); base=f'{origin.scheme}://{origin.netloc}'; errors=[]; results={}; visited=set(); q=deque([(start,'page')]); robots=RobotFileParser(); robots.set_url(base+'/robots.txt')
    try: robots.parse(fetch(base+'/robots.txt').splitlines())
    except Exception as e:
        if getattr(e,'code',None) not in (404,410): return {'results':[],'errors':['Cannot verify robots.txt: '+str(e)],'visited':0}
        robots.parse([])
    if scope!='page':
        for s in (robots.site_maps() or [base+'/sitemap.xml']): q.append((s,'xml'))
    def allowed(u):
        try: return urlsplit(url(u)).netloc==origin.netloc and robots.can_fetch(UA,u)
        except Exception: return False
    def add(u,t,source):
        if allowed(u) and not re.search(r'\.(jpg|png|gif|svg|zip|pdf|css|js|mp4|webp)$',urlsplit(u).path,re.I) and key(u)!=key(start): results.setdefault(key(u),{'url':u,'title':t or urlsplit(u).path.strip('/').replace('-',' '),'source':source})
    while q and len(visited)<cap:
        u,kind=q.popleft(); u=urldefrag(u)[0]
        if u in visited or not allowed(u): continue
        visited.add(u)
        try:
            time.sleep(max(.35,robots.crawl_delay(UA) or 0)); raw=fetch(u)
            if kind=='xml':
                tree=ET.fromstring(raw); tag=tree.tag.split('}')[-1]
                for node in tree.iter():
                    n=node.tag.split('}')[-1]
                    if n=='loc' and node.text:
                        v=urljoin(u,node.text.strip())
                        if tag=='sitemapindex': q.append((v,'xml'))
                        else: add(v,'','sitemap')
                    if n in ('item','entry'):
                        title=''; link=''
                        for c in node:
                            k=c.tag.split('}')[-1]
                            if k=='title': title=c.text or ''
                            if k=='link' and c.get('rel','alternate')=='alternate': link=c.get('href') or c.text or ''
                        if link: add(urljoin(u,link),title,'feed')
            else:
                h=HTML(); h.feed(raw)
                if h.article: add(u,h.title,'article markup')
                for href,t in h.links:
                    v=urldefrag(urljoin(u,href))[0]
                    if not allowed(v): continue
                    if t and len(t)>5: add(v,t,'page link')
                    if scope=='crawl' and key(v) in results and len(q)<cap*5: q.append((v,'page'))
                if scope!='page':
                    for f in h.feeds: q.append((urljoin(u,f),'xml'))
        except Exception as e: errors.append(f'{u}: {e}')
    return {'results':list(results.values())[:3000],'errors':errors,'visited':len(visited),'limited':bool(q) or len(results)>3000}

def read():
    raw=DATA.read_bytes(); return {'sites':json.loads(raw),'revision':hashlib.sha256(raw).hexdigest()}
def validate(sites):
    assert isinstance(sites,list),'Expected list'; ids=set(); urls=set()
    for s in sites:
        assert type(s['id']) is int and s['id'] not in ids,'Duplicate/invalid ID'; ids.add(s['id']); k=key(s['url']); assert k not in urls,'Duplicate website URL'; urls.add(k)
        assert s['name'].strip() and s['category'].strip(),'Name and category required'; assert isinstance(s['tags'],list),'Invalid tags'; seen=set()
        for a in s['articles']:
            k=key(a['url']); assert k not in seen and a['title'].strip(),'Duplicate essay or missing title'; seen.add(k)
def save(p):
    old=read(); assert old['revision']==p['revision'],'Database changed on disk. Reload before saving.'; validate(p['sites']); tmp=DATA.with_suffix('.tmp'); tmp.write_text(json.dumps(p['sites'],ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.replace(tmp,DATA); return read()
def git(*args):
    exe=shutil.which('git'); assert exe,'Git CLI not found. Use GitHub Desktop to commit and push.'; r=subprocess.run([exe,*args],cwd=ROOT,capture_output=True,text=True,timeout=60); assert r.returncode==0,r.stderr or r.stdout; return r.stdout
class Handler(BaseHTTPRequestHandler):
    def send(self,obj,status=200,html=False):
        b=obj.encode() if html else json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type','text/html; charset=utf-8' if html else 'application/json'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path=='/': self.send((Path(__file__).with_name('curator.html')).read_text(encoding='utf-8').replace('__TOKEN__',TOKEN),html=True)
        else: self.send({'error':'Not found'},404)
    def do_POST(self):
        try:
            assert self.headers.get('X-Curator-Token')==TOKEN,'Invalid session'; assert int(self.headers.get('Content-Length',0))<10_000_000,'Request too large'; p=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path=='/load': r=read()
            elif self.path=='/save': r=save(p)
            elif self.path=='/scan': r=scan(p['url'],p['scope'],max(1,min(100,int(p['cap']))))
            elif self.path=='/publish':
                assert not git('diff','--cached','--name-only').strip(),'Other staged changes exist; use GitHub Desktop.'; assert git('branch','--show-current').strip()=='main','Switch to main first.'
                if git('status','--porcelain','--','data/websites.json').strip(): git('add','--','data/websites.json'); git('commit','-m','Update curated websites and essays','--','data/websites.json')
                r={'message':git('push','origin','main') or 'Push completed. Check GitHub Pages Actions.'}
            else: raise ValueError('Unknown action')
            self.send(r)
        except Exception as e: self.send({'error':str(e)},400)
if __name__=='__main__':
    assert DATA.exists(),'Place tools inside the repository containing data/websites.json'; server=HTTPServer(('127.0.0.1',8765),Handler); print('Curator: http://127.0.0.1:8765 — Ctrl+C to stop'); threading.Timer(.5,lambda:webbrowser.open('http://127.0.0.1:8765')).start(); server.serve_forever()
