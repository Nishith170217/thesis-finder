"""Experimental Audi OData reader; endpoint observed in public portal diagnostics."""
import argparse, json, logging, re, time
from pathlib import Path
from urllib.parse import urljoin, urlsplit, quote
import requests
from bs4 import BeautifulSoup
from portal_sources import STUDENT
from audi_browser import URL, candidate_links, extract
LOG=logging.getLogger(__name__)
API='https://careers.audi.com/EREC_OPEN_DESTINATION/sap/opu/odata/sap/zaudi_ui_open_srv/JobSet'

def unpack(payload):
    d=payload.get('d',payload)
    if not isinstance(d,dict): raise ValueError('Unexpected OData envelope')
    rows=d.get('results',d.get('value'))
    if not isinstance(rows,list) or any(not isinstance(x,dict) for x in rows): raise ValueError('Missing OData collection')
    return rows,d.get('__next',d.get('@odata.nextLink'))

GERMAN_CITY = re.compile(r'\b(ingolstadt|neckarsulm|münchen|munich|berlin|stuttgart|neuburg an der donau|neuburg|heilbronn|erlangen|nürnberg|nuremberg|wolfsburg)\b', re.I)
GERMAN_COUNTRY = {'de','deu','germany','deutschland','276'}

def address_lines(row):
    a=row.get('Address')
    return [a[k].strip() for k in (f'Line{i:02d}' for i in range(10)) if isinstance(a,dict) and isinstance(a.get(k),str) and a[k].strip()]

def normalize_row(row, reasons=None):
    from datetime import datetime, timezone
    def reject(reason):
        if reasons is not None: reasons[reason]=reasons.get(reason,0)+1
        return None
    def get(obj,*keys):
        if not isinstance(obj,dict): return ''
        fields={k.lower():v for k,v in obj.items()}
        return next((fields[k.lower()].strip() for k in keys if isinstance(fields.get(k.lower()),str) and fields[k.lower()].strip()),'')
    title=get(row,'Title','JobTitle')
    if row.get('IsExpired') is True: return reject('expired')
    if not (STUDENT.search(title) or re.search(r'master[ -]?thesis|master[ -]?arbeit|bachelor[ -]?thesis|bachelor[ -]?arbeit|abschluss[ -]?arbeit|studentische hilfskraft|\btheses\b',title,re.I)): return reject('not_student_title')
    address=row.get('Address'); loc=row.get('Location')
    country=get(address,'Country','CountryCode','CountryKey','Land1','CountryName','AddressCountry') or get(loc,'Country','CountryCode','CountryKey','CountryName') or get(row,'Country','CountryCode')
    city=get(address,'City','CityName','Ort','Ort01','Locality','AddressLocality') or get(loc,'City','CityName','LocationName','Name','Description','Text') or get(row,'City')
    if country and country.lower() not in GERMAN_COUNTRY: return reject('foreign_country')
    if row.get('ZIsForeignCompany') is True: return reject('foreign_company')
    lines=address_lines(row)
    if not country:
        country=next((v for v in lines if v.lower() in GERMAN_COUNTRY),'')
    # Match city names, not arbitrary address text or deferred URLs.
    candidates=[city]+lines
    match=next((m for v in candidates if (m:=GERMAN_CITY.search(v))),None)
    if not city and match: city=match.group(0)
    if not country and not match: return reject('unknown_country')
    desc=' '.join(BeautifulSoup(get(row,k),'html.parser').get_text(' ',strip=True) for k in ('ProjectDesc','TaskDesc','DepartmentDesc','AdditionalInfo','JobDescription','Description')).strip()
    if not desc: return reject('missing_description')
    link=get(row,'JobDetailsUrl','JobUrl','ApplicationUrl'); link=urljoin(URL,link) if link else ''
    if not link or urlsplit(link).hostname!='careers.audi.com' or urlsplit(link).scheme!='https': return reject('missing_or_unverified_url')
    date=None; raw=get(row,'ZPublicationDate')
    try:
        m=re.fullmatch(r'/Date\((-?\d+)(?:[+-]\d{4})?\)/',raw)
        date=int(m.group(1))//1000 if m else int(datetime.fromisoformat(raw.replace('Z','+00:00')).replace(tzinfo=timezone.utc).timestamp())
    except (ValueError,OverflowError): pass
    return dict(title=title,description=desc,company_name=get(row.get('Company'),'Name','CompanyName','Description','Text') or 'Audi',location=', '.join(filter(None,[city,'Germany'])),url=link,created_at=date,tags=[],remote=False,source='Audi',job_id=get(row,'JobID'),application_url=get(row,'ApplicationUrl'),posting_language=get(row,'ZLanguage'),employment_start=row.get('ZEmploymentStartDate'),employment_end=row.get('ZEmploymentEndDate'))

DETAIL_FIELDS=('ProjectDesc','TaskDesc','DepartmentDesc','AdditionalInfo','JobDescription','Description')

def detail_text(row):
    return ' '.join(BeautifulSoup(row.get(k) or '', 'html.parser').get_text(' ',strip=True) for k in DETAIL_FIELDS if isinstance(row.get(k),str)).strip()

def detail_priority(row):
    title=str(row.get('Title',''))
    return (not bool(re.search(r'thesis|abschlussarbeit|masterarbeit|bachelorarbeit',title,re.I)),not bool(re.search(r'\b(ai|ki|ml)\b|machine learning|deep learning|computer vision|daten|data|künstliche intelligenz|robot|software|algorithm|neural',title,re.I)))

def detail_candidates(row):
    # Prefer the server-provided entity URI; guessed key syntax is a fallback only.
    meta=row.get('__metadata') or {}
    uri=meta.get('uri') if isinstance(meta,dict) else None
    jobid=row.get('JobID')
    candidates=[uri]
    if isinstance(jobid,str) and jobid:
        candidates.append(API+"('"+quote(jobid.replace("'","''"),safe='')+"')")
    candidates.append(row.get('JobDetailsUrl'))
    out=[]
    for u in candidates:
        if not isinstance(u,str) or not u: continue
        u=urljoin(API,u); p=urlsplit(u)
        if p.scheme=='https' and p.netloc=='careers.audi.com' and 'EREC_AUTH_DESTINATION' not in p.path.upper() and not p.fragment and u not in out:
            out.append(u)
    return out

def fetch_detail(session,row,deadline,stats):
    for u in detail_candidates(row):
        if time.monotonic()>=deadline: break
        try:
            api=urlsplit(u).path.startswith(urlsplit(API).path)
            r=session.get(u,params={'$format':'json'} if api else None,timeout=(4,8),allow_redirects=False)
            key='http_'+str(r.status_code); stats[key]=stats.get(key,0)+1
            if r.status_code!=200: continue
            try:
                payload=r.json(); entity=payload.get('d',payload)
                if isinstance(entity,dict) and isinstance(entity.get('results'),list) and len(entity['results'])==1: entity=entity['results'][0]
                if not isinstance(entity,dict): continue
                if entity.get('JobID') and entity['JobID']!=row.get('JobID'): continue
                if entity.get('Title') and entity['Title']!=row.get('Title'): continue
                merged=dict(row)
                for k in DETAIL_FIELDS:
                    if isinstance(entity.get(k),str) and entity[k].strip(): merged[k]=entity[k]
                if detail_text(merged): return merged
            except (ValueError,AttributeError):
                # Only structured JobPosting descriptions, never generic portal text.
                from portal_sources import jsonld
                for item in jsonld(BeautifulSoup(r.text,'html.parser')):
                    if item.get('title','').strip()==str(row.get('Title','')).strip() and isinstance(item.get('description'),str):
                        merged=dict(row,JobDescription=item['description'])
                        if detail_text(merged): return merged
        except (requests.RequestException,ValueError,TypeError):
            stats['request_error']=stats.get('request_error',0)+1
    return row

CACHE_PATH=Path('.details_Audi.json')
CACHE_TTL=86400

def load_detail_cache():
    try:
        data=json.loads(CACHE_PATH.read_text(encoding='utf-8'))
        return {k:v for k,v in data.items() if isinstance(v,dict) and isinstance(v.get('at'),(int,float)) and 0<=time.time()-v['at']<CACHE_TTL and isinstance(v.get('fields'),dict)}
    except (OSError,ValueError,AttributeError): return {}

def cache_signature(row):
    return [row.get(k) for k in ('Title','Posting','ZPublicationDate','JobDetailsUrl')]

def cached_detail(session,row,deadline,stats,cache):
    key=row.get('JobID'); entry=cache.get(key,{})
    if key and entry.get('signature')==cache_signature(row):
        merged=dict(row,**{k:v for k,v in entry['fields'].items() if k in DETAIL_FIELDS and isinstance(v,str)})
        if detail_text(merged):
            stats['cache_hit']=stats.get('cache_hit',0)+1
            return merged
    merged=fetch_detail(session,row,deadline,stats)
    if key and detail_text(merged):
        cache[key]={'at':time.time(),'signature':cache_signature(row),'fields':{k:merged[k] for k in DETAIL_FIELDS if isinstance(merged.get(k),str)}}
    return merged

def save_detail_cache(cache):
    try:
        tmp=CACHE_PATH.with_suffix('.tmp'); tmp.write_text(json.dumps(cache,ensure_ascii=False),encoding='utf-8'); tmp.replace(CACHE_PATH)
    except OSError: LOG.warning('Audi detail cache could not be saved')

def fetch_audi(interactive=False,diagnostic=False):
    jobs={}; seen=set(); schemas={}; nested={}; reasons={}; count=0; location_shapes={}; unknown=[]; deadline=time.monotonic()+120; error=None; pending=[]; detail_stats={}; incomplete=[]; cache={}; persistent=load_detail_cache()
    try:
        with requests.Session() as s:
            s.headers.update({'Accept':'application/json','User-Agent':'ThesisAssistant/6.6'})
            url=API; params={'$format':'json','$top':100,'$skip':0,'$expand':'Location,ContractType,HierarchyLevel'}
            for page in range(30):
                if time.monotonic()>deadline: break
                LOG.info('Audi OData: requesting page %d',page+1)
                r=s.get(url,params=params,timeout=(5,10),allow_redirects=False)
                if page==0 and r.status_code in (400,501) and params and '$expand' in params:
                    LOG.info('Audi: expansion unsupported; retrying basic collection')
                    params.pop('$expand')
                    r=s.get(url,params=params,timeout=(5,10),allow_redirects=False)
                if r.status_code!=200: raise ValueError('HTTP '+str(r.status_code))
                rows,nxt=unpack(r.json()); count+=len(rows)
                for row in rows:
                    for k,v in row.items(): schemas[k]=type(v).__name__
                    # Only share field names/types, never raw values or session data.
                    for k in ('Address','Location','Company','ContractType','HierarchyLevel'):
                        if isinstance(row.get(k),dict):
                            nested.setdefault(k,{}).update({n:type(v).__name__ for n,v in row[k].items()})
                    # Diagnostic uses only recognized city/country tokens and field occupancy.
                    lines=address_lines(row)
                    shape=str([i for i in range(10) if isinstance(row.get('Address'),dict) and row['Address'].get(f'Line{i:02d}')])
                    location_shapes[shape]=location_shapes.get(shape,0)+1
                    before=reasons.get('unknown_country',0)
                    j=normalize_row(row,reasons)
                    if reasons.get('unknown_country',0)>before and len(unknown)<30:
                        # Local review file only: public vacancy title and location fields, no recruiter data.
                        unknown.append({'title':row.get('Title'),'address_lines':lines,'filter_locations':row.get('FilterLocations'),'foreign_company':row.get('ZIsForeignCompany')})
                    if j: jobs[j['job_id'] or j['url']]=j
                    elif not detail_text(row):
                        probe={}
                        normalize_row(row,probe)
                        if 'missing_description' in probe: pending.append(row)
                LOG.info('Audi OData: %d raw rows, %d normalized student jobs',count,len(jobs))
                if nxt:
                    url=urljoin(API,nxt); p=urlsplit(url)
                    if p.scheme!='https' or p.netloc!='careers.audi.com' or p.path!=urlsplit(API).path or url in seen: raise ValueError('Unexpected or repeated continuation URL')
                    seen.add(url); params=None
                else: break
                time.sleep(0.5)
            else: LOG.warning('Audi: page cap reached')
            for i,row in enumerate(sorted(pending,key=detail_priority),1):
                key=row.get('JobID') or row.get('JobDetailsUrl')
                if i<=90 and time.monotonic()<deadline:
                    LOG.info('Audi: detail %d/%d',i,len(pending))
                    if key not in cache: cache[key]=cached_detail(s,row,deadline,detail_stats,persistent)
                    j=normalize_row(cache[key])
                    if j:
                        jobs[j['job_id'] or j['url']]=j
                        reasons['missing_description']-=1
                        continue
                incomplete.append({'title':row.get('Title'),'reason':'detail unavailable or budget exhausted'})
    except (requests.RequestException,ValueError,TypeError) as e:
        error=type(e).__name__; LOG.warning('Audi OData unavailable or unexpected response: %s',error)
    save_detail_cache(persistent)
    LOG.info("Audi: %d cached details reused",detail_stats.get("cache_hit",0))
    if diagnostic:
        Path('audi_odata_diagnostic.json').write_text(json.dumps({'raw_rows':count,'normalized_jobs':len(jobs),'fields':schemas,'nested_fields':nested,'rejection_counts':reasons,'address_line_occupancy':location_shapes,'unknown_location_samples':len(unknown),'detail_http_counts':detail_stats,'detail_candidates':len(pending),'incomplete_count':len(incomplete),'error':error},indent=2),encoding='utf-8')
        Path('audi_incomplete_review.json').write_text(json.dumps(incomplete,ensure_ascii=False,indent=2),encoding='utf-8')
        Path('audi_location_review.json').write_text(json.dumps(unknown,ensure_ascii=False,indent=2),encoding='utf-8')
    LOG.info('Audi: %d normalized jobs; coverage unverified; rejected: %s',len(jobs),reasons)
    return list(jobs.values())

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--diagnostic',action='store_true'); p.add_argument('--browser',action='store_true'); p.add_argument('--interactive',action='store_true'); a=p.parse_args(); logging.basicConfig(level=logging.INFO)
    if a.browser:
        from audi_browser import fetch_audi as browser_fetch
        print(len(browser_fetch(a.interactive,a.diagnostic)))
    else: print(len(fetch_audi(diagnostic=a.diagnostic)))
