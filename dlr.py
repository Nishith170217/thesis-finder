"""Public DLR portal adapter with bounded discovery and validated detail cache."""
import argparse, json, re, time, os, logging
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit, parse_qs, urlencode
import requests
from bs4 import BeautifulSoup

BASE='https://jobs.dlr.de'
CATEGORY='/go/Alle-Stellen/9261201/'
FILTER=json.dumps({'mfield1':['Studien- & Abschlussarbeit','Praktikum']},ensure_ascii=False,separators=(',',':'))
def search_url(page):
    return BASE+CATEGORY+'?'+urlencode({'markerViewed':'','carouselIndex':'','facetFilters':FILTER,'pageNumber':page})
SEARCH=search_url(0)
JOB=re.compile(r'^/(?:default/)?job/[^/]+/(\d+)-(de_DE|en_GB|en_US)/?$')
STUDENT=re.compile(r'master|thesis|abschlussarbeit|praktik|internship|student|werkstudent|bachelor',re.I)

def links(soup):
    out={}
    for a in soup.select('a[href]'):
        u=urlsplit(urljoin(BASE,unescape(a['href']))); m=JOB.fullmatch(u.path)
        if u.scheme=='https' and u.netloc=='jobs.dlr.de' and m:
            k=m[1]; item={'url':BASE+u.path,'title':a.get_text(' ',strip=True)}
            if k not in out or (m[2]=='de_DE' and '-de_DE' not in out[k]['url']): out[k]=item
    return out

def parse(soup):
    title=soup.select_one('h1, [itemprop="title"]')
    text=soup.get_text('\n',strip=True)
    def field(names):
        m=re.search(r'(?:^|\n)(?:'+names+r')\s*:\s*([^\n]+)',text,re.I)
        return m[1].strip() if m else ''
    start=re.search(r'(?:^|\n)(?:Deine Aufgaben|Ihre Aufgaben|Your tasks|Das erwartet dich|Das erwartet Sie|Your mission|Dein Aufgabenbereich)\s*:?\s*\n',text,re.I)
    end=re.search(r'(?:^|\n)(?:Das bieten wir dir|Das bieten wir Ihnen|Wir bieten|We offer|What we offer|Fragen zu dieser Position|Questions about this position)\b',text[start.end():],re.I) if start else None
    desc=text[start.end():start.end()+end.start()] if start and end else ''
    return dict(title=title.get_text(' ',strip=True) if title else '',location=field('Arbeitsort|Place of work'),career_level=field('Karrierestufe|Career level'),start_date=field('Eintrittsdatum|Starting date'),duration=field('Dauer der Beschäftigung|Duration of contract'),description=desc,description_length=len(desc),section_validated=len(desc)>=150 and bool(re.search(r'Das bringst du mit|Das bringen Sie mit|Ihr Profil|Dein Profil|Your profile|What you bring|What you need|Deine Qualifikationen|Ihre Qualifikationen|Deine Voraussetzungen|Your qualifications',desc,re.I)),headings=[h.get_text(' ',strip=True)[:150] for h in soup.select('h1,h2,h3,h4')][:20])

def structure(soup):
    paths=[]
    for a in soup.select('a[href]'):
        u=urlsplit(urljoin(BASE,unescape(a['href'])))
        if u.netloc=='jobs.dlr.de' and '/job/' in u.path:
            paths.append(u.path[:300])
    return {'title':soup.title.get_text(strip=True)[:150] if soup.title else '',
            'anchor_count':len(soup.select('a[href]')), 'job_paths':list(dict.fromkeys(paths))[:30],
            'headings':[h.get_text(' ',strip=True)[:150] for h in soup.select('h1,h2,h3')][:20]}

LEVELS={'Studien- & Abschlussarbeit','Praktikum','Studentische Tätigkeit'}
CITIES=set('Oberpfaffenhofen|Köln|Stuttgart|Ulm|Göttingen|Braunschweig|Cochstedt|Bremen|Berlin|Hamburg|Jena|Dresden|Bonn|Augsburg|München|Weßling|Lampoldshausen|Stade|Oldenburg|Cottbus|Neustrelitz|Trauen|Jülich|Sankt Augustin|Bremerhaven|Hannover|Zittau|Aachen|Darmstadt|Leipzig|Regensburg|Ilmenau|Kiel'.split('|'))
CACHE=Path('.details_DLR_v94.json')
def normalize(item, record):
    if not record.get('section_validated') or record.get('title','').casefold()!=item['title'].casefold(): return None
    if not set(record['career_level'].split(', ')) & LEVELS: return None
    title=record['title']
    if re.search(r'bachelorarbeit|bachelor thesis',title,re.I) and not re.search('master',title,re.I): return None
    if not record['location'] or not all(c.strip() in CITIES for c in record['location'].split(',')): return None
    duration=record['duration']; label='End date' if re.fullmatch(r'\d{2}\.\d{2}\.\d{4}',duration) else 'Duration'
    return dict(title=title,description=record['description']+'\nStart date: '+record['start_date']+'\n'+label+': '+duration,location=record['location']+', Germany',company_name='DLR',source='DLR',url=item['url'],tags=[],remote=False,created_at=None)

def api_batch(data):
    out={}
    for row in data.get('jobSearchResult', []):
        if not isinstance(row,dict) or not isinstance(row.get('response'),dict): continue
        r=row['response']; k=str(r.get('id','')); title=r.get('unifiedStandardTitle'); slug=r.get('urlTitle')
        if not k.isdigit() or not isinstance(title,str) or not isinstance(slug,str): continue
        from urllib.parse import quote
        url=BASE+'/default/job/'+quote(unescape(slug),safe='%()-_,')+'/'+k+'-de_DE'
        if not JOB.fullmatch(urlsplit(url).path): continue
        out[k]=dict(url=url,title=title)
    return out

def diagnostic(limit=300, production=False):
    jobs=[]
    report=dict(version='9.4',errors=[],pages=[],samples=[],accepted=[],candidates=[],coverage_verified=False,filters_verified=False,cache_hits=0,api_pages=[],unprocessed=0)
    found={}; processed=set(); deadline=time.monotonic()+600
    try: cache=json.loads(CACHE.read_text()); cache=cache if isinstance(cache,dict) else {}
    except (OSError,ValueError): cache={}
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=production)
            try:
                page=browser.new_page(); captured=[]
                def capture(response):
                    if response.url==BASE+'/services/recruiting/v1/jobs' and response.status==200:
                        try:
                            body=response.request.post_data_json; data=response.json()
                            if isinstance(body,dict) and 'jobSearchResult' in data and not body.get('facetingOnly'): captured.append((body,data))
                        except Exception: pass
                page.on('response',capture)
                page.goto(SEARCH,wait_until='domcontentloaded',timeout=30000)
                page.wait_for_selector('a[href*="/job/"]',timeout=20000); page.wait_for_timeout(1000)
                if captured:
                    body,data=captured[0]
                    # Replay only known public search fields, never session or authentication values.
                    allowed={'locale','pageNumber','sortBy','keywords','location','facetFilters','brand','skills','categoryId'}
                    payload={k:v for k,v in body.items() if k in allowed}; payload['alertId']=''
                    report['filters_verified']=set(payload.get('facetFilters',{}).get('mfield1',[]))=={'Studien- & Abschlussarbeit','Praktikum'}
                    try:
                        for i in range(30):
                            if time.monotonic()>deadline: break
                            payload['pageNumber']=i
                            r=page.request.post(BASE+'/services/recruiting/v1/jobs',data=payload,timeout=15000,max_redirects=0)
                            if r.status!=200: raise ValueError('api_status')
                            data=r.json(); batch=api_batch(data); total=data.get('totalJobs')
                            if total is not None:
                                total=int(total); report['reported_total']=total
                            new=len(set(batch)-set(found)); found.update(batch); report['api_pages'].append(dict(page=i,links=len(batch),new=new))
                            if not batch or not new or (total is not None and len(found)>=total): break
                            time.sleep(.5)
                    except Exception as e: report['errors'].append('api:'+type(e).__name__)
                # Always verify generated URLs against rendered links where available; recover missing IDs.
                for i in range(30):
                    if time.monotonic()>deadline: break
                    try:
                        page.goto(search_url(i),wait_until='domcontentloaded',timeout=30000)
                        page.wait_for_selector('a[href*="/job/"]',timeout=10000); page.wait_for_timeout(1500)
                        soup=BeautifulSoup(page.content(),'html.parser'); batch=links(soup); new=len(set(batch)-set(found)); found.update(batch)
                        m=re.search(r'(\d+)\s+bis\s+(\d+)\s+von\s+([\d.]+)\s+Ergebnissen',soup.get_text(' ',strip=True))
                        report['pages'].append(dict(page=i,links=len(batch),new=new))
                        if m:
                            report['reported_total']=int(m[3].replace('.',''))
                            if int(m[2])>=report['reported_total']: break
                    except Exception as e: report['errors'].append('browser_search:'+type(e).__name__)
                ordered=sorted(found.items(),key=lambda kv:(not bool(re.search('master|thesis|abschlussarbeit',kv[1]['title'],re.I)),not bool(re.search(r'\bKI\b|AI|learning|robot|vision|daten',kv[1]['title'],re.I))))
                for k,item in ordered[:limit]:
                    if time.monotonic()>deadline: break
                    try:
                        entry=cache.get(k,{})
                        cached=False
                        if isinstance(entry,dict) and entry.get('item')==item and time.time()-entry.get('at',0)<86400 and isinstance(entry.get('record'),dict):
                            record=entry['record']; report['cache_hits']+=1; cached=True
                        else:
                            page.goto(item['url'],wait_until='domcontentloaded',timeout=20000); page.wait_for_timeout(1000)
                            record=parse(BeautifulSoup(page.content(),'html.parser'))
                        job=normalize(item,record)
                        sample={k:v for k,v in record.items() if k!='description'}; sample['url']=item['url']; sample['eligible']=bool(job)
                        if job:
                            if not cached: cache[k]=dict(item=item,at=time.time(),record=record)
                            jobs.append(job)
                            if not production:
                                from main import evaluate_opportunity
                                sample['matching_review']=evaluate_opportunity(job)
                            report['accepted'].append(dict(url=item['url'],title=job['title'],location=job['location']))
                        report['samples'].append(sample); processed.add(k)
                    except Exception as e: report['errors'].append('detail:'+type(e).__name__)
            finally: browser.close()
    except Exception as e: report['errors'].append('browser:'+type(e).__name__)
    finally:
        report['candidates']=list(found.values()); report['unprocessed']=len(set(found)-processed); report['count_matches_reported_total']=bool(report.get('reported_total') and len(found)==report['reported_total'])
        tmp=CACHE.with_suffix('.tmp'); tmp.write_text(json.dumps(cache,ensure_ascii=False),encoding='utf-8'); os.replace(tmp,CACHE)
        if not production: Path('dlr_diagnostic.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('DLR:',len(found),'vacancies,',len(report['accepted']),'eligible,',report['unprocessed'],'unprocessed')
    logging.getLogger(__name__).info('DLR coverage unverified; errors=%s',report['errors'])
    return jobs

def fetch_dlr():
    return diagnostic(production=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--diagnostic',action='store_true',required=True); p.add_argument('--limit',type=int,default=300); args=p.parse_args(); diagnostic(max(1,min(args.limit,300)))
