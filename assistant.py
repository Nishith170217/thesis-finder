"""One search cycle. Schedule externally; no credentials stored in code."""
import argparse
import logging
import os
import re
import sqlite3
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import requests
from main import fetch_jobs, fetch_stellenwerk_jobs, fetch_fraunhofer_jobs, evaluate_opportunity, analyse_relevance, export_results, get_opportunity_rank

LOG = logging.getLogger(__name__)
def canonical(url):
    p = urlsplit(url)
    q = [(k,v) for k,v in parse_qsl(p.query) if not k.lower().startswith('utm_') and k.lower() not in {'gclid','fbclid'}]
    return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/'),urlencode(sorted(q)),''))

def norm(s):
    return ' '.join(re.findall(r'\w+',str(s or '').casefold()))

def fingerprint(job):
    parts = [norm(job.get(k)) for k in ('company_name','title','location')]
    return '|'.join(parts) if all(parts) else canonical(job['url'])

def deduplicate(jobs):
    seen_urls=set(); seen_keys=set(); result=[]
    for job in sorted(jobs,key=lambda j: j.get('source')=='Arbeitnow'):
        if not job.get('url'): continue
        url=canonical(job['url']); key=fingerprint(job)
        if url in seen_urls or key in seen_keys: continue
        seen_urls.add(url); seen_keys.add(key); result.append(job)
    return result

def send(message):
    token=os.environ.get('TELEGRAM_BOT_TOKEN'); chat=os.environ.get('TELEGRAM_CHAT_ID')
    if not token or not chat: return False
    try:
        r=requests.post(f'https://api.telegram.org/bot{token}/sendMessage',json={'chat_id':chat,'text':message[:4000],'disable_web_page_preview':True},timeout=30)
        return r.ok and r.json().get('ok') is True
    except (requests.RequestException,ValueError):
        LOG.warning('Telegram delivery failed; will retry next run')
        return False

def run(notify=False):
    jobs=[]
    for name,fetch in [('Arbeitnow',fetch_jobs),('Stellenwerk',fetch_stellenwerk_jobs),('Fraunhofer',fetch_fraunhofer_jobs)]:
        try:
            batch=fetch()
            for j in batch: j['source']=name
            jobs.extend(batch); LOG.info('%s: %s listings',name,len(batch))
        except Exception as exc:
            LOG.error('%s failed: %s',name,type(exc).__name__)
    if not jobs: raise RuntimeError('No listings collected; previous report preserved')
    results=[]
    for job in deduplicate(jobs):
        evaluation=evaluate_opportunity(job)
        if evaluation['relevant']: results.append((job,evaluation))
    results.sort(key=lambda x:(get_opportunity_rank(x[1]['category']),-x[1]['score']))
    export_results(results)
    with sqlite3.connect('assistant_state.db') as db:
        db.execute('CREATE TABLE IF NOT EXISTS sightings (key TEXT PRIMARY KEY, url TEXT, source TEXT, title TEXT, score INTEGER, first_seen TEXT DEFAULT CURRENT_TIMESTAMP, last_seen TEXT DEFAULT CURRENT_TIMESTAMP, notified INTEGER DEFAULT 0)')
        for job,e in results:
            key=fingerprint(job); url=canonical(job['url'])
            prior=db.execute('SELECT key FROM sightings WHERE url=? OR key=?',(url,key)).fetchone()
            if prior: key=prior[0]
            db.execute('INSERT INTO sightings(key,url,source,title,score) VALUES(?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET url=excluded.url,source=excluded.source,title=excluded.title,score=excluded.score,last_seen=CURRENT_TIMESTAMP',(key,url,job['source'],job['title'],e['score']))
            a=analyse_relevance(job,e)
            notified=db.execute('SELECT notified FROM sightings WHERE key=?',(key,)).fetchone()[0]
            if notify and not notified and e['category']=="Relevant Master's Thesis" and a['application_priority']=='High':
                msg=f"Thesis match: {job['title']}\n{job.get('company_name','')} | {job.get('location','')}\nTopics: {', '.join(e['matching_interests'])}\n{a['language_note']}\nVerify start date, duration and compensation.\n{job['url']}"
                if send(msg): db.execute('UPDATE sightings SET notified=1 WHERE key=?',(key,)); db.commit()
    LOG.info('%s relevant unique listings',len(results))

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--notify',action='store_true'); args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s'); run(args.notify)
