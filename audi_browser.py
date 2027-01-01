"""Experimental browser-based Audi adapter; no guessed private API endpoints."""
import logging, time, re, json, argparse
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup
from portal_sources import jsonld, normalize, STUDENT
LOG=logging.getLogger(__name__)
URL='https://careers.audi.com/desktop.html#/SEARCH/SIMPLE/'
HOSTS={'careers.audi.com','jobs.volkswagen-group.com'}

def candidate_links(html, base):
    out={}
    for a in BeautifulSoup(html,'html.parser').select('a[href]'):
        title=a.get_text(' ',strip=True)
        u=urljoin(base,a['href']); p=urlsplit(u)
        if p.scheme=='https' and p.hostname in HOSTS and u!=base and STUDENT.search(title):
            out[u]=title
    return out

def extract(html,url):
    jobs=[]
    for d in jsonld(BeautifulSoup(html,'html.parser')):
        org=d.get('hiringOrganization') or {}
        if not re.search(r'\baudi\b',org.get('name',''),re.I): continue
        j=normalize(d,url,'Audi')
        if j: j['source']='Audi'; jobs.append(j)
    return jobs

def fetch_audi(interactive=False, diagnostic=False):
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        LOG.warning('Audi: install playwright and Chromium first'); return []
    jobs={}; links={}; responses=set(); deadline=time.monotonic()+180
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=not interactive)
            try:
                page=browser.new_page(); page.set_default_timeout(5000)
                def observe(r):
                    # Only record public endpoint paths, never headers, tokens or query values.
                    p=urlsplit(r.url)
                    if r.request.resource_type in ('xhr','fetch') and p.hostname in HOSTS:
                        responses.add((p.hostname,p.path,r.status))
                page.on('response',observe)
                LOG.info('Audi: opening official JavaScript portal')
                page.goto(URL,wait_until='domcontentloaded',timeout=20000)
                page.wait_for_timeout(5000)
                if interactive:
                    input('In the browser, accept necessary cookies if prompted and display vacancy results. Then press Enter here: ')
                    deadline=time.monotonic()+180
                for i in range(12):
                    if time.monotonic()>deadline: break
                    html=page.content(); links.update(candidate_links(html,page.url))
                    for j in extract(html,page.url): jobs[j['url']]=j
                    LOG.info('Audi: rendered page %d, %d candidate links',i+1,len(links))
                    nxt=page.get_by_role('button',name=re.compile(r'^(next|weiter|nächste(?: seite)?)$',re.I))
                    if not nxt.count(): nxt=page.get_by_role('link',name=re.compile(r'^(next|weiter|nächste(?: seite)?)$',re.I))
                    if not nxt.count() or not nxt.first.is_visible() or not nxt.first.is_enabled(): break
                    nxt.first.click(); page.wait_for_timeout(1500)
                    if page.content()==html: break
                if diagnostic:
                    # Local diagnostic only: endpoint paths/status and public link labels, no cookies or response bodies.
                    Path('audi_diagnostic.json').write_text(json.dumps({'endpoints':[{'host':h,'path':p,'status':s} for h,p,s in sorted(responses)],'candidate_titles':list(links.values()),'page_title':page.title()},ensure_ascii=False,indent=2),encoding='utf-8')
                for i,(u,title) in enumerate(links.items(),1):
                    if i>80 or time.monotonic()>deadline: break
                    LOG.info('Audi: detail %d/%d: %s',i,len(links),title)
                    try:
                        page.goto(u,wait_until='domcontentloaded',timeout=12000); page.wait_for_timeout(800)
                        for j in extract(page.content(),page.url): jobs[j['url']]=j
                    except Error: LOG.warning('Audi: detail unavailable')
            finally: browser.close()
    except Error as e: LOG.warning('Audi browser scan incomplete: %s',type(e).__name__)
    LOG.info('Audi: %d structured student postings; coverage unverified',len(jobs))
    return list(jobs.values())

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--interactive',action='store_true'); p.add_argument('--diagnostic',action='store_true'); a=p.parse_args()
    logging.basicConfig(level=logging.INFO); print(len(fetch_audi(a.interactive,a.diagnostic)))
