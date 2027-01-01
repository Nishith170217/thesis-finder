"""OFFIS V15.2.1 standalone diagnostic. Public linked documents only.
Dependencies: requests, beautifulsoup4, pymupdf. No login or form submission.
"""
import argparse
import os
import logging
import tempfile
from pathlib import Path
import hashlib
import json
import re
import time
from urllib.parse import urljoin, urlsplit, urldefrag
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup
import pymupdf

VERSION = '15.3'
BASE = 'https://www.offis.de'
LISTINGS = [BASE + '/offis/karriere/angebote-fuer-studierende.html', BASE + '/offis/karriere/offene-stellen.html']
RESEARCH = BASE + '/en/research.html'
EN_STUDENTS = BASE + '/en/offis/career/job-opportunities-for-students.html'
AGENT = 'ThesisAssistant'

def allowed(url):
    p = urlsplit(url)
    return p.scheme == 'https' and p.netloc == 'www.offis.de'

def discover(html, base):
    found = {}
    for a in BeautifulSoup(html, 'html.parser').select('a[href]'):
        url = urldefrag(urljoin(base, a['href']))[0]
        if not allowed(url):
            continue
        path = urlsplit(url).path.lower()
        if (path.startswith('/fileadmin/content/files/karriere/') and path.endswith('.pdf') and re.search(r'studien|master|bachelor|hilfskr|hifskr|praktik', path)) or (path.startswith('/offis/karriere/offene-stellen/details/') and path.endswith('.html')):
            found[url] = a.get_text(' ', strip=True)
    return found

def research_links(html, base):
    """Only explicit thesis-related links; no general project/person crawling."""
    found = {}
    for a in BeautifulSoup(html, 'html.parser').select('a[href]'):
        url = urldefrag(urljoin(base, a['href']))[0]
        label = a.get_text(' ', strip=True)
        if allowed(url) and re.search(r'masterarbeit|abschlussarbeit|studienarbeit|master.thes|student opportunit|job opportunities for students|angebote für studierende', label, re.I):
            if urlsplit(url).path.endswith('.html') and not re.search(r'/person/|/publication/|/publikation/|/project/|/projekt/', url):
                found[url] = label
    return found

def classify_origin(record, origins):
    record['discovery_sources'] = sorted(origins)
    record['listing_status'] = 'currently_linked' if any(u in LISTINGS or u == EN_STUDENTS for u in origins) else 'research_link_review'
    record['availability_status'] = 'unconfirmed'
    return record

def evidence(pattern, text):
    return [s.strip()[:350] for s in re.split(r'\n+|(?<=[.!?])\s+', text) if re.search(pattern, s, re.I)][:8]

def parse(url, title, text):
    text = re.sub(r'[ \t]+', ' ', text).strip()
    if len(text) < 150:
        return {'url':url,'status':'insufficient_text'}
    if re.search(r'initiativbewerbung|initiative applications', title, re.I):
        return {'url':url,'status':'unsolicited_application'}
    if re.search(r'abgeschlossenes (?:wissenschaftliches )?(?:hochschul)?studium|completed (?:master|university degree)|schulpraktikum', text, re.I):
        return {'url':url,'status':'excluded_program'}
    thesis = bool(re.search(r'studienarbeit|abschlussarbeit|masterarbeit|bachelorarbeit|master.?thesis|bachelor.?thesis|bachelor.?/?.?masterarbeit|bachelor- oder masterarbeit', title+' '+text[:900], re.I))
    student = bool(re.search(r'hilfskraft|werkstudent|student research assistant|praktikum|internship', title+' '+text[:600], re.I))
    if re.search(r"wissenschaftl\.?\s*mitarbeit|research scientist|geschäftsführung",title,re.I) and not re.search(r"masterarbeit|abschlussarbeit|hilfskraft|thesis|student",title,re.I):
        return {'url':url,'status':'excluded_program'}
    if not (thesis or student):
        return {'url':url,'status':'not_student'}
    master = bool(re.search(r'\bmaster(?:arbeit|thesis|\b)', text[:1500]+' '+title, re.I))
    bachelor = bool(re.search(r'\bbachelor(?:arbeit|thesis|\b)', text[:1500]+' '+title, re.I))
    degree = 'master_eligible' if master else 'non_master' if bachelor and thesis else 'unknown'
    if degree == 'non_master' and not student:
        return {'url':url,'status':'bachelor_only'}
    pay = evidence(r'unvergütet|unbezahlt|nicht vergütet|keine vergütung|unpaid|not remunerated|\bvergütung\b|\bvergütet\b|\bremuneration\b|\bsalary\b', text)
    unpaid = any(re.search(r'unvergütet|unbezahlt|nicht vergütet|keine vergütung|unpaid|not remunerated', s, re.I) for s in pay)
    # Positive pay in a mixed student/thesis ad is not proof of thesis pay.
    payment = 'unpaid_thesis' if unpaid and thesis else 'unpaid' if unpaid else 'payment_mentioned_unverified' if pay else 'unknown'
    starts = evidence(r'ab sofort|nach absprache|as soon as possible|by arrangement|\bbeginn\s*:|\bstart(?: date)?\s*:', text)
    industry = evidence(r'(?:in zusammenarbeit|in kooperation|gemeinsam) mit (?:einem |einer |dem |der )?(?:industriepartner|unternehmen|firma)|in collaboration with (?:an? |the )?(?:industry partner|company)', text)
    # Do not export contact information or full descriptions in diagnostics.
    def clean(s):
        return re.sub(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b', '[redacted]', s)
    return dict(job_id=hashlib.sha256(url.encode()).hexdigest()[:20],url=url,title=clean(title),company_name='OFFIS',source='OFFIS',location='Germany',location_note='Institute in Oldenburg; vacancy location not verified',remote=False,created_at=None,degree_status=degree,degree_check_required=degree=='unknown',payment_status=payment,payment_evidence=list(map(clean,pay)),industry_evidence=list(map(clean,industry)),start_evidence=list(map(clean,starts)),advertised_start_status='Immediate start stated' if any(re.search(r'ab sofort|as soon as possible',s,re.I) for s in starts) else 'By arrangement' if any(re.search(r'nach absprache|by arrangement',s,re.I) for s in starts) else 'Unknown',availability_status='unconfirmed',description_length=len(text))

CACHE = Path('.details_OFFIS_v153.json')
TTL = 86400

def load_cache(path):
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        return data['entries'] if data.get('schema')==1 and isinstance(data.get('entries'),dict) else {}
    except (OSError,ValueError,TypeError,KeyError,AttributeError): return {}

def cached_text(entries,url,hint):
    try:
        e=entries[url]; age=time.time()-e['saved']
        if e['hint']==hint and 0<=age<TTL and isinstance(e['text'],str) and isinstance(e['title'],str):
            return e['title'],e['text']
    except (KeyError,TypeError,ValueError): pass
    return None

def save_cache(path,entries):
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
            name=f.name; json.dump({'schema':1,'entries':entries},f,ensure_ascii=False)
        os.replace(name,path)
    finally:
        if name and os.path.exists(name): os.unlink(name)

def diagnostic(confirmed, production=False, cache_path=None):
    report=dict(version=VERSION,errors=[],pages=[],candidates=[],samples=[],coverage_verified=False,access_permission_verified=False,robots_allowed=False,unprocessed=0)
    if not confirmed:
        report['errors'].append('Automated access permission not confirmed; no requests made')
        return report
    cache_path=Path(cache_path or CACHE)
    cache=load_cache(cache_path) if production else {}
    report["cache_hits"]=0
    session=requests.Session(); session.headers['User-Agent']=AGENT
    last=0; delay=2; current_url=None; deadline=time.monotonic()+300
    def get(url, limit):
        nonlocal last, current_url
        current_url=url
        if not allowed(url) or time.monotonic()>deadline: raise ValueError('URL or time budget')
        time.sleep(max(0,delay-(time.monotonic()-last)))
        with session.get(url,timeout=(5,15),allow_redirects=False,stream=True) as r:
            if r.status_code!=200: raise ValueError('HTTP '+str(r.status_code))
            data=bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data)>limit or time.monotonic()>deadline: raise ValueError('Download budget')
            last=time.monotonic()
            return bytes(data)
    candidates={}; origins={}; review_pages=[]
    try:
        robots=get(BASE+'/robots.txt',500000).decode('utf-8-sig')
        if not re.search(r'^\s*User-agent\s*:',robots,re.I|re.M): raise ValueError('Unrecognized robots.txt')
        rp=RobotFileParser(); rp.parse(robots.splitlines()); delay=max(2,rp.crawl_delay(AGENT) or 0,rp.crawl_delay('*') or 0)
        if not all(rp.can_fetch(AGENT,u) for u in LISTINGS): raise ValueError('Robots disallows listing')
        report['robots_allowed']=True
        processed=set()
        def process_details():
            for url,hint in list(candidates.items()):
                if url in processed: continue
                if len(processed)>=40: break
                if not rp.can_fetch(AGENT,url): raise ValueError('Robots disallows detail')
                hit=cached_text(cache,url,hint) if production else None
                if hit:
                    title,text=hit; report['cache_hits']+=1
                else:
                    data=get(url,8000000)
                    if urlsplit(url).path.lower().endswith('.pdf'):
                        with pymupdf.open(stream=data,filetype='pdf') as doc:
                            if len(doc)>20: raise ValueError('PDF page limit')
                            text='\n'.join(p.get_text() for p in doc)
                        title=hint or urlsplit(url).path.rsplit('/',1)[-1].removesuffix('.pdf').replace('_',' ')
                    else:
                        soup=BeautifulSoup(data,'html.parser'); body=soup.find('main') or soup.find('article') or soup
                        heading=body.find(['h1','h2']); title=hint or (heading.get_text(' ',strip=True) if heading else '')
                        text=body.get_text('\n',strip=True)
                    if production:
                        # Remove email addresses before persisting advertisement text.
                        text=re.sub(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b','[redacted]',text)
                        cache[url]={'saved':time.time(),'hint':hint,'title':title,'text':text}
                record=parse(url,title,text)
                if 'status' not in record:
                    record=classify_origin(record,origins[url])
                    if production:
                        record.update(description=text,tags=[],start_metadata='; '.join(record['start_evidence']))
                report['samples'].append(record)
                processed.add(url)
        for url in LISTINGS:
            if not rp.can_fetch(AGENT,url):
                report['errors'].append('Robots disallows additional listing'); continue
            html=get(url,3000000).decode('utf-8','replace'); links=discover(html,url); candidates.update(links)
            for u in links: origins.setdefault(u,set()).add(url)
            if url == RESEARCH: review_pages.extend(research_links(html,url))
            report['pages'].append({'url':url,'links':len(links),'no_assistant_vacancies_statement':bool(re.search(r'keine Stellen für wissenschaftliche Hilfskräfte ausgeschrieben',html,re.I))})
        process_details()
        for url in [EN_STUDENTS, RESEARCH]:
            if not rp.can_fetch(AGENT,url):
                report['errors'].append('Robots disallows additional listing'); continue
            html=get(url,3000000).decode('utf-8','replace'); links=discover(html,url); candidates.update(links)
            for u in links: origins.setdefault(u,set()).add(url)
            if url == RESEARCH: review_pages.extend(research_links(html,url))
            report['pages'].append({'url':url,'links':len(links),'no_assistant_vacancies_statement':bool(re.search(r'keine Stellen für wissenschaftliche Hilfskräfte ausgeschrieben',html,re.I))})
        for url in list(dict.fromkeys(review_pages))[:8]:
            if url in LISTINGS + [EN_STUDENTS, RESEARCH]: continue
            if not rp.can_fetch(AGENT,url): continue
            html=get(url,3000000).decode('utf-8','replace')
            links=discover(html,url); candidates.update(links)
            for u in links: origins.setdefault(u,set()).add(url)
            report['pages'].append({'url':url,'links':len(links),'kind':'research_review'})
        report['research_links_detected']=len(set(review_pages))
        report['candidates']=[{'url':u,'title_hint':t} for u,t in candidates.items()]
        process_details()
    except (requests.RequestException,ValueError,RuntimeError) as exc:
        report['errors'].append(type(exc).__name__+': '+str(exc)[:180])
        report['failed_url']=current_url
        report['stop_reason']='retrieval_error'
    finally: session.close()
    report['candidates']=[{'url':u,'title_hint':t} for u,t in candidates.items()]
    report['unprocessed']=len(candidates)-len(report['samples'])
    for record in report['samples']:
        if 'status' not in record: classify_origin(record,origins[record['url']])
    if production and not report['errors'] and not report['unprocessed']:
        try: save_cache(cache_path,{u:cache[u] for u in candidates if u in cache})
        except OSError: logging.getLogger(__name__).warning('OFFIS cache write failed')
    return report

def fetch_offis():
    if os.getenv('OFFIS_ACCESS_CONFIRMED')!='1':
        logging.getLogger(__name__).warning('OFFIS skipped: access confirmation required')
        return []
    report=diagnostic(True,production=True)
    if report['errors']: logging.getLogger(__name__).warning('OFFIS: %s',report['errors'])
    # Research-only links require review, not automatic recommendations.
    return [j for j in report['samples'] if j.get('description') and j.get('degree_status')!='non_master' and j.get('listing_status')=='currently_linked']


def self_test():
    import unittest
    class Tests(unittest.TestCase):
        def test_links(self):
            h='<a href="/fileadmin/content/files/karriere/bachelor-master-studien-arbeiten/a.pdf">AI</a>'
            self.assertEqual(len(discover(h+h,BASE)),1)
        def test_external(self):
            self.assertFalse(discover('<a href="https://evil.example/fileadmin/content/files/karriere/master.pdf">x</a>',BASE))
        def record(self,title,text): return parse(BASE+'/test',title,text+'\n'+'Research tasks and requirements. '*12)
        def test_mixed(self): self.assertEqual(self.record('Studienarbeit','Bachelor- oder Masterarbeit')['degree_status'],'master_eligible')
        def test_bachelor(self): self.assertEqual(self.record('Bachelorarbeit','Bachelorarbeit')['status'],'bachelor_only')
        def test_unknown(self): self.assertTrue(self.record('Studienarbeit','KI')['degree_check_required'])
        def test_unpaid(self): self.assertEqual(self.record('Masterarbeit','Nicht vergütet')['payment_status'],'unpaid_thesis')
        def test_pay_unknown(self): self.assertEqual(self.record('Masterarbeit','Vergütung möglich')['payment_status'],'payment_mentioned_unverified')
        def test_start(self): self.assertEqual(self.record('Masterarbeit','Beginn ab sofort oder nach Absprache')['advertised_start_status'],'Immediate start stated')
        def test_industry(self): self.assertTrue(self.record('Masterarbeit','In Zusammenarbeit mit einem Industriepartner')['industry_evidence'])
        def test_boilerplate(self): self.assertFalse(self.record('Masterarbeit','Partner aus Wirtschaft und Wissenschaft')['industry_evidence'])
        def test_graduate(self): self.assertEqual(self.record('Mitarbeitende','Abgeschlossenes Hochschulstudium')['status'],'excluded_program')
        def test_unsolicited(self): self.assertEqual(self.record('Initiativbewerbungen','Studienarbeit')['status'],'unsolicited_application')
        def test_no_permission(self): self.assertTrue(diagnostic(False)['errors'])
        def test_research_link(self):
            self.assertEqual(len(research_links('<a href="/topics.html">Masterarbeit</a>',BASE)),1)
        def test_research_exclusions(self):
            self.assertFalse(research_links('<a href="/en/offis/publication/a.html">Master Thesis</a><a href="https://other.example/a.html">Masterarbeit</a>',BASE))
        def test_research_review(self):
            self.assertEqual(classify_origin({},[RESEARCH])['listing_status'],'research_link_review')
        def test_current_link_not_open(self):
            r=classify_origin({},[EN_STUDENTS]); self.assertEqual(r['listing_status'],'currently_linked'); self.assertEqual(r['availability_status'],'unconfirmed')
        def test_orphan_pdf(self):
            self.assertFalse(discover('<p>Masterarbeit</p>',BASE))
        def test_optional_disconnect(self):
            from unittest.mock import patch, MagicMock
            link='/offis/karriere/offene-stellen/details/initiativbewerbungen.html'
            urls=[]
            def fetch(url, **kwargs):
                urls.append(url)
                if url==EN_STUDENTS: raise requests.ConnectionError('disconnect')
                payload = ('User-agent: *\nAllow: /' if url.endswith('robots.txt') else
                           '<a href="'+link+'">Initiativbewerbungen</a>' if url==LISTINGS[1] else
                           '<main>'+('Research text '*20)+'</main>' if url.endswith(link) else '<main></main>')
                response=MagicMock(); response.status_code=200
                response.__enter__.return_value=response
                response.iter_content.return_value=[payload.encode()]
                return response
            with patch('requests.Session') as factory, patch('time.sleep'):
                factory.return_value.get.side_effect=fetch
                r=diagnostic(True)
            self.assertEqual(len(r['candidates']),1)
            self.assertEqual(len(r['samples']),1)
            self.assertEqual(r['unprocessed'],0)
            self.assertEqual(r['failed_url'],EN_STUDENTS)
            self.assertEqual(urls[-1],EN_STUDENTS)
        def test_availability(self): self.assertEqual(self.record('Masterarbeit','ab sofort')['availability_status'],'unconfirmed')
    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful()

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--self-test',action='store_true'); p.add_argument('--diagnostic',action='store_true'); p.add_argument('--access-confirmed',action='store_true'); args=p.parse_args()
    if args.self_test: raise SystemExit(0 if self_test() else 1)
    if not args.diagnostic: p.error('Choose --diagnostic or --self-test')
    report=diagnostic(args.access_confirmed)
    with open('offis_diagnostic.json','w',encoding='utf-8') as f: json.dump(report,f,ensure_ascii=False,indent=2)
    print('OFFIS diagnostic saved:',len(report['samples']),'processed;',len(report['errors']),'errors')
