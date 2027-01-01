"""V16.3 Helmholtz Munich production adapter and standalone diagnostic."""
import argparse, json, re, time, unittest, os, logging, tempfile
from pathlib import Path
from html import unescape
from urllib.parse import quote, unquote
from datetime import date, datetime
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

VERSION = '16.3'
MUNICH = 'https://www.helmholtz-munich.de/en/career/jobs'
MUNICH_DE = 'https://www.helmholtz-munich.de/karriere/stellenangebote'
AI = 'https://www.helmholtz.ai/latest/careers/'
EML = 'https://www.eml-munich.de/jobs'
GROUPS = ['https://www.helmholtz-munich.de/en/eml', 'https://www.helmholtz-munich.de/en/iml', 'https://www.helmholtz-munich.de/en/epi/research-groups/exposomics']
HOSTS = {'www.helmholtz-munich.de','www.helmholtz.ai','www.eml-munich.de','jobs.helmholtz-muenchen.de','recruiting.fz-juelich.de'}
BITE_HOSTS = {'static.b-ite.com','cs-assets.b-ite.com','jobs.b-ite.com'}
UA = 'ThesisAssistant/16.3'
MASTER = r"\b(?:master(?:['’]s)?\s*(?:thesis|student|arbeit|abschlussarbeit)|masterand\w*|m\.sc\.)"
BACHELOR = r"\b(?:bachelor\s*(?:thesis|arbeit)|bachelorand\w*)"
STUDENT = r'\b(?:working student|werkstudent\w*|student assistant|hiwi|studentische hilfskraft|internship|praktik\w*|abschlussarbeit|thesis)\b'
PRO = r'\b(?:ph\.?d\.?|postdoc\w*|doctoral|doktorand\w*|principal investigator)\b'

def clean(s): return ' '.join(s.split())
def matches(p,s): return bool(re.search(p,s,re.I))
def evidence(p,s): return [clean(x)[:350] for x in re.split(r'\n+|(?<=[.!?])\s+',s) if matches(p,x)][:5]
def canonical(base, href):
    p=urlsplit(urljoin(base,unescape(href)))
    if p.scheme!='https' or p.hostname not in HOSTS or p.netloc!=p.hostname: return None
    path=p.path.rstrip('/') if re.fullmatch(r'/jobposting/[a-fA-F0-9]{40,64}/?',p.path) else p.path
    return urlunsplit((p.scheme,p.netloc,path,'' if path.startswith('/jobposting/') else p.query,''))
def browser_resource_allowed(url, method, kind):
    p=urlsplit(url)
    if p.scheme!='https' or p.netloc!=p.hostname: return False
    if p.hostname=='jobs.b-ite.com':
        return method in ('GET','POST','OPTIONS') and kind in ('xhr','fetch','other') and p.path=='/api/v1/postings/search'
    if p.hostname=='static.b-ite.com':
        return method=='GET' and kind=='script' and p.path.startswith('/jobs-api/') and p.path.endswith('.js')
    if p.hostname=='cs-assets.b-ite.com':
        return method=='GET' and kind in ('script','stylesheet') and '/jobs-api/' in p.path and p.path.endswith(('.js','.css'))
    return method=='GET' and kind not in ('image','media','font','websocket') and bool(canonical(url,url))

def degree(title, body=''):
    if matches(PRO,title): return 'excluded_program'
    if matches(MASTER,title) or matches(r'bachelor\s*/\s*master\s+thesis',title): return 'master_eligible'
    if matches(BACHELOR,title): return 'bachelor_only'
    if not matches(STUDENT,title): return 'excluded_program'
    if matches(r'(?:completed|abgeschlossen\w*)\s+(?:a\s+)?(?:master|hochschulstudium)|master.s degree (?:is )?required',body): return 'completed_degree_review'
    return 'master_eligible' if matches(MASTER,body) else 'unknown'
def parse_date(s):
    for fmt in ('%Y-%m-%d','%d.%m.%Y'):
        try: return datetime.strptime(s[:10],fmt).date().isoformat()
        except ValueError: pass
    return None

def metadata(title, body, posted=None, deadline=None):
    unpaid=evidence(r'\b(?:unpaid|not remunerated|not paid|unvergütet|keine vergütung|nicht vergütet)\b',body)
    paid=evidence(r'\b(?:paid internship|paid position|paid thesis|hourly wage|stundenlohn|vergütung beträgt|salary of|remuneration of|fair remuneration|we will pay you|reasonable remuneration|appropriate remuneration)\b',body)
    d=degree(title,body)
    end=parse_date(deadline or '')
    closed=bool(end and end<date.today().isoformat()) or matches(r'\b(?:position has been filled|applications are closed|stelle ist vergeben)\b',body)
    return dict(degree_status=d,degree_check_required=d!='master_eligible',payment_status='unpaid' if unpaid else 'paid_stated' if paid else 'unknown',payment_evidence=unpaid+paid,financial_bonus=0,industry_evidence=evidence(r'\b(?:industry partner|industrial partner|industriepartner|in collaboration with (?:the company|industry)|in cooperation with (?:the company|industry))\b',body),publication_date=parse_date(posted or ''),application_deadline=end,start_evidence=evidence(r'\b(?:start date|starting date|starting from|as soon as possible|ab sofort|zum nächstmöglichen zeitpunkt|beginn|eintrittstermin)\b',body),availability_status='closed' if closed else 'unconfirmed')

def discover(url, html):
    soup=BeautifulSoup(html,'html.parser'); root=soup.find('main') or soup
    found={}; external=[]
    for a in root.select('a[href]'):
        title=clean(a.get_text(' ',strip=True)); href=a['href']; u=canonical(url,href)
        if degree(title) in ('excluded_program','bachelor_only'): continue
        if u and re.fullmatch(r'/jobposting/[a-fA-F0-9]{40,64}/?',urlsplit(u).path): found[u]=title
        elif u and urlsplit(u).hostname=='www.helmholtz-munich.de' and re.search(r'/(?:job|jobs|stellenangebot|stellenangebote)/[^/]+',urlsplit(u).path) and u not in (MUNICH,MUNICH_DE): found[u]=title
        elif url==AI and href.startswith(('https://','http://')): external.append({'title':title,'url':urljoin(url,unescape(href)),'status':'external_or_unverified_review'})
    return found,external

def group_review(url,html):
    soup=BeautifulSoup(html,'html.parser'); root=soup.find('main') or soup
    out=[]
    for img in root.select('img[alt]'):
        alt=clean(img['alt'])
        if matches(r'thesis proposal|hiwi position|master thesis|internship position',alt):
            out.append({'url':url,'title':alt,'image_url':urljoin(url,img.get('src','')) if img.get('src') else None,'status':'image_advertisement_review','availability_status':'unconfirmed'})
    if url!=EML:
        for p in root.select('p'):
            t=clean(p.get_text(' ',strip=True))
            if matches(r'(?:master.{0,15}thes|masterarbeit)',t) and matches(r'\b(?:apply|contact|welcome|available|open to)\b',t):
                out.append({'url':url,'evidence':t[:350],'status':'research_enquiry_review'})
    return out

def parse_detail(url,html,hint,production=False):
    soup=BeautifulSoup(html,'html.parser'); root=soup.find('main') or soup.find('article') or soup.body or soup
    for el in root.select('nav,footer,header,script,style,form'): el.decompose()
    title=clean(root.h1.get_text(' ',strip=True)) if root.h1 else hint
    body=root.get_text('\n',strip=True); posted=deadline=None
    # JSON-LD only from the original document; never use page update dates.
    for script in BeautifulSoup(html,'html.parser').select('script[type="application/ld+json"]'):
        try: obj=json.loads(script.string or '')
        except (ValueError,TypeError): continue
        queue=obj if isinstance(obj,list) else [obj]
        for x in list(queue):
            if isinstance(x,dict) and isinstance(x.get('@graph'),list): queue.extend(x['@graph'])
        for x in queue:
            if isinstance(x,dict) and x.get('@type')=='JobPosting':
                posted=x.get('datePosted'); deadline=x.get('validThrough')
                if isinstance(x.get('title'),str): title=clean(x['title'])
    for label,key in [(r'(?:published on|date posted|veröffentlicht am)','posted'),(r'(?:application deadline|bewerbungsfrist)','deadline')]:
        m=re.search(label+r'\s*:?\s*(\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})',body,re.I)
        if m:
            if key=='posted' and not posted: posted=m[1]
            if key=='deadline' and not deadline: deadline=m[1]
    result=metadata(title,body,posted if isinstance(posted,str) else None,deadline if isinstance(deadline,str) else None)
    status='candidate_review' if len(body)>=150 and result['degree_status'] in ('master_eligible','unknown') and result['availability_status']!='closed' else 'excluded_or_incomplete'
    return dict(url=url,title=title,description_length=len(body),status=status,**result, **({"description":body} if production else {}))

class Client:
    def __init__(self): self.session=requests.Session(); self.session.headers['User-Agent']=UA; self.rules={}; self.last=0; self.start=time.monotonic()
    def raw(self,url,delay=2):
        if time.monotonic()-self.start>300: raise RuntimeError('soft budget reached')
        time.sleep(max(0,delay-(time.monotonic()-self.last)))
        try:
            with self.session.get(url,timeout=(5,15),allow_redirects=False,stream=True) as r:
                if r.status_code!=200: raise RuntimeError(f'HTTP {r.status_code}')
                chunks=[]; size=0
                for chunk in r.iter_content(65536):
                    size+=len(chunk)
                    if size>5_000_000: raise RuntimeError('response too large')
                    chunks.append(chunk)
                    if time.monotonic()-self.start>300: raise RuntimeError('soft budget reached')
                return b''.join(chunks).decode(r.encoding or 'utf-8',errors='replace')
        finally: self.last=time.monotonic()
    def permission(self,url):
        if canonical(url,url)!=url and not any(browser_resource_allowed(url,m,k) for m,k in [('GET','script'),('GET','stylesheet'),('POST','xhr')]): raise RuntimeError('URL not allowed')
        host=urlsplit(url).hostname
        if host not in self.rules:
            text=self.raw('https://'+host+'/robots.txt')
            if not re.search(r'^\s*user-agent\s*:',text,re.I|re.M): raise RuntimeError('robots rules unavailable')
            rp=RobotFileParser(); rp.parse(text.splitlines()); self.rules[host]=rp
        rp=self.rules[host]
        if not rp.can_fetch(UA,url): raise RuntimeError('robots disallows URL')
        delay=max(2,rp.crawl_delay(UA) or 0)
        rate=rp.request_rate(UA)
        if rate and rate.requests: delay=max(delay,rate.seconds/rate.requests)
        if delay>60: raise RuntimeError('crawl delay exceeds budget')
        return delay
    def get(self,url):
        return self.raw(url,self.permission(url))

def external_key(url):
    p=urlsplit(unescape(url)); path=quote(unquote(p.path),safe="/%:@-._~")
    m=re.search(r'/([0-9]+)-(?:en_GB|de_DE|en_US)/?$',path)
    if p.hostname=='jobs.dlr.de' and m: return 'dlr:'+m[1]
    return urlunsplit((p.scheme,p.netloc,path.rstrip('/'),p.query,''))

def page_evidence(html):
    soup=BeautifulSoup(html,'html.parser'); root=soup.find('main') or soup
    rows=[clean(x.get_text(' ',strip=True)) for x in root.select('tr')]
    controls=[clean(x.get_text(' ',strip=True) or x.get('aria-label','')) for x in root.select('button, [role=button], a[rel=next]')]
    containers=[x for x in root.select('[class], [id]') if matches(r'job|vacanc|stellenangebot|recruit', ' '.join(x.get('class',[]))+' '+x.get('id',''))]
    return dict(consent_hint=matches(r'cookie|einwilligung|consent',soup.get_text(' ',strip=True)),navigation_controls=[x[:100] for x in controls if matches(r'next|weiter|nächste|mehr|load more|seite',x)][:20],vacancy_container_count=len(containers),table_rows=len(rows),student_rows=[x[:350] for x in rows if degree(x) in ('master_eligible','unknown')][:40],iframe_count=len(root.select('iframe')),script_count=len(soup.select('script')),iframe_urls=[urljoin(MUNICH,x['src']) for x in root.select('iframe[src]')][:10])


def rendered_discovery(client, url, visible=False, portal_only=False):
    """Observe public GET and documented read-only BITE search traffic; no replay or challenge handling."""
    from playwright.sync_api import sync_playwright
    client.permission(url)
    observed=[]; denied=[]; failures=[]; pages=[]; found={}; seen=set(); resources=[]; failed=[]; blocked_requests=[]; stop_reason="page_limit"; console_errors=[]; row_records=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=not visible)
        try:
            context=browser.new_context(user_agent=UA,service_workers='block',accept_downloads=False)
            def route_request(route):
                req=route.request; u=req.url
                if not browser_resource_allowed(u,req.method,req.resource_type) or (portal_only and urlsplit(u).hostname not in MUNICH_HOSTS | BITE_HOSTS):
                    if len(blocked_requests)<100: blocked_requests.append(dict(host=urlsplit(u).hostname, resource_type=req.resource_type, method=req.method, path=safe_path(u), reason='method_or_resource_or_host_policy'))
                    route.abort(); return
                if failures or denied:
                    route.abort(); return
                try:
                    delay=client.permission(u)
                    time.sleep(max(0,delay-(time.monotonic()-client.last)))
                    if time.monotonic()-client.start>300: raise RuntimeError('soft budget reached')
                    client.last=time.monotonic(); route.continue_()
                except Exception:
                    denied.append(urlsplit(u).hostname); route.abort()
            context.route('**/*',route_request)
            page=context.new_page()
            def response(resp):
                if resp.status in (401,403,429): failures.append(resp.status)
                if len(resources)<150: resources.append(dict(host=urlsplit(resp.url).hostname, resource_type=resp.request.resource_type,status=resp.status))
                if resp.request.resource_type in ('xhr','fetch') and len(observed)<100:
                    q=urlsplit(resp.url)
                    observed.append(dict(host=q.hostname,path=safe_path(resp.url),status=resp.status,method=resp.request.method))
            page.on('response',response)
            page.on('pageerror',lambda e: console_errors.append('pageerror') if len(console_errors)<50 else None)
            page.on('console',lambda msg: console_errors.append('console_error') if msg.type=='error' and len(console_errors)<50 else None)
            def request_failed(req):
                if len(failed)<100: failed.append(dict(host=urlsplit(req.url).hostname,resource_type=req.resource_type,reason='request_failed'))
            page.on('requestfailed',request_failed)
            resp=page.goto(url,wait_until='domcontentloaded',timeout=30000)
            if not resp or resp.status!=200: raise RuntimeError('browser navigation failed')
            for i in range(10):
                if portal_only:
                    # Wait for the observed results header and linked rows, not just DOMContentLoaded.
                    for _ in range(20):
                        if failures or denied or time.monotonic()-client.start>270: break
                        if portal_rows(url,page.content()): break
                        page.wait_for_timeout(1000)
                else: page.wait_for_timeout(10000 if visible else 5000)
                if failures or denied: stop_reason="restriction_or_permission_failure"; break
                html=page.content(); links,_=discover(url,html); info=page_evidence(html)
                if portal_only:
                    rows=portal_rows(url,html); row_records.extend(rows)
                    links={x['url']:x['title'] for x in rows if x['eligible'] and x['allowed']}
                    info['filters']=filter_evidence(html)
                    info['vacancy_rows']=len(rows)
                    if not rows:
                        pages.append(info); stop_reason='vacancy_rows_not_rendered'; break
                signature=(tuple(sorted(links)),tuple(info['student_rows']),info['table_rows'])
                if signature in seen: stop_reason="repeated_page"; break
                seen.add(signature); found.update(links); pages.append(info)
                nxt=page.locator('a[rel=next], button[aria-label="Next"], button[aria-label="Nächste Seite"], a[aria-label="Next"], a[aria-label="Nächste Seite"]')
                if nxt.count()!=1 or not nxt.first.is_visible() or not nxt.first.is_enabled(): stop_reason="no_unique_enabled_next"; break
                if time.monotonic()-client.start>270: stop_reason="budget"; break
                nxt.first.click(timeout=5000)
            return found,dict(pages=pages,public_requests=observed,denied_hosts=sorted(set(denied)),restriction_statuses=failures,coverage_verified=False,resources=resources,failed_resources=failed,blocked_requests=blocked_requests,stop_reason=stop_reason,visible=visible,console_errors=console_errors,row_records=row_records)
        finally: browser.close()

def legacy_diagnostic(confirmed=False, client=None, browser=False, visible=False, juelich_only=False):
    starts=[AI] if juelich_only else [MUNICH_DE,MUNICH,AI,EML]+GROUPS
    r=dict(version=VERSION,detail_requests=[],errors=[],pages=[],candidates=[],samples=[],research_review=[],external_review=[],coverage_verified=False,access_permission_verified=False,access_confirmation='user_confirmed' if confirmed else 'not_confirmed',unprocessed=0,planned_pages=len(starts),unprocessed_pages=len(starts))
    if not confirmed: r['errors'].append('Access not confirmed; no requests made'); return r
    c=client or Client(); found={}; external={}; blocked=set()
    def failure(url,e):
        r['errors'].append(dict(url=url,type=type(e).__name__,message=str(e)[:200]))
        # Only a missing individual page permits further requests to that host.
        if str(e)!='HTTP 404': blocked.add(urlsplit(url).hostname)
    for url in starts:
        if urlsplit(url).hostname in blocked:
            r['pages'].append(dict(url=url,status='skipped_host_failure')); continue
        try:
            html=c.get(url); links,ext=discover(url,html); found.update(links)
            for x in ext:
                key=external_key(x['url']); x['url']=quote(unescape(x['url']),safe=":/?&=%#@+;,-._~")
                x['already_integrated']=key.startswith('dlr:'); external.setdefault(key,x)
            review=group_review(url,html) if url in [EML]+GROUPS else []
            r['research_review'].extend(review)
            r['pages'].append(dict(url=url,links=len(links),research_review=len(review),status='discovery_unverified' if not links else 'links_found',**page_evidence(html)))
        except Exception as e:
            failure(url,e); r['pages'].append(dict(url=url,status='failed'))
    # Promote only explicitly discovered Jülich advertisements, never DLR duplicates.
    for x in external.values():
        u=canonical(AI,x['url'])
        if u and urlsplit(u).hostname=='recruiting.fz-juelich.de' and re.fullmatch(r'/jobposting/[a-fA-F0-9]{40,64}',urlsplit(u).path):
            found.setdefault(u,x['title'])
            x['status']='queued_detail'
        elif urlsplit(x['url']).hostname=='recruiting.fz-juelich.de':
            r['detail_requests'].append(dict(url=x['url'],status='skipped_invalid_detail_url'))
    if juelich_only:
        found={u:t for u,t in found.items() if urlsplit(u).hostname=='recruiting.fz-juelich.de'}
    attempted=set()
    def process(url,hint):
        attempted.add(url)
        entry=dict(url=url,status='attempted'); r['detail_requests'].append(entry)
        if urlsplit(url).hostname in blocked:
            entry['status']='skipped_host_failure'; return
        try:
            sample=parse_detail(url,c.get(url),hint); r['samples'].append(sample); entry['status']=sample['status']
        except Exception as e:
            entry['status']='failed'; failure(url,e)
    for url,hint in list(found.items())[:40]:
        if urlsplit(url).hostname=='recruiting.fz-juelich.de': process(url,hint)
    if browser and not juelich_only and urlsplit(MUNICH_DE).hostname not in blocked:
        try:
            links,report=rendered_discovery(c,MUNICH_DE,visible); found.update(links); r['browser']=report
            if report['restriction_statuses'] or report['denied_hosts']: blocked.add(urlsplit(MUNICH_DE).hostname)
        except Exception as e: failure(MUNICH_DE,e)
    for url,hint in found.items():
        if len(attempted)>=40: break
        if url not in attempted: process(url,hint)
    for u in found:
        if u not in attempted: r['detail_requests'].append(dict(url=u,status='skipped_detail_limit'))
    states={x['url']:x['status'] for x in r['detail_requests']}
    for x in external.values():
        if x['url'] in states: x['status']=states[x['url']]
    r['external_review']=list(external.values()); r['candidates']=[dict(url=u,title=t) for u,t in found.items()]
    r['unprocessed']=len(found)-len(r['samples']); r['successful_pages']=sum(x['status'] in ('links_found','discovery_unverified') for x in r['pages']); r['unprocessed_pages']=len(starts)-r['successful_pages']; return r

class Tests(unittest.TestCase):
    def test_master(self): self.assertEqual(degree('Master Thesis AI'),'master_eligible')
    def test_mixed(self): self.assertEqual(degree('Bachelor/Master Thesis AI'),'master_eligible')
    def test_bachelor(self): self.assertEqual(degree('Bachelorarbeit AI'),'bachelor_only')
    def test_phd(self): self.assertEqual(degree('PhD Master Thesis AI'),'excluded_program')
    def test_unknown(self): self.assertEqual(degree('Working student AI'),'unknown')
    def test_completed(self): self.assertEqual(degree('Internship AI','completed master degree'),'completed_degree_review')
    def test_payment(self): self.assertEqual(metadata('Master Thesis','unpaid thesis')['payment_status'],'unpaid')
    def test_unknown_payment(self): self.assertEqual(metadata('Master Thesis','great benefits')['payment_status'],'unknown')
    def test_industry(self): self.assertTrue(metadata('Master Thesis','Industry partner: Example GmbH')['industry_evidence'])
    def test_date(self): self.assertEqual(parse_date('2026-12-01T10:00:00'),'2026-12-01')
    def test_bad_date(self): self.assertIsNone(parse_date('2026-02-30'))
    def test_start(self): self.assertTrue(metadata('Master Thesis','Start date: March 2027')['start_evidence'])
    def test_closed(self): self.assertEqual(metadata('Master Thesis','',deadline='2000-01-01')['availability_status'],'closed')
    def test_gate(self): self.assertTrue(legacy_diagnostic()['errors'])
    def test_external(self): self.assertIsNone(canonical(AI,'https://evil.example/jobposting/123'))
    def test_discovery(self):
        u='https://jobs.helmholtz-muenchen.de/jobposting/'+'a'*40
        self.assertEqual(len(discover(AI,f'<a href="{u}">Master Thesis AI</a>'*2)[0]),1)
    def test_image(self): self.assertEqual(group_review(EML,'<img alt="Thesis proposal on AI">')[0]['status'],'image_advertisement_review')
    def test_detail(self):
        h='<script type="application/ld+json">{"@type":"JobPosting","datePosted":"2026-12-01","title":"Master Thesis AI"}</script><main><h1>Master Thesis AI</h1><p>'+('Research methods and experiments. '*10)+'</p></main>'
        self.assertEqual(parse_detail(MUNICH,h,'')['publication_date'],'2026-12-01')
    def test_partial(self):
        class Fake:
            def get(self,u):
                if u==MUNICH_DE: return '<a href="https://jobs.helmholtz-muenchen.de/jobposting/'+'a'*40+'">Master Thesis AI</a>'
                raise RuntimeError('blocked')
        r=legacy_diagnostic(True,Fake()); self.assertEqual(r['unprocessed'],1); self.assertGreaterEqual(len(r['errors']),1)

    def test_external_key(self):
        self.assertEqual(external_key('https://jobs.dlr.de/default/job/Master&apos;s/5345-en_GB'),external_key('https://jobs.dlr.de/job/other/5345-de_DE'))
    def test_table(self):
        self.assertEqual(len(page_evidence('<table><tr><td>Master Thesis AI</td></tr></table>')['student_rows']),1)
    def test_juelich(self):
        u='https://recruiting.fz-juelich.de/jobposting/'+'b'*40
        self.assertIn(u,discover(AI,f'<a href="{u}">Master Thesis AI</a>')[0])
        self.assertEqual(metadata('Master Thesis','We will pay you a reasonable remuneration')['payment_status'],'paid_stated')
    def test_isolation(self):
        class Fake:
            def get(self,u):
                if u==EML: raise RuntimeError('HTTP 404')
                return '<main>OK</main>'
        r=legacy_diagnostic(True,Fake()); self.assertEqual(r['successful_pages'],6); self.assertEqual(r['unprocessed_pages'],1)
    def test_juelich_live_path_mock(self):
        u='https://recruiting.fz-juelich.de/jobposting/'+'c'*40
        class Fake:
            def get(self,url):
                if url==AI: return f'<a href="{u}">Master Thesis AI</a>'
                if url==u: return '<main><h1>Master Thesis AI</h1>'+('Reasonable remuneration. Research methods. '*10)+'</main>'
                return '<main>OK</main>'
        r=legacy_diagnostic(True,Fake()); self.assertEqual(len(r['samples']),1); self.assertEqual(r['samples'][0]['payment_status'],'paid_stated')
    def test_munich_detail_link(self):
        self.assertEqual(len(discover(MUNICH_DE,'<a href="/karriere/stellenangebote/example">Master Thesis AI</a>')[0]),1)
    def test_browser_gate(self): self.assertTrue(legacy_diagnostic(False,browser=True)['errors'])
    def test_juelich_only(self):
        u='https://recruiting.fz-juelich.de/jobposting/'+'d'*40
        calls=[]
        class Fake:
            def get(self,url):
                calls.append(url)
                if url==AI: return f'<a href="{u}">Master Thesis AI</a>'
                return '<main><h1>Master Thesis AI</h1>'+('Research methods. '*20)+'</main>'
        r=legacy_diagnostic(True,Fake(),juelich_only=True)
        self.assertEqual(calls,[AI,u]); self.assertEqual(len(r['samples']),1)
    def test_controls(self):
        x=page_evidence('<main><div class="job-list"></div><button>Next</button><p>Cookie consent</p></main>')
        self.assertEqual(x['vacancy_container_count'],1); self.assertTrue(x['consent_hint']); self.assertEqual(x['navigation_controls'],['Next'])
    def test_real_juelich_hash(self):
        u='https://recruiting.fz-juelich.de/jobposting/76f9db614a6d10aa8bd4405e8004539d8047a4010'
        calls=[]
        class Fake:
            def get(self,url):
                calls.append(url)
                if url==AI: return f'<a href="{u}">Master Thesis AI</a>'
                return '<main><h1>Master Thesis AI</h1>'+('Research methods. '*20)+'</main>'
        r=legacy_diagnostic(True,Fake(),juelich_only=True)
        self.assertEqual(calls,[AI,u]); self.assertEqual(r['detail_requests'][0]['status'],'candidate_review')
    def test_bite_policy(self):
        self.assertTrue(browser_resource_allowed('https://static.b-ite.com/jobs-api/loader-v1/api-loader-v1.min.js','GET','script'))
        self.assertTrue(browser_resource_allowed('https://jobs.b-ite.com/api/v1/postings/search','POST','xhr'))
        self.assertFalse(browser_resource_allowed('https://jobs.b-ite.com/api/v1/applications','POST','xhr'))
        self.assertFalse(browser_resource_allowed('https://evil.example/jobs-api/a.js','GET','script'))
    def test_skipped_detail(self):
        u='https://recruiting.fz-juelich.de/jobposting/abc'
        class Fake:
            def get(self,url): return f'<a href="{u}">Master Thesis AI</a>'
        r=legacy_diagnostic(True,Fake(),juelich_only=True)
        self.assertEqual(r['detail_requests'][0]['status'],'skipped_invalid_detail_url')
    def test_image_url(self):
        self.assertEqual(group_review(EML,'<img alt="Thesis proposal" src="/poster.png">')[0]['image_url'],'https://www.eml-munich.de/poster.png')

MUNICH_HOSTS={'www.helmholtz-munich.de','jobs.helmholtz-muenchen.de'}

def safe_path(url):
    # Avoid recording query values, credentials or opaque path tokens.
    return re.sub(r'[A-Za-z0-9_-]{24,}', '[redacted]', urlsplit(url).path)[:200]

def portal_rows(base,html):
    soup=BeautifulSoup(html,'html.parser'); out={}
    for table in soup.select('table, [role=table], [role=grid]'):
        header=clean(table.get_text(' ',strip=True)).lower()
        if not all(x in header for x in ('titel','institut','standort')): continue
        for row in table.select('tr, [role=row]'):
            cells=row.select('td, [role=cell], [role=gridcell]')
            if len(cells)<3: continue
            a=cells[0].select_one('a[href]')
            if not a: continue
            title=clean(a.get_text(' ',strip=True)); u=urljoin(base,a['href']); q=urlsplit(u)
            if q.scheme!='https' or q.netloc!=q.hostname or not title: continue
            u=canonical(base,u) if q.hostname in MUNICH_HOSTS else urlunsplit((q.scheme,q.netloc,q.path,q.query,''))
            if not u: continue
            allowed=q.hostname in MUNICH_HOSTS and u!=MUNICH_DE and not matches(r'/(?:apply|application|bewerben)(?:/|$)',q.path)
            out.setdefault(u,dict(url=u,title=title,institute=clean(cells[1].get_text(' ',strip=True)),location=clean(cells[2].get_text(' ',strip=True)),eligible=degree(title) in ('master_eligible','unknown'),allowed=allowed))
    return list(out.values())

def filter_evidence(html):
    soup=BeautifulSoup(html,'html.parser'); out=[]
    for el in soup.select('select, [role=combobox]'):
        options=[clean(x.get_text(' ',strip=True))[:120] for x in el.select('option, [role=option]')][:100]
        label=el.get('aria-label') or el.get('name') or ''
        out.append(dict(label=label[:120],options=options))
    return out[:30]

def diagnostic(confirmed=False,client=None,browser=False,visible=False,production=False,cache_path=None):
    r=dict(version=VERSION,scope='German Munich portal only',errors=[],pages=[],samples=[],candidates=[],detail_requests=[],coverage_verified=False,access_permission_verified=False,access_confirmation='user_confirmed' if confirmed else 'not_confirmed',planned_pages=1,successful_pages=0,unprocessed_pages=1,unprocessed=0)
    if not confirmed: r['errors'].append('Access not confirmed; no requests made'); return r
    c=client or Client(); rows={}; blocked=False
    cache=load_cache(cache_path) if production else {}; updated={}; r['cache_hits']=0
    try:
        html=c.get(MUNICH_DE); rows.update({x['url']:x for x in portal_rows(MUNICH_DE,html)})
        r['pages'].append(dict(url=MUNICH_DE,filters=filter_evidence(html),**page_evidence(html))); r.update(successful_pages=1,unprocessed_pages=0)
        if browser:
            _,report=rendered_discovery(c,MUNICH_DE,visible,portal_only=True); r['browser']=report
            rows.update({x['url']:x for x in report['row_records']}); blocked=bool(report['restriction_statuses'] or report['denied_hosts'])
    except Exception as e:
        r['errors'].append(dict(type=type(e).__name__,message=str(e)[:200])); blocked=True
    r['listing_rows']=list(rows.values()); r['candidates']=[x for x in rows.values() if x['eligible']]
    for i,x in enumerate(r['candidates']):
        u=x['url']; entry=dict(url=u,status='attempted'); r['detail_requests'].append(entry)
        if not x['allowed']: entry['status']='skipped_unapproved_destination'; continue
        if blocked: entry['status']='skipped_after_failure'; continue
        if i>=40: entry['status']='skipped_detail_limit'; continue
        try:
            if production:
                c.permission(u)
                html=cached_html(cache,u,x)
                if html is not None: r['cache_hits']+=1
                else: html=c.get(u)
                sample=parse_detail(u,html,x['title'],True)
                if sample['status']=='candidate_review':
                    updated[u]=cache[u] if cached_html(cache,u,x) is not None else dict(saved=time.time(),hint=row_hint(x),html=html)
            else: sample=parse_detail(u,c.get(u),x['title'])
            sample.update(institute=x['institute'],location=x['location']); r['samples'].append(sample); entry['status']=sample['status']
        except Exception as e:
            entry['status']='gone' if str(e)=='HTTP 410' else 'failed'; r['errors'].append(dict(url=u,type=type(e).__name__,message=str(e)[:200])); blocked=str(e) not in ('HTTP 404','HTTP 410')
    r['unprocessed']=len(r['candidates'])-len(r['samples'])
    if production and not blocked and not r['errors'] and not r['unprocessed'] and rows: save_cache(cache_path,updated)
    return r

CACHE=Path('.details_HELMHOLTZ_v163.json')
LOG=logging.getLogger(__name__)
def row_hint(x): return [x.get(k,'') for k in ('title','institute','location')]
def load_cache(path):
    try:
        obj=json.loads(Path(path or CACHE).read_text())
        return obj['entries'] if obj.get('schema')==1 and isinstance(obj.get('entries'),dict) else {}
    except (OSError,ValueError,TypeError,AttributeError,KeyError): return {}
def cached_html(cache,u,x):
    try:
        e=cache[u]; age=time.time()-e['saved']; html=e['html']
        if 0<=age<86400 and e['hint']==row_hint(x) and isinstance(html,str) and 150<=len(html)<=5000000: return html
    except (KeyError,TypeError,ValueError): pass
    return None
def save_cache(path,entries):
    p=Path(path or CACHE); tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=p.parent,delete=False) as f:
            tmp=Path(f.name); json.dump(dict(schema=1,entries=entries),f)
        tmp.replace(p)
    except OSError: LOG.warning('Helmholtz cache write failed')
    finally:
        if tmp and tmp.exists(): tmp.unlink()
def fetch_helmholtz():
    if os.getenv('HELMHOLTZ_ACCESS_CONFIRMED')!='1':
        LOG.warning('Helmholtz Munich skipped: access not confirmed'); return []
    r=diagnostic(True,browser=True,production=True)
    if r.get('browser',{}).get('stop_reason')!='no_unique_enabled_next': LOG.warning('Helmholtz Munich browser discovery incomplete or unverified')
    if r['errors'] or r.get('unprocessed'): LOG.warning('Helmholtz Munich incomplete: %s errors, %s unprocessed',len(r['errors']),r.get('unprocessed'))
    jobs=[]
    for x in r['samples']:
        if x['status']!='candidate_review' or not x.get('description'): continue
        j=dict(x,company_name='Helmholtz Munich',location=', '.join(filter(None,[x.get('location'),'Germany'])),source='Helmholtz Munich',tags=[],remote=False,job_id=urlsplit(x['url']).path.rsplit('/',1)[-1],created_at=x.get('publication_date'),valid_through=x.get('application_deadline'))
        jobs.append(j)
    return jobs

class PortalTests(unittest.TestCase):
    html='<table><tr><th>Titel</th><th>Institut / Abteilung</th><th>Standort</th></tr><tr><td><a href="/job/example">Bachelor/Master Thesis AI</a></td><td>iBIO</td><td>Neuherberg</td></tr></table>'
    def test_rows(self):
        rows=portal_rows(MUNICH_DE,self.html*2); self.assertEqual(len(rows),1); self.assertEqual(rows[0]['location'],'Neuherberg'); self.assertTrue(rows[0]['eligible'])
    def test_external(self):
        self.assertFalse(portal_rows(MUNICH_DE,self.html.replace('/job/example','https://evil.example/job'))[0]['allowed'])
    def test_scope(self):
        calls=[]
        class Fake:
            def get(self,u): calls.append(u); return '<main>OK</main>'
        diagnostic(True,Fake()); self.assertEqual(calls,[MUNICH_DE])
    def test_gate(self): self.assertTrue(diagnostic()['errors'])
    def test_filters(self): self.assertEqual(filter_evidence('<select name="career"><option>Masterarbeit</option></select>')[0]['options'],['Masterarbeit'])
    def test_detail(self):
        html=self.html
        class Fake:
            def get(self,u): return html if u==MUNICH_DE else '<main><h1>Master Thesis AI</h1>'+('Research methods. '*20)+'</main>'
        r=diagnostic(True,Fake()); self.assertEqual(r['samples'][0]['institute'],'iBIO')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); g=p.add_mutually_exclusive_group(required=True); g.add_argument('--self-test',action='store_true'); g.add_argument('--diagnostic',action='store_true'); p.add_argument('--access-confirmed',action='store_true'); p.add_argument('--browser',action='store_true'); p.add_argument('--visible',action='store_true');  a=p.parse_args()
    if a.self_test: unittest.main(argv=['helmholtz.py'])
    else:
        report=diagnostic(a.access_confirmed,browser=a.browser or a.visible,visible=a.visible)
        with open('helmholtz_diagnostic.json','w',encoding='utf-8') as f: json.dump(report,f,ensure_ascii=False,indent=2)
        print(f"Helmholtz diagnostic saved: {len(report['samples'])} processed; {len(report['errors'])} errors")
