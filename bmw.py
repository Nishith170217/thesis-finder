"""BMW V8.4 public vacancy discovery and detail diagnostic."""
import argparse
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup

BASE = 'https://www.bmwgroup.jobs'
URL = BASE + '/de/de/jobs.html'
TABLE = BASE + '/de/de/jobs/_jcr_content/main/layoutcontainer_copy_565949652/jobfinder30_copy.jobfinder_table.content.html'
PATTERN = re.compile(r'/de/de/jobfinder/job-description\.(\d+)\.html$')
STUDENT = re.compile(r'praktik|abschlussarbeit|masterarbeit|masterand|bachelorand|bachelorarbeit|thesis|werkstudent|internship|\bintern\b|working student', re.I)

def links(html):
    result = {}
    for a in BeautifulSoup(html, 'html.parser').select('a[href]'):
        u = urlsplit(urljoin(BASE, a['href']))
        m = PATTERN.fullmatch(u.path)
        if u.scheme == 'https' and u.netloc == 'www.bmwgroup.jobs' and m:
            title = a.get_text(' ', strip=True)
            if title or m[1] not in result:
                result[m[1]] = {'url': BASE + u.path, 'title': title[:350]}
    return result

def detail(html):
    soup = BeautifulSoup(html, 'html.parser')
    records = []
    for s in soup.select('script[type="application/ld+json"]'):
        try: obj = json.loads(s.string or '')
        except (ValueError, TypeError): continue
        queue = obj if isinstance(obj, list) else [obj]
        while queue:
            item = queue.pop()
            if not isinstance(item, dict): continue
            graph = item.get('@graph', [])
            if isinstance(graph, list): queue.extend(graph)
            if 'JobPosting' in item.get('@type', []): records.append(item)
    for item in records:
        desc = BeautifulSoup(str(item.get('description') or ''), 'html.parser').get_text(' ', strip=True)
        if item.get('title') and desc:
            return dict(title=item['title'], description=desc, description_length=len(desc), location=item.get('jobLocation'), date_posted=item.get('datePosted'), method='jsonld')
    h = soup.select_one('main h1, h1')
    main = soup.select_one('main, [role=main], article')
    title = h.get_text(' ', strip=True) if h else ''
    text = main.get_text('\n', strip=True) if main else ''
    tasks = re.search(r'(?im)^(?:was erwartet dich|what awaits you|what can you expect|deine aufgaben|your tasks)\s*[?::]?\s*$', text)
    requirements = re.search(r'(?im)^(?:was bringst du mit|what should you bring|what do you bring|dein profil|your profile)\s*[?::]?\s*$', text)
    end = re.search(r'(?im)^(?:was bieten wir dir|what do we offer|what we offer|jetzt bewerben|apply now|kontakt|contact)\s*[?::]?\s*$', text[requirements.end():]) if requirements else None
    desc = text[tasks.start():requirements.end()+end.start() if end else len(text)] if tasks and requirements and tasks.start()<requirements.start() else ''
    # Require both substantive sections and an explicit end boundary.
    valid = bool(end and len(desc)>=200 and requirements.start()-tasks.end()>=60 and len(desc)-(requirements.end()-tasks.start())>=60) if tasks and requirements else False
    return dict(title=title, description=desc if valid else '', description_length=len(desc) if valid else len(text), method='html_validated' if valid else 'html_unverified', headings=[x.get_text(' ', strip=True)[:150] for x in soup.select('h1,h2,h3')][:20], section_markers=[bool(tasks),bool(requirements),bool(end)], location_text=[line[:120] for line in text.splitlines() if re.match(r'^(?:standort|location|arbeitsort)\s*:',line,re.I)][:5])

GERMAN_CITIES = ('München','Berlin','Leipzig','Regensburg','Dingolfing','Landshut','Ulm','Nürnberg','Stuttgart','Hamburg','Bremen','Eisenach','Frankfurt','Dortmund','Irlbach-Straßkirchen','Saarbrücken','Krefeld','Bonn','Düsseldorf','Kassel','Hannover','Dresden','Chemnitz','Göttingen','Mannheim','Essen','Darmstadt')
def eligible_title(title):
    return bool(STUDENT.search(title)) and not bool(re.search(r'bachelorand|bachelorarbeit|bachelor.?s? thesis|schülerpraktik|ferienjob|duales studium',title,re.I))

def normalize_record(record, job):
    title=record.get('title',''); hint=job['title']
    if not eligible_title(title) or record.get('method') not in ('jsonld','html_validated') or len(record.get('description',''))<200: return None
    # Search cards repeat the city at the end; use only that explicit location evidence.
    city=next((c for c in GERMAN_CITIES if hint.endswith(' '+c+' '+c)),None)
    if not city: return None
    # Confirm detail title matches the listing rather than an unrelated page.
    if title.casefold() not in hint.split('Veröffentlicht:')[0].casefold(): return None
    return dict(title=title,description=record['description'],location=city+', Germany',company_name='BMW Group',url=job['url'],tags=[],remote=False,source='BMW',created_at=record.get('date_posted'))

THESIS = re.compile(r'masterarbeit|masterand|abschlussarbeit|thesis', re.I)
CACHE = Path('.details_BMW_v83.json')

def priority(job):
    return (not bool(THESIS.search(job['title'])), not bool(re.search(r'\b(?:KI|AI|machine learning|deep learning|computer vision|robot\w*)\b', job['title'], re.I)))

def cached_record(cache, job):
    entry = cache.get(job['url'], {})
    if isinstance(entry, dict) and entry.get('hint') == job['title'] and 0 <= time.time()-entry.get('at',0)<86400:
        record = entry.get('record', {})
        if record.get('method') in ('jsonld','html_validated') and record.get('description_length',0)>=100:
            return record
    return None

def diagnostic(limit=10, max_pages=200, manual=False, production=False):
    from playwright.sync_api import sync_playwright
    report = dict(version='8.4', browser_pages=0, candidate_links=[], detail_samples=[], errors=[], coverage_verified=False, cache_hits=0, filter_mode='manual' if manual else 'unfiltered_local_validation')
    found = {}
    accepted = []
    processed = 0
    deadline = time.monotonic() + 1800
    try:
        cache=json.loads(CACHE.read_text())
        if not isinstance(cache,dict): cache={}
    except (OSError,ValueError): cache={}
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=production)
            try:
                context=browser.new_context()
                page=context.new_page()
                page.goto(URL,wait_until='domcontentloaded',timeout=45000)
                page.wait_for_timeout(2000)
                if False:  # Unverified automatic clicks disabled to avoid changing results.
                    for label in ('Deutschland','Praktikum/Abschlussarbeit'):
                        try:
                            options=page.get_by_text(label,exact=True)
                            visible=[x for x in options.all() if x.is_visible()]
                            if len(visible)!=1: raise ValueError('ambiguous control')
                            visible[0].click(timeout=3000)
                            page.wait_for_timeout(700)
                        except Exception:
                            report['errors'].append('filter_unverified:'+label)
                elif manual:
                    input('Select Deutschland and Praktikum/Abschlussarbeit, then press Enter: ')
                # Clicks alone do not prove selected filter state.
                report['filters_verified']=False
                nxt_pattern=re.compile(r'^(Nächste|Nächste Seite|Weiter|Next|More|Mehr anzeigen)$',re.I)
                for i in range(max_pages):
                    if time.monotonic() >= deadline:
                        report['stop_reason']='budget_exhausted'; break
                    page.wait_for_timeout(1000)
                    current=links(page.content()); before=len(found); found.update(current)
                    report['browser_pages']+=1
                    print(f'BMW page {i+1}: {len(found)} unique vacancies',flush=True)
                    if len(found)==before:
                        report['repeated_pages']=report.get('repeated_pages',0)+1
                        if report['repeated_pages']>=3:
                            report['stop_reason']='repeated_pages'; break
                    else: report['repeated_pages']=0
                    nxt=page.get_by_role('button',name=nxt_pattern).or_(page.get_by_role('link',name=nxt_pattern))
                    visible=[x for x in nxt.all() if x.is_visible()]
                    if not visible or not visible[0].is_enabled() or visible[0].get_attribute('aria-disabled')=='true':
                        report['stop_reason']='next_missing_or_disabled'; break
                    if i+1==max_pages:
                        report['stop_reason']='page_limit'; break
                    visible[0].click(timeout=5000)
                    for _ in range(24):
                        page.wait_for_timeout(500)
                        if set(links(page.content())) != set(current): break
                report['candidate_links']=list(found.values())
                ordered=sorted((j for j in found.values() if eligible_title(j['title'].split('Veröffentlicht:')[0])),key=priority)
                report['student_title_candidates']=len(ordered)
                detail_page=context.new_page()
                for job in (ordered if production else ordered[:limit]):
                    if time.monotonic() >= deadline:
                        report['detail_stop_reason']='budget_exhausted'; break
                    record_cached = False
                    try:
                        record=cached_record(cache,job)
                        record_cached = bool(record)
                        if record: report['cache_hits']+=1
                        else:
                            response=detail_page.goto(job['url'],wait_until='domcontentloaded',timeout=30000)
                            if response and response.status>=400: raise ValueError('HTTP error')
                            detail_page.wait_for_timeout(1500)
                            record=detail(detail_page.content())
                            if normalize_record(record,job):
                                cache[job['url']]=dict(at=time.time(),hint=job['title'],record=record)
                        normalized=normalize_record(record,job)
                        processed += 1
                        if normalized: accepted.append(normalized)
                        review={'eligible':bool(normalized)}
                        if normalized:
                            try:
                                from main import evaluate_opportunity
                                review.update(evaluate_opportunity(normalized))
                            except Exception as e: review['matching_error']=type(e).__name__
                        sample={k:v for k,v in record.items() if k!='description'}
                        report['detail_samples'].append(dict(url=job['url'],search_hint=job['title'],matching_review=review,**sample))
                        print(f"BMW detail {len(report['detail_samples'])}: {record['method']} ({record['description_length']} chars)",flush=True)
                    except Exception as e:
                        report['errors'].append('detail:'+type(e).__name__)
                    if not record_cached: time.sleep(.5)
            finally: browser.close()
    except Exception as e: report['errors'].append('browser:'+type(e).__name__)
    finally:
        report['candidate_links']=list(found.values())
        report['accepted']=len(accepted)
        report['processed']=processed
        report['unprocessed']=max(0,report.get('student_title_candidates',0)-processed)
        try:
            tmp=CACHE.with_suffix('.tmp'); tmp.write_text(json.dumps(cache,ensure_ascii=False),encoding='utf-8'); tmp.replace(CACHE)
        except OSError: report['errors'].append('cache_write_failed')
        Path('bmw_diagnostic.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f"Saved bmw_diagnostic.json: {len(found)} links, {len(report['detail_samples'])} samples. Coverage unverified.")
    return accepted if production else report

def fetch_bmw():
    return diagnostic(production=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--diagnostic',action='store_true'); p.add_argument('--browser',action='store_true'); p.add_argument('--manual',action='store_true'); p.add_argument('--limit',type=int,default=20); p.add_argument('--max-pages',type=int,default=120); a=p.parse_args(); diagnostic(max(1,min(a.limit,50)),max(1,min(a.max_pages,200)),a.manual)
