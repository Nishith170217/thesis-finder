"""Experimental public Siemens HTML adapter; no authenticated requests."""
import argparse, json, logging, re, time, os
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote, parse_qs, urlencode, urlunsplit
import requests
from bs4 import BeautifulSoup
from portal_sources import jsonld, normalize, STUDENT
LOG=logging.getLogger(__name__)
SEARCH='https://jobs.siemens.com/de_DE/externaljobs/SearchJobs/?42386=%5B812132%5D&42386_format=17546&42390=%5B102154%5D&42390_format=17550&listFilterMode=1&folderRecordsPerPage=6&'

def allowed(url):
    p=urlsplit(url)
    return p.scheme=='https' and p.netloc=='jobs.siemens.com'

GENERIC_HINT=re.compile(r'^(mehr erfahren|learn more|details|jobdetails|apply|bewerben|view job)$',re.I)
THESIS=re.compile(r'thesis|masterarbeit|abschlussarbeit|bachelorarbeit|masterand',re.I)
def link_hint(a):
    for t in (a.get_text(' ',strip=True),a.get('aria-label',''),a.get('title','')):
        if t and not GENERIC_HINT.fullmatch(t): return t
    for parent in list(a.parents)[:5]:
        if parent.name in ('body','main','html'): break
        headings=parent.select('h2,h3,h4,h5,.article__header__text__title')
        texts=list(dict.fromkeys(n.get_text(' ',strip=True) for n in headings if n.get_text(' ',strip=True)))
        if len(texts)==1 and not GENERIC_HINT.fullmatch(texts[0]): return texts[0]
    return ''

def links(soup,base):
    jobs={}; pages=[]
    for a in soup.select('a[href]'):
        u=urljoin(base,a['href']).split('#')[0]
        if not allowed(u): continue
        path=urlsplit(u).path.lower()
        if re.search(r'/externaljobs/(jobdetail|jobdetails)/',path):
            hint=link_hint(a)
            if hint or u not in jobs: jobs[u]=hint
        elif '/externaljobs/searchjobs' in path and ('next' in (a.get('rel') or []) or re.search(r'^(next|weiter|›|»|\d+)$',a.get_text(' ',strip=True),re.I) or re.search(r'next|weiter',a.get('aria-label',''),re.I)):
            # Preserve the user-confirmed filter on pagination links.
            parts=urlsplit(u); query=parse_qs(parts.query,keep_blank_values=True)
            for k,v in parse_qs(urlsplit(SEARCH).query).items(): query[k]=v
            pages.append(urlunsplit(parts._replace(query=urlencode(query,doseq=True))))
    return jobs,pages

def vacancy_key(url):
    path=urlsplit(url).path.rstrip('/')
    return path.rsplit('/',1)[-1] if path.rsplit('/',1)[-1].isdigit() else path.lower()

def parse_fields(soup):
    fields={}
    for node in soup.select('.article__content__view__field, .field, dl'):
        label=node.select_one('.article__content__view__field__label, .field__label, dt')
        value=node.select_one('.article__content__view__field__value, .field__value, dd')
        if label and value:
            fields[label.get_text(' ',strip=True).lower().rstrip(':')]=value.get_text(' ',strip=True)
    return fields

STUDENT_LEVEL=re.compile(r'\b(student(?:s|isch\w*)?|studierende[nr]?|werkstudent\w*|praktikant\w*|intern(?:ship)?|abschlussarbeit\w*)\b',re.I)

def html_record(soup, hint='', report=None, url=''):
    fields=parse_fields(soup)
    generic=re.compile(r'^(job\s*details?|stellenbeschreibung|allgemeine informationen|general information|beschreibung|description|siemens|job description|ähnliche jobs|related jobs|stellenangebote|aufgaben|anforderungen|mehr erfahren|learn more|apply|bewerben|details)$',re.I)
    def valid(t):
        return bool(t and not generic.fullmatch(t.strip()))
    titles=[]
    for node in soup.select('meta[property="og:title"], meta[name="twitter:title"]'):
        titles.append(node.get('content','').strip())
    # Search hints are used for ordering only; detail metadata is authoritative.
    for selector in ('h1','[itemprop="title"]','main h2.title','.article--details h2.title','h2.title','.article--details h3.title'):
        titles.extend(n.get_text(' ',strip=True) for n in soup.select(selector))
    if soup.title:
        titles.append(re.split(r'\s+[|–]\s+|\s+-\s+Siemens',soup.title.get_text(' ',strip=True))[0])
    slug=unquote(urlsplit(url).path).rstrip('/').split('/')
    if len(slug)>2 and slug[-1].isdigit() and slug[-2].lower() not in ('jobdetail','jobdetails'):
        titles.append(slug[-2].replace('-',' '))
    titles=[t for t in dict.fromkeys(titles) if valid(t)]
    title=titles[0] if titles else ''
    level='; '.join(v for k,v in fields.items() if re.search(r'career level|experience level|erfahrungsniveau|erfahrungslevel|karrierestufe|berufserfahrung',k))
    employment='; '.join(v for k,v in fields.items() if re.search(r'employment type|beschäftigungsart|job type|stellenart|vertragsart',k))
    location='; '.join(v for k,v in fields.items() if re.search(r'location|standort|country|^land$|city|stadt|arbeitsort',k))
    country_node=soup.select_one('[itemprop="addressCountry"]')
    country=(country_node.get('content') or country_node.get_text(' ',strip=True)) if country_node else ''
    explicit=[v for k,v in fields.items() if k in ('country','land','country/region','land/region')]
    german=country.lower() in ('de','deu','germany','deutschland') or bool(re.search(r'\b(germany|deutschland)\b',location,re.I)) or any(v.lower() in ('de','deu') for v in explicit)
    if (country and country.lower() not in ('de','deu','germany','deutschland')) or any(v.lower() not in ('de','deu','germany','deutschland') for v in explicit): german=False
    nodes=soup.select('[itemprop="description"], .job-description, #job-description, .article__content__view__field--richtext, .article__content__view__field--rich-text, .job-section, .article__content__view__field--textarea, .article__content__view__field--html')
    for article in soup.select('.article--details'):
        if any(re.search(r'beschreibung|description|aufgaben|requirements|anforderungen',h.get_text(' ',strip=True),re.I) for h in article.select('h2,h3,h4')):
            nodes.append(article)
    for node in soup.select('.article--details .article__content__view__field__value'):
        parent=node.find_parent(class_='article__content__view__field')
        if parent and not parent.select_one('.article__content__view__field__label') and len(node.get_text(' ',strip=True))>=150:
            nodes.append(node)
    parts=[]
    for node in nodes:
        text=node.get_text(' ',strip=True)
        if text and not any(text in x for x in parts):
            parts=[x for x in parts if x not in text]; parts.append(text)
    text='\n'.join(parts)
    student=bool(STUDENT.search(title) or STUDENT_LEVEL.search(level) or STUDENT_LEVEL.search(employment))
    reason='missing_title' if not title else 'not_student_title' if not student else 'unknown_country' if not german else 'missing_description' if len(text)<100 else None
    if report is not None:
        report.update(title=title[:250], candidate_titles=[t[:250] for t in titles[:8]], field_labels=list(fields)[:30], location=location[:300], career_level=level[:200], employment_type=employment[:200], search_hint=hint[:250], page_title=soup.title.get_text(" ",strip=True)[:250] if soup.title else "", headings=[{"tag":n.name,"text":n.get_text(" ",strip=True)[:180]} for n in soup.select("h1,h2,h3")][:20], field_values={k:v[:200] for k,v in fields.items() if k in ("erfahrungsniveau","beschäftigungsart","vertragsart","standort(e)")}, description_candidates=[{"class":n.get("class",[]),"length":len(n.get_text(" ",strip=True))} for n in soup.select(".article--details .article__content__view__field__value, .job-section")][:25], description_length=len(text), rejection=reason)
    if reason: return None,reason
    return {'title':title,'description':text,'jobLocation':{'address':{'addressCountry':'DE','addressLocality':location}},'hiringOrganization':{'name':'Siemens'},'_student_level':level+'; '+employment},None

def structure(soup):
    # Only public markup structure; no raw HTML, scripts, cookies or form values.
    from collections import Counter
    return {'heading_tags':[n.name for n in soup.select('h1,h2,h3')][:20], 'script_types':dict(Counter(n.get('type','unspecified') for n in soup.select('script'))), 'classes':dict(Counter(c for n in soup.select('[class]') for c in n.get('class',[]) if re.fullmatch(r'[A-Za-z][A-Za-z_-]{1,80}',c)).most_common(60)), 'itemprops':sorted(set(n.get('itemprop') for n in soup.select('[itemprop]')))[:40]}

EXCLUDED = re.compile(r'\b(?:duale[rsn]?\s+(?:master|studium)|duales\s+masterprogramm|steinbeis\s+master|ferienjob\w*|holiday job\w*|dual master(?:\s+program)?)', re.I)
def eligible(job):
    return not EXCLUDED.search(job.get('title',''))

def fetch_siemens(diagnostic=False, sample=False):
    stats={'pages':0,'candidate_links':0,'detail_pages':0,'structured_records':0,'accepted':0,'errors':{},'coverage_verified':False,'html_records':0,'samples':[]}; jobs={}; candidates={}; seen=set(); queue=[SEARCH]; deadline=time.monotonic()+(120 if sample else 300)
    search_deadline=min(deadline,time.monotonic()+150)
    cache_path=Path('.details_Siemens_v74.json')
    cache={}
    if not sample:
        try:
            raw=json.loads(cache_path.read_text()); cache={k:v for k,v in raw.items() if isinstance(v,dict) and time.time()-v.get('at',0)<86400}
        except (OSError,ValueError,TypeError,AttributeError): pass
    stats.update(cache_hits=0,accepted_vacancies=[],search_hints=[],unprocessed=0,search_queue_remaining=0)
    processed=set()
    def error(k): stats['errors'][k]=stats['errors'].get(k,0)+1
    def get(s,u):
        if not allowed(u): return None
        try:
            r=s.get(u,timeout=(5,10),allow_redirects=False)
            if r.status_code!=200: error('http_'+str(r.status_code)); return None
            return BeautifulSoup(r.text,'html.parser')
        except requests.RequestException: error('request_failed'); return None
    def collect(soup,u,detail=False):
        records=list(jsonld(soup))
        if detail and not records:
            report={}
            d,reason=html_record(soup,candidates.get(u,''),report,u)
            if len(stats['samples'])<5: stats['samples'].append({**structure(soup), **report})
            if d: records=[d]; stats['html_records']+=1
            else: error(reason)
        if detail and records and not records[0].get('_student_level') and len(stats['samples'])<5 and not any('rejection' in x for x in stats['samples']): stats['samples'].append(structure(soup))
        for d in records:
            stats['structured_records']+=1
            target=urljoin(u,d.get('url') or (u if detail else ''))
            if not allowed(target) or (not detail and target==u): continue
            try:
                original=d.get('title','')
                if not STUDENT.search(original) and STUDENT_LEVEL.search(d.get('_student_level','')):
                    j=normalize({**d,'title':original+' (student assistant)'},target,'Siemens')
                    if j: j['title']=original; j['tags']=[d['_student_level']]
                else: j=normalize(d,target,'Siemens')
            except (TypeError,AttributeError,ValueError): error('invalid_schema'); continue
            if j and eligible(j): j['source']='Siemens'; jobs[vacancy_key(target)]=j
            elif j: error('excluded_program')
            else: error('not_normalized')
    with requests.Session() as s:
        while queue and len(seen)<(2 if sample else 60) and time.monotonic()<search_deadline:
            u=queue.pop(0)
            if u in seen: continue
            seen.add(u); LOG.info('Siemens: search page %s',len(seen)); soup=get(s,u)
            if soup is None: continue
            stats['pages']+=1; collect(soup,u); found,pages=links(soup,u); candidates.update({u:t for u,t in found.items() if t or u not in candidates}); queue.extend(p for p in pages if p not in seen and p not in queue); time.sleep(.5)
        stats['candidate_links']=len(candidates)
        stats['search_queue_remaining']=len(queue)
        stats['search_hints']=[{'title':t,'url':u} for u,t in candidates.items()][:400]
        unique={}
        for u in candidates: unique.setdefault(vacancy_key(u),u)
        ordered=sorted(unique.values(),key=lambda u: (not bool(THESIS.search(candidates[u])),not bool(STUDENT.search(candidates[u])),bool(candidates[u]),u))
        if not sample:
            def cached(u):
                e=cache.get(vacancy_key(u),{})
                return e.get('url')==u and e.get('hint')==candidates[u] and e.get('status') in ('accepted','not_student_title','excluded_program')
            ordered.sort(key=lambda u: not cached(u))
        requests_made=0
        for i,u in enumerate(ordered,1):
            key=vacancy_key(u)
            if key in jobs: processed.add(key); continue
            entry=cache.get(key,{})
            if not sample and entry.get('url')==u and entry.get('hint')==candidates[u] and entry.get('status') in ('accepted','not_student_title','excluded_program'):
                if entry['status']=='accepted' and isinstance(entry.get('job'),dict): 
                    if eligible(entry['job']): jobs[key]=entry['job']
                    else: error('excluded_program'); entry['status']='excluded_program'; entry['job']=None
                elif entry['status']=='not_student_title': error('cached_not_student')
                elif entry['status']=='excluded_program': error('excluded_program')
                else: entry={}
                if entry: stats['cache_hits']+=1; processed.add(key); continue
            if requests_made >= (5 if sample else 300): error('detail_limit'); break
            if time.monotonic()>=deadline: error('budget_exhausted'); break
            requests_made+=1
            LOG.info('Siemens: detail %s/%s',i,len(ordered)); soup=get(s,u)
            if soup is not None:
                stats['detail_pages']+=1
                before=stats['errors'].get('not_student_title',0); excluded_before=stats['errors'].get('excluded_program',0)
                collect(soup,u,True)
                excluded=stats['errors'].get('excluded_program',0)>excluded_before
                if key in jobs or excluded or stats['errors'].get('not_student_title',0)>before: processed.add(key)
                if key in jobs or excluded or stats['errors'].get('not_student_title',0)>before:
                    cache[key]={'at':time.time(),'url':u,'hint':candidates[u],'status':'accepted' if key in jobs else 'excluded_program' if excluded else 'not_student_title','job':jobs.get(key)}
            time.sleep(.5)
        stats['unprocessed']=len(set(unique)-processed)
    if not sample:
        try:
            tmp=cache_path.with_suffix('.tmp'); tmp.write_text(json.dumps(cache,ensure_ascii=False)); os.replace(tmp,cache_path)
        except OSError: error('cache_write_failed')
    stats['accepted_vacancies']=[{k:j.get(k) for k in ('title','location','url')} for j in jobs.values()]
    stats['accepted']=len(jobs)
    if diagnostic:
        from main import evaluate_opportunity
        stats['matching_review']=[{'title':j['title'],'url':j['url'],'evaluation':evaluate_opportunity(j)} for j in jobs.values()]
    if diagnostic: Path('siemens_diagnostic.json').write_text(json.dumps(stats,indent=2))
    LOG.info('Siemens: %s normalized jobs; %s cache hits; %s unprocessed; coverage unverified',len(jobs),stats['cache_hits'],stats['unprocessed'])
    return list(jobs.values())

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--diagnostic',action='store_true'); p.add_argument('--sample',action='store_true'); a=p.parse_args(); logging.basicConfig(level=logging.INFO); print(len(fetch_siemens(a.diagnostic,a.sample)))
