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
    p=urlsplit(url(u))
    import socket, ipaddress
    assert p.port in (None,80,443), 'Only standard web ports allowed'
    assert all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(p.hostname,p.port or (443 if p.scheme=='https' else 80))), 'Non-public host blocked'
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
            time.sleep(max(.5,min(10,robots.crawl_delay(UA) or 0))); raw=fetch(u)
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


if __name__=='__main__':
    import sys
    result=scan(os.environ['TARGET'],os.environ['SCOPE'],max(1,min(100,int(os.environ['CAP']))))
    Path('discovery-result.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
