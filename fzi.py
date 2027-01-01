"""FZI V14.3 production adapter and diagnostic."""
import argparse
import os
import logging
import tempfile
from pathlib import Path
import json
import re
import time
from urllib.parse import urljoin, urlsplit, parse_qs
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

BASE = 'https://karriere.fzi.de'
LIST = BASE + '/Jobs/1?ContentOnly=&lang=ger&message='
UA = 'ThesisAssistantDiagnostic/14.2.1'
PATH = re.compile(r'/Vacancies/(\d+)/Description/1/?', re.I)
STUDENT = re.compile(r'student|abschlussarbeit|masterarbeit|bachelorarbeit|praktik|hilfskraft|thesis|internship|werkstudent', re.I)

def clean(s):
    return ' '.join(s.split())

def discover(html):
    found = {}
    for a in BeautifulSoup(html, 'html.parser').find_all('a', href=True):
        u = urlsplit(urljoin(LIST, a['href']))
        m = PATH.fullmatch(u.path)
        if u.scheme == 'https' and u.netloc == 'karriere.fzi.de' and m:
            found[m[1]] = (BASE + '/Vacancies/' + m[1] + '/Description/1', clean(a.get_text(' ', strip=True)))
    return found

def pagination_links(html, current):
    """Follow only explicit same-host listing pagination links, never guess pages."""
    found = []
    for a in BeautifulSoup(html, 'html.parser').find_all('a', href=True):
        url = urljoin(current, a['href']).split('#')[0]
        u = urlsplit(url)
        if u.scheme != 'https' or u.netloc != 'karriere.fzi.de' or not re.fullmatch(r'/Jobs/\d+/?', u.path, re.I):
            continue
        label = clean(a.get_text(' ', strip=True))
        marker = ' '.join([label, a.get('title',''), a.get('aria-label',''), ' '.join(a.get('rel',[]))])
        if re.fullmatch(r'\d+|[»›>]+', label) or re.search(r'next|weiter|nächste|seite\s*\d+', marker, re.I):
            if url != current and url not in found: found.append(url)
    return found

def navigation_evidence(html):
    soup=BeautifulSoup(html,'html.parser')
    controls=[]
    for tag in soup.find_all(['a','button','input','select']):
        label=clean(' '.join([tag.get_text(' ',strip=True),tag.get('aria-label',''),tag.get('title',''),tag.get('value','') if tag.name=='input' and tag.get('type') in ('button','submit') else '']))
        marker=' '.join([label,tag.get('id',''),' '.join(tag.get('class',[])),tag.get('name','')])
        if re.search(r'pagination|pager|next|weiter|nächste|mehr laden|load more|page size|seiten',marker,re.I):
            controls.append(dict(tag=tag.name,label=label[:100],disabled=tag.has_attr('disabled') or tag.get('aria-disabled')=='true',javascript=tag.has_attr('onclick') or tag.get('href','').startswith('javascript:')))
    totals=[]
    for m in re.finditer(r'(?:\d+\s*[-–]\s*\d+\s+(?:von|of)\s+\d+|\d+\s+(?:Stellenangebote|Suchergebnisse|vacancies|results))',clean(soup.get_text(' ',strip=True)),re.I):
        totals.append(m.group(0))
    return dict(controls=controls[:30],reported_count_text=totals[:10],form_count=len(soup.find_all('form')),iframe_count=len(soup.find_all('iframe')))

def collect_pages(get, max_pages=30):
    queue=[LIST]; visited=set(); links={}; pages=[]; signatures=set()
    while queue and len(pages)<max_pages:
        url=queue.pop(0)
        if url in visited: continue
        visited.add(url)
        html=get(url); batch=discover(html); sig=tuple(sorted(batch))
        new=len(set(batch)-set(links)); links.update(batch)
        next_urls=pagination_links(html,url)
        pages.append(dict(url=url, returned=len(batch), new_ids=new, pagination_links=next_urls,navigation_evidence=navigation_evidence(html)))
        if not batch: return links,pages,'empty_page'
        if sig in signatures: return links,pages,'repeated_page'
        signatures.add(sig)
        queue.extend(u for u in next_urls if u not in visited and u not in queue)
    return links,pages,'page_limit' if queue else 'pagination_links_exhausted' if len(pages)>1 else 'no_pagination_links_detected'

def degree_status(title, desc):
    master=r'\b(?:masterarbeit|master\s*thesis|masterabschlussarbeit)\b|abschlussarbeit[^)]{0,45}\bmaster\b|\bmaster\s*/\s*bachelor\b'
    bachelor=r'\b(?:bachelorarbeit|bachelor\s*thesis)\b|abschlussarbeit[^)]{0,45}\bbachelor\b'
    if re.search(master,title,re.I): return 'master_eligible'
    if re.search(bachelor,title,re.I): return 'bachelor_only'
    if re.search(r'abschlussarbeit|thesis',title,re.I):
        if re.search(r'(?:abschlussarbeit|thesis)\s*\(?\s*(?:bachelor\s*[/oder]+\s*)?master\b|\bmasterarbeit\b',desc,re.I): return 'master_eligible'
        return 'unknown'
    return 'not_thesis'

def review_job(job, evaluator):
    review=dict(evaluator(job))
    if job.get('payment_status')=='unpaid_thesis':
        review['score']=review.get('score',0)-(review.get('financial_bonus') or 0)
        review['financial_bonus']=0; review['financial_support']=[]
    review['degree_check_required']=job.get('degree_status')=='unknown'
    return review

def parse(html, url):
    soup = BeautifulSoup(html, 'html.parser')
    headings = soup.find_all(['h1','h2','h3','h4'])
    title = next((clean(h.get_text(' ', strip=True)) for h in headings if re.match(r'als\s+', h.get_text(' ', strip=True), re.I)), '')
    title = re.sub(r'^als\s+', '', title, flags=re.I)
    if not title:
        raise ValueError('vacancy heading missing')
    if not STUDENT.search(title):
        return None
    lines = [clean(x) for x in soup.stripped_strings]
    meta = next((x for x in lines if '|' in x and re.search(r'Karlsruhe|Berlin', x) and re.search(r'Befristet|Unbefristet', x, re.I)), '')
    cities = [c for c in ('Karlsruhe','Berlin') if c in meta]
    text = clean(soup.get_text(' ', strip=True))
    start = re.search(r'Das erwartet Dich bei uns', text, re.I)
    end = re.search(r'Haben wir Dein Interesse geweckt', text, re.I)
    if not start or not end or end.start() <= start.end():
        raise ValueError('description boundaries missing')
    desc = text[start.start():end.start()].strip()
    if len(desc) < 150 or not re.search(r'Das bringst Du mit', desc, re.I):
        raise ValueError('incomplete description')
    degree=degree_status(title,desc)
    thesis=degree!='not_thesis'
    start_value=next((x.strip() for x in meta.split('|') if re.fullmatch(r'ab sofort|sofort|immediately|(?:ab )?\d{2}\.\d{2}\.\d{4}',x.strip(),re.I)), '')
    start_status='Immediate start stated' if start_value.lower() in ('ab sofort','sofort','immediately') else 'Date stated' if start_value else 'Unconfirmed'
    unpaid = bool(re.search(r'Abschlussarbeiten können[^.]{0,150}nicht vergütet werden', desc, re.I))
    payment = 'unpaid_thesis' if thesis and unpaid else 'unknown'
    # Separate thesis remuneration from assistant/internship remuneration.
    evidence = [m.group(0) for m in re.finditer(r'Abschlussarbeiten können[^.]{0,150}nicht vergütet werden', desc, re.I)]
    industry = [m.group(0).strip() for m in re.finditer(r'[^.!?]{0,160}(?:Industriepartner|Unternehmenspartner|industry partner|in Kooperation mit|in Zusammenarbeit mit)[^.!?]{0,160}', desc, re.I)]
    return dict(job_id=PATH.fullmatch(urlsplit(url).path)[1], title=title, description=desc, company_name='FZI', location=', '.join(cities+['Germany']), url=url, created_at=None, tags=[], remote=False, source='FZI', degree_status=degree, payment_status=payment, payment_evidence=evidence, industry_evidence=industry, start_evidence=start_value, start_metadata=meta, advertised_start_status=start_status, degree_check_required=degree=='unknown', availability_status='unconfirmed')

def diagnostic(confirmed, limit, max_pages=30, production=False, cache_path=Path(".details_FZI_v143.json")):
    cache = load_cache(cache_path) if production else {}
    deadline = time.monotonic() + 600
    cache_hits = 0
    report=dict(version='14.3', errors=[], candidates=[], samples=[], coverage_verified=False, access_permission_verified=False, robots_allowed=False, unique_ids=0)
    if not confirmed:
        report['errors'].append('Automated access not confirmed; no requests made')
        return report
    with requests.Session() as s:
        s.headers['User-Agent']=UA
        def get(url):
            if time.monotonic() >= deadline: raise ValueError("soft time budget reached")
            with s.get(url, timeout=(5,15), allow_redirects=False, stream=True) as r:
                if r.status_code != 200: raise ValueError('HTTP '+str(r.status_code))
                data=bytearray()
                for chunk in r.iter_content(65536):
                    if time.monotonic() >= deadline: raise ValueError("soft time budget reached")
                    data.extend(chunk)
                    if len(data)>5_000_000: raise ValueError('response too large')
                return data.decode(r.encoding or 'utf-8', errors='replace')
        try:
            robots=get(BASE+'/robots.txt')
            if not re.search(r'^\s*User-agent:', robots, re.M|re.I): raise ValueError('robots rules unavailable')
            rp=RobotFileParser(); rp.parse(robots.splitlines())
            if not rp.can_fetch(UA, LIST): raise ValueError('robots disallows listing')
            report['robots_allowed']=True
            delay=max(2,rp.crawl_delay(UA) or rp.crawl_delay('*') or 0)
            if delay>60: raise ValueError('crawl delay exceeds diagnostic budget')
            def permitted_get(url):
                if not rp.can_fetch(UA,url): raise ValueError('robots disallows page')
                time.sleep(delay)
                return get(url)
            links,pages,stop=collect_pages(permitted_get,max_pages)
            report.update(pages=pages,stop_reason=stop);  report['candidates']=[dict(job_id=k,url=v[0],title_hint=v[1]) for k,v in links.items()]
            report['unique_ids']=len(links)
            if not links: raise ValueError('no recognized vacancy links')
            ordered=sorted(links.values(),key=lambda v: (not bool(re.search(r'master|abschlussarbeit|thesis',v[1],re.I)),not bool(STUDENT.search(v[1]))))
            for url,hint in ordered[:limit]:
                if not rp.can_fetch(UA,url): raise ValueError('robots disallows detail')
                entry = cache.get(url, {})
                job = cached_job(entry, url, hint) if production else None
                if job is not None:
                    cache_hits += 1
                else:
                    time.sleep(delay)
                    html=get(url)
                    try: job=parse(html,url)
                    except ValueError as e:
                        report['samples'].append(dict(url=url, status='parse_failed',error=str(e))); continue
                    if production and job is not None:
                        cache[url] = dict(saved=time.time(), hint=hint, job=job)
                if job is None:
                    report['samples'].append(dict(url=url,status='not_student')); continue
                if production:
                    report['samples'].append(job); continue
                sample={k:v for k,v in job.items() if k!='description'}
                sample['description_length']=len(job['description']); sample['listing_title']=hint
                if job['degree_status']!='bachelor_only':
                    try:
                        from main import evaluate_opportunity
                        review=review_job(job,evaluate_opportunity)
                        sample['matching_review']={k:review.get(k) for k in ('relevant','score','category','matching_interests','financial_bonus','financial_support','location_priority','degree_check_required')}
                    except Exception as e: sample['matching_error']=type(e).__name__
                report['samples'].append(sample)
            report['unprocessed']=max(0,len(links)-len(report['samples']))
        except (requests.RequestException,ValueError) as e: report['errors'].append(str(e))
    report['unprocessed']=max(0,report['unique_ids']-len(report['samples']))
    report['cache_hits'] = cache_hits
    if production and report.get('pages') and not report['errors']:
        save_cache(cache_path, {u: e for u,e in cache.items() if u in {v[0] for v in links.values()}})
    return report

def load_cache(path):
    try:
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        return data['entries'] if data.get('version')==1 and isinstance(data.get('entries'),dict) else {}
    except (OSError,ValueError,TypeError,AttributeError): return {}

def cached_job(entry,url,hint):
    try:
        job=entry['job']; age=time.time()-entry['saved']
        if (0 <= age < 86400 and entry['hint']==hint and job['url']==url
            and job['source']=='FZI' and job['job_id']==PATH.fullmatch(urlsplit(url).path)[1]
            and isinstance(job['description'],str) and len(job['description'])>=150
            and job['degree_status'] in ('master_eligible','unknown','bachelor_only','not_thesis')
            and 'payment_status' in job and 'degree_check_required' in job): return dict(job)
    except (KeyError,TypeError,AttributeError,ValueError): pass
    return None

def save_cache(path,entries):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=Path(path).parent,delete=False) as f:
            tmp=Path(f.name); json.dump(dict(version=1,entries=entries),f,ensure_ascii=False)
        tmp.replace(path)
    except OSError:
        logging.getLogger(__name__).warning('FZI cache write failed')
    finally:
        if tmp is not None: tmp.unlink(missing_ok=True)

def fetch_fzi():
    if os.getenv('FZI_ACCESS_CONFIRMED')!='1':
        logging.getLogger(__name__).warning('FZI skipped: access confirmation required')
        return []
    report=diagnostic(True,300,production=True)
    if report['errors']: logging.getLogger(__name__).warning('FZI: %s',report['errors'])
    return [j for j in report['samples'] if j.get('description') and j.get('degree_status')!='bachelor_only']

def self_test():
    url=BASE+'/Vacancies/1271/Description/1'
    html='<h3>als Student*in (Abschlussarbeit Bachelor / Master) KI</h3><p>Stundenbasis | Befristet | Karlsruhe | ab sofort</p><h4>Das erwartet Dich bei uns</h4><p>'+('Python und maschinelles Lernen. '*8)+'</p><h4>Das bringst Du mit</h4><p>Abschlussarbeiten können entsprechend der Vorgaben leider nicht vergütet werden.</p><h3>Haben wir Dein Interesse geweckt?</h3>'
    j=parse(html,url)
    assert j['job_id']=='1271'
    assert j['degree_status']=='master_eligible'
    assert j['location']=='Karlsruhe, Germany'
    assert j['payment_status']=='unpaid_thesis'
    assert j['industry_evidence']==[]
    assert j['created_at'] is None
    assert j['availability_status']=='unconfirmed'
    assert parse(html.replace('Student*in (Abschlussarbeit Bachelor / Master) KI','PHP Engineer'),url) is None
    assert parse(html.replace('Bachelor / Master','Bachelor'),url)['degree_status']=='bachelor_only'
    assert len(discover('<a href="/Vacancies/1271/Description/1">A</a><a href="'+url+'">B</a><a href="https://evil.example/Vacancies/2/Description/1">C</a>'))==1
    assert diagnostic(False,1)['errors']
    try: parse('<h3>als Student</h3>',url)
    except ValueError: pass
    else: raise AssertionError('missing description accepted')
    assert j['advertised_start_status']=='Immediate start stated'
    assert j['start_evidence']=='ab sofort'
    assert degree_status('Student Abschlussarbeit KI','Studium im Master')=='unknown'
    assert degree_status('Bachelorarbeit KI','Masterarbeit als anderes Angebot')=='bachelor_only'
    assert degree_status('Abschlussarbeit Bachelor/Master','')=='master_eligible'
    assert degree_status('Masterarbeit KI','')=='master_eligible'
    r=review_job(j,lambda _:dict(score=37,financial_bonus=3,financial_support=['vergütung'],relevant=True))
    assert r['score']==34 and r['financial_bonus']==0 and r['financial_support']==[]
    assert review_job(dict(payment_status='unknown'),lambda _:dict(score=37,financial_bonus=3))['score']==37
    page2=BASE+'/Jobs/2'
    fixture={LIST:'<a href="/Vacancies/1/Description/1">A</a><a href="/Jobs/2">2</a><a href="https://evil.example/Jobs/3">3</a>',page2:'<a href="/Vacancies/2/Description/1">B</a><a href="/Vacancies/1/Description/1">A</a>'}
    links,pages,stop=collect_pages(fixture.__getitem__)
    assert len(links)==2 and len(pages)==2 and pages[1]['new_ids']==1
    assert stop=='pagination_links_exhausted'
    assert collect_pages(fixture.__getitem__,1)[2]=='page_limit'
    assert collect_pages(lambda _:fixture[LIST])[2]=='repeated_page'
    assert pagination_links('<a href="https://evil.example/Jobs/2">Next</a>',LIST)==[]
    assert review_job(j,lambda _: {})['degree_check_required'] is False
    assert review_job(dict(degree_status='unknown'),lambda _: {})['degree_check_required'] is True
    assert navigation_evidence('<button onclick="go()">Load more</button>')['controls'][0]['javascript']
    assert navigation_evidence('<button disabled>Next</button>')['controls'][0]['disabled']
    assert navigation_evidence('<p>1–10 von 25</p>')['reported_count_text']==['1–10 von 25']
    assert navigation_evidence('<form><input name="password" value="secret"></form>')['controls']==[]
    print('Existing 25 synthetic checks and 6 new checks passed')

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--self-test',action='store_true'); p.add_argument('--diagnostic',action='store_true'); p.add_argument('--access-confirmed',action='store_true'); p.add_argument('--limit',type=int,default=300); p.add_argument('--max-pages',type=int,default=30); a=p.parse_args()
    if a.self_test: self_test()
    elif a.diagnostic:
        r=diagnostic(a.access_confirmed,max(1,min(300,a.limit)),max(1,min(60,a.max_pages)))
        with open('fzi_diagnostic.json','w',encoding='utf-8') as f: json.dump(r,f,ensure_ascii=False,indent=2)
        print('Unique IDs:',r['unique_ids'],'Samples:',len(r['samples']),'Errors:',r['errors'])
    else: p.error('Choose --self-test or --diagnostic')
