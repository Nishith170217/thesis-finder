"""Optional public SmartRecruiters postings API; no browser bypass."""
import logging
import json
from pathlib import Path
import os
import re
import time
import requests
from datetime import datetime
from bs4 import BeautifulSoup
def clean_html(text):
    return BeautifulSoup(text or '', 'html.parser').get_text(' ', strip=True)

def fetch_smartrecruiters(company):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', company):
        raise ValueError('Invalid company identifier')
    base=f'https://api.smartrecruiters.com/v1/companies/{company}/postings'
    log=logging.getLogger(__name__)
    cache_path=Path(f'.details_{company}.json')
    try: cache=json.loads(cache_path.read_text()) if cache_path.exists() else {}
    except (OSError,ValueError): cache={}
    if not isinstance(cache,dict): cache={}
    fresh={}
    jobs=[]; seen=set(); candidates=[]; deadline=time.monotonic()+180
    def get(s,url,**kwargs):
        remaining=deadline-time.monotonic()
        if remaining<=0: raise requests.Timeout('scan budget exhausted')
        r=s.get(url,timeout=(min(5,remaining),min(10,remaining)),**kwargs)
        r.raise_for_status(); return r.json()
    pattern=r'thesis|abschlussarbeit|masterarbeit|bachelorarbeit|werkstudent|working.student|internship|praktik|student assistant|hilfskraft|masterand|bachelorand'
    with requests.Session() as s:
        offset=0
        log.info('%s: starting German vacancy scan',company)
        while offset<3000:
            try:
                log.info('%s: requesting list offset %d',company,offset)
                data=get(s,base,params={'limit':100,'offset':offset,'country':'de'})
                items=data['content']
            except (requests.RequestException,ValueError,KeyError) as e:
                log.warning('%s: incomplete listing scan (%s)',company,type(e).__name__); break
            for item in items:
                loc=item.get('location') or {}; title=item.get('name',''); ident=item.get('id')
                if str(loc.get('country','')).lower() not in ('de','germany'): continue
                if not ident or ident in seen or not re.search(pattern,title,re.I): continue
                seen.add(ident); candidates.append(item)
            offset+=len(items)
            log.info('%s: %d listings examined, %d student candidates',company,offset,len(candidates))
            if not items or offset>=data.get('totalFound',offset): break
            time.sleep(.25)
        else: log.warning('%s: listing cap reached; coverage incomplete',company)
        candidates.sort(key=lambda i: not bool(re.search(r'thesis|abschlussarbeit|masterarbeit|masterand',i['name'],re.I)))
        failures=0
        for n,item in enumerate(candidates,1):
            if time.monotonic()>=deadline or failures>=3:
                log.warning('%s: stopping incomplete detail scan at %d/%d',company,n-1,len(candidates)); break
            ident=item['id']; loc=item['location']; title=item['name']
            log.info('%s: detail %d/%d: %s',company,n,len(candidates),title)
            try:
                cached=cache.get(ident,{})
                if cached.get('date')==item.get('releasedDate') and time.time()-cached.get('at',0)<86400:
                    d=cached['data']; fresh[ident]=cached
                else:
                    d=get(s,f'{base}/{ident}')
                    fresh[ident]={'date':item.get('releasedDate'),'at':time.time(),'data':d}
                sections=(d.get('jobAd') or {}).get('sections') or {}
                description=' '.join(clean_html(v.get('text','')) for v in sections.values() if isinstance(v,dict))
                url=d.get('postingUrl') or item.get('postingUrl') or d.get('applyUrl')
                if not url or not description: raise ValueError('missing URL or description')
                try: date=int(datetime.fromisoformat(item['releasedDate'].replace('Z','+00:00')).timestamp())
                except (KeyError,ValueError,TypeError): date=None
                jobs.append(dict(title=title,company_name=(item.get('company') or {}).get('name',company),location=', '.join(filter(None,[loc.get('city'),'Germany'])),description=description,url=url,created_at=date,tags=[],remote=loc.get('remote') is True,source=f'SmartRecruiters:{company}'))
                failures=0
            except (requests.RequestException,ValueError,KeyError) as e:
                failures+=1; log.warning('%s: detail skipped (%s)',company,type(e).__name__)
                if isinstance(e,requests.HTTPError) and e.response is not None and e.response.status_code==429: break
            time.sleep(.25)
    if fresh:
        try:
            tmp=cache_path.with_suffix('.tmp'); tmp.write_text(json.dumps({**{k:v for k,v in cache.items() if time.time()-v.get('at',0)<86400},**fresh})); tmp.replace(cache_path)
        except OSError: log.warning('Detail cache could not be saved')
    log.info('%s: retrieved %d/%d candidate details',company,len(jobs),len(candidates))
    return jobs

def configured_sources():
    return [(f'SmartRecruiters:{c}',lambda c=c:fetch_smartrecruiters(c)) for c in dict.fromkeys(os.getenv('SMARTRECRUITERS_COMPANIES','').split(',')) if c.strip()]
