"""Infineon V10.3: bounded, read-only public API adapter."""
import argparse
import json
import logging
import re
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from bs4 import BeautifulSoup

BASE = 'https://jobs.infineon.com'
SEARCH = '/api/pcsx/search'
DETAIL = '/api/pcsx/position_details'

def search_url(start=0):
    return BASE+'/careers?'+urlencode({'start':start,'location':'germany','sort_by':'distance','filter_include_remote':0,'filter_include_relocation':0,'filter_join_as':'student/intern,trainee'})

def unpack(payload):
    data = payload.get('data')
    if not isinstance(data, dict):
        raise ValueError('missing data')
    return data

def batch(data):
    rows = data.get('positions')
    if not isinstance(rows,list): raise ValueError('missing positions')
    return {str(r['id']): {k:r.get(k) for k in ('id','name','locations','standardizedLocations','postedTs','workLocationOption')} for r in rows if isinstance(r,dict) and str(r.get('id','')).isdigit() and isinstance(r.get('name'),str)}

def detail_record(data, item):
    if str(data.get('id')) != str(item['id']): raise ValueError('identity mismatch')
    if data.get('name','').strip().casefold()!=item['name'].strip().casefold(): raise ValueError('title mismatch')
    raw=data.get('jobDescription')
    if not isinstance(raw,str): raise ValueError('missing description')
    soup=BeautifulSoup(raw,'html.parser')
    for tag in soup(['script','style']): tag.decompose()
    description=soup.get_text(' ',strip=True)
    record={k:data.get(k) for k in ('id','name','locations','standardizedLocations','location','postedTs','workLocationOption','efcustomTextDurationOfEmployment','efcustomTextJoinAs')}
    record.update(description=description,description_length=len(description),description_present=len(description)>=150,url=BASE+'/careers?'+urlencode({'pid':item['id']}))
    return record

LOG = logging.getLogger(__name__)
CACHE = Path('.details_Infineon_v103.json')

def normalize(record):
    title = record.get('name') or ''
    locations = record.get('standardizedLocations') or []
    if not isinstance(locations, list) or not locations or not all(isinstance(x,str) and x.rsplit(',',1)[-1].strip().upper() == 'DE' for x in locations):
        return None, 'country_unverified'
    levels = record.get('efcustomTextJoinAs') or []
    if not isinstance(levels,list) or 'student/intern' not in [str(x).casefold() for x in levels]:
        return None, 'career_level'
    if re.search(r'gruppenpraktikum|schülerpraktik|schuelerpraktik|school internship|duales studium|trainee programme|trainee program',title,re.I):
        return None, 'excluded_program'
    if re.search(r'bachelorarbeit|bachelor.s thesis|bachelor thesis',title,re.I) and not re.search(r'master|abschlussarbeiten',title,re.I):
        return None, 'bachelor_only'
    description = record.get('description') or ''
    if len(description)<150: return None, 'missing_description'
    cities = record.get('locations') or []
    if not isinstance(cities,list) or not all(isinstance(x,str) for x in cities): return None, 'location_unverified'
    if not cities: return None, 'location_unverified'
    location = ', '.join(re.sub(r',\s*(Germany|Deutschland)$','',x,flags=re.I) for x in cities)+', Germany'
    company = 'MOTEON GmbH' if 'MOTEON GmbH' in title else 'Infineon'
    return dict(title=title,description=description,company_name=company,location=location,url=record['url'],created_at=record.get('postedTs'),tags=[],remote=str(record.get('workLocationOption')).lower() in ('remote','fully remote'),source='Infineon'), None

def load_cache():
    try:
        data=json.loads(CACHE.read_text(encoding='utf-8'))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError): return {}

def save_cache(cache):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=CACHE.parent,delete=False) as f:
        json.dump(cache,f,ensure_ascii=False); name=f.name
    try: os.replace(name,CACHE)
    finally:
        if os.path.exists(name): os.unlink(name)

def cached(cache,item):
    entry=cache.get(str(item['id']))
    if not isinstance(entry,dict) or entry.get('item')!=item: return None
    stamp=entry.get('time'); record=entry.get('record')
    if not isinstance(stamp,(int,float)) or not 0<=time.time()-stamp<86400 or not isinstance(record,dict): return None
    return record if record.get('description_present') and str(record.get('id'))==str(item['id']) else None

def diagnostic(pages=30,limit=300,production=False):
    report={'version':'10.3','capture_events':[],'pages':[],'samples':[],'errors':[],'coverage_verified':False,'filters_verified':False}
    jobs=[]; cache=load_cache(); report['cache_hits']=0
    captured={}; found={}; totals=[]; deadline=time.monotonic()+600
    def error(stage,e): report['errors'].append({'stage':stage,'type':type(e).__name__})
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=production)
            page=browser.new_page()
            def response(r):
                try:
                    u=urlsplit(r.url)
                    if u.scheme!='https' or u.netloc!='jobs.infineon.com' or u.path not in (SEARCH,DETAIL) or r.status!=200 or r.request.method!='GET': return
                    q=parse_qs(u.query,keep_blank_values=True)
                    allowed={'domain','filter_join_as','location','query','sort_by','start'} if u.path==SEARCH else {'domain','hl','position_id','queried_location'}
                    report['capture_events'].append({'path':u.path,'query_keys':sorted(q),'status':r.status})
                    q={k:v for k,v in q.items() if k in allowed}
                    data=unpack(r.json())
                    if u.path not in captured: captured[u.path]=(q,data)
                except Exception as e: error('capture',e)
            page.on('response',response)
            page.goto(search_url()+'&pid=563808971991308',wait_until='domcontentloaded',timeout=30000)
            for _ in range(120):
                if SEARCH in captured and DETAIL in captured: break
                page.wait_for_timeout(500)
            if SEARCH not in captured:
                report['errors'].append({'stage':'initial_search','type':'RequestNotCaptured','wait_seconds':60})
                raise RuntimeError('search not captured')
            q,first=captured[SEARCH]
            report['search_parameters']={k:v for k,v in q.items() if k!='domain'}
            def get(path,params):
                r=page.request.get(BASE+path+'?'+urlencode(params,doseq=True),timeout=15000,max_redirects=0)
                if r.status!=200: raise RuntimeError('HTTP error')
                return unpack(r.json())
            offset=int(q.get('start',['0'])[0]); data=first
            for i in range(pages):
                if time.monotonic()>deadline: break
                rows=batch(data); count=data.get('count'); totals.append(count)
                new=set(rows)-set(found); found.update(rows)
                report['pages'].append({'start':offset,'returned':len(data['positions']),'valid_ids':len(rows),'new':len(new),'reported_count':count,'applied_filters':{k:v for k,v in (data.get('appliedFilters') or {}).items() if k in ('joinAs','includeRemote','includeRelocation')}})
                if not rows or not new or (isinstance(count,int) and len(found)>=count): break
                offset+=len(data['positions'])
                if i+1<pages:
                    time.sleep(.5); data=get(SEARCH,{**q,'start':[str(offset)]})
            if DETAIL not in captured and found:
                page.goto(BASE+'/careers?'+urlencode({'pid':next(iter(found))}),wait_until='domcontentloaded',timeout=30000)
                for _ in range(30):
                    if DETAIL in captured: break
                    page.wait_for_timeout(500)
            if DETAIL in captured:
                dq,_=captured[DETAIL]
                items=sorted(found.values(),key=lambda x: not any(t in x['name'].casefold() for t in ('thesis','abschlussarbeit','masterarbeit','masterand')))
                for item in items[:limit]:
                    if time.monotonic()>deadline: break
                    try:
                        record=cached(cache,item)
                        if record is None:
                            data=get(DETAIL,{**dq,'position_id':[str(item['id'])]})
                            record=detail_record(data,item)
                            if record['description_present']:
                                cache[str(item['id'])]={'time':time.time(),'item':item,'record':record}
                        else: report['cache_hits']+=1
                        job,reason=normalize(record)
                        sample={k:v for k,v in record.items() if k!='description'}
                        sample.update(eligible=job is not None,excluded_reason=reason)
                        if job:
                            jobs.append(job)
                            if not production:
                                from main import evaluate_opportunity
                                sample['matching_review']=evaluate_opportunity(job)
                        report['samples'].append(sample)
                    except Exception as e: error('detail:'+str(item['id']),e)
                    time.sleep(.4)
            else: report['errors'].append({'stage':'detail','type':'RequestNotCaptured'})
            browser.close()
    except Exception as e: error('diagnostic',e)
    report.update(unique_ids=len(found),candidates=list(found.values()),reported_counts=totals,count_matches_reported_total=bool(totals and all(isinstance(t,int) and t==len(found) for t in totals)),unprocessed=len(found)-len(report['samples']))
    report['filters_verified']=bool(report['pages'] and all(set(x['applied_filters'].get('joinAs',[]))=={'student/intern','trainee'} for x in report['pages']) and all(x.get('excluded_reason')!='country_unverified' for x in report['samples']) and report['samples'] and not report['unprocessed'])
    try: save_cache(cache)
    except OSError as e: error('cache',e)
    report['accepted']=len(jobs)
    if production:
        LOG.info('Infineon: %s eligible / %s discovered, %s cache hits, %s errors',len(jobs),len(found),report['cache_hits'],len(report['errors']))
        if report['errors'] or report['unprocessed'] or not report['count_matches_reported_total']: LOG.warning('Infineon partial or unverified retrieval')
        return jobs
    Path('infineon_diagnostic.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Unique IDs:',len(found),'Details:',len(report['samples']),'Errors:',report['errors'])
    print('Saved infineon_diagnostic.json')

def fetch_infineon():
    return diagnostic(production=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--diagnostic',action='store_true',required=True); parser.add_argument('--pages',type=int,choices=range(1,101),default=30); parser.add_argument('--limit',type=int,choices=range(1,301),default=300)
    args=parser.parse_args(); diagnostic(args.pages,args.limit)
