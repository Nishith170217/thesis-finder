"""FAPS V11.2: bounded public listing discovery and conservative normalization."""
import argparse
import json
import re
import time
import logging
from datetime import date
from urllib.parse import urljoin, urlsplit
from bs4 import BeautifulSoup

URL = 'https://www.faps.tf.fau.de/category/studentische-arbeiten/'
HOST = urlsplit(URL).hostname
POST = re.compile(r'^/\d{4}/\d{2}/\d{2}/[^/]+/?$')
RANGE = re.compile(r'(\d+)\s+bis\s+(\d+)\s+von\s+(\d+)', re.I)


def links(html):
    soup = BeautifulSoup(html, 'html.parser')
    result = {}
    for a in soup.select('a[href]'):
        u = urlsplit(urljoin(URL, a['href']))
        if u.scheme != 'https' or u.netloc != HOST or not POST.fullmatch(u.path):
            continue
        key = 'https://' + HOST + u.path.rstrip('/') + '/'
        heading = a.select_one('h2,h3,h4')
        title = (heading or a).get_text(' ', strip=True)
        if key not in result or heading:
            result[key] = {'url': key, 'title_hint': title[:300]}
    return result


def degree(title, body):
    def labels(text):
        return set(re.findall(r'(?<![\w])(?:MA|BA|PA)(?![\w])', text))
    types = labels(title)
    for pattern, label in [(r'masterarbeit|master.s? thesis|master thesis','MA'),(r'bachelorarbeit|bachelor.s? thesis|bachelor thesis','BA'),(r'projektarbeit|project work','PA')]:
        if re.search(pattern,title,re.I): types.add(label)
    if not types:
        for line in body.splitlines():
            if re.search(r'^(?:art der arbeit|arbeitstyp|thesis type|abschlussarbeit|masterarbeit|bachelorarbeit|projektarbeit)\b',line,re.I):
                types |= labels(line)
                for word,label in [('masterarbeit','MA'),('bachelorarbeit','BA'),('projektarbeit','PA'),('master thesis','MA')]:
                    if word in line.lower(): types.add(label)
    return sorted(types)


def parse_detail(html, item):
    soup = BeautifulSoup(html,'html.parser')
    root = soup.select_one('main article, article.post, main, article, [role=main]')
    if not root: raise ValueError('missing article')
    heading = root.select_one('h1') or soup.select_one('h1')
    title = heading.get_text(' ',strip=True) if heading else ''
    norm = lambda s: ' '.join(s.split()).casefold()
    if not title or norm(title) != norm(item['title_hint']): raise ValueError('title mismatch')
    content = root.select_one('.entry-content, .post-content, .article-content') or root
    for el in content.select('script,style,nav,footer,aside,form,header,.post-meta,.related-posts'):
        el.decompose()
    body = content.get_text('\n',strip=True)
    if len(body)<150: raise ValueError('short article')
    types = degree(title,body)
    closed = bool(re.search(r'(?im)^(?:diese arbeit ist bereits vergeben|nicht mehr verfügbar|this thesis is no longer available|ausschreibung geschlossen|bereits vergeben)[.! ]*$',body))
    admin = bool(re.search(r'^(regelung für externe studentische arbeiten|projektwoche)\b',title,re.I))
    published = date.fromisoformat(urlsplit(item['url']).path[1:11].replace('/','-'))
    external = bool(re.search(r'\bextern\b',title,re.I))
    starts = [line[:250] for line in body.splitlines() if re.search(r'^(beginn|start(?:datum| date)?|bearbeitungsbeginn|verfügbar ab)\b',line,re.I)]
    return dict(url=item['url'],title=title,description_length=len(body),degree_types=types,classification='administrative' if admin else 'master_eligible' if 'MA' in types else 'non_master' if types else 'unknown',availability='closed' if closed else 'unknown',published_date=published.isoformat(),age_days=(date.today()-published).days,external=external,start_evidence=starts,matching_review=None), body


def normalize(record, body):
    if record['classification'] != 'master_eligible':
        return None, record['classification']
    if record['availability'] == 'closed' or re.search(r'(?im)^(?:diese (?:abschluss)?arbeit (?:ist|wurde) (?:bereits )?vergeben|stelle besetzt|thesis filled)\b', body):
        return None, 'closed'
    # Only use explicit work-location evidence; institute affiliation is not a work address.
    loc = re.search(r'(?im)(?:^|[·|])\s*(?:Ort|Arbeitsort|Standort|Location)\s*:\s*([^\n·|]+)', body)
    evidence = loc.group(1).strip() if loc else ''
    cities = ('Erlangen', 'Nürnberg', 'Hallstadt', 'Bamberg', 'Fürth', 'Herzogenaurach', 'Forchheim', 'Munich', 'München', 'Regensburg', 'Stuttgart', 'Berlin', 'Frankfurt am Main')
    city = next((c for c in cities if re.search(r'\b'+c+r'\b', evidence, re.I)), None)
    if evidence and not city:
        return None, 'location_review'
    if record['external'] and not city:
        return None, 'external_location_review'
    location = city + ', Germany' if city else 'Germany'
    title = record['title']
    if not re.search(r'masterarbeit|master.s? thesis|master thesis',title,re.I): title += ' (Masterarbeit)'
    desc = body + '\nAvailability not verified; confirm with supervisor.'
    if not city: desc += '\nExact work location not verified.'
    return dict(title=title, description=desc, location=location, company_name='FAU FAPS', url=record['url'], tags=[], remote=False, created_at=record.get('published_date'), source='FAPS'), 'accepted_availability_unknown'


def fetch_faps():
    jobs = []
    report = diagnostic(jobs=jobs)
    logging.getLogger(__name__).info('FAPS: %s accepted, %s discovered, %s unprocessed, %s errors; availability unverified', len(jobs), report['unique_ids'], report['unprocessed'], len(report['errors']))
    return jobs


def diagnostic(max_pages=30, limit=300, jobs=None, headless=True):
    report = dict(version='11.4', samples=[], pages=[], candidates=[], errors=[], capture_events=[], coverage_verified=False, stop_reason='page_limit')
    found = {}
    deadline = time.monotonic() + 600
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless)
            page = browser.new_page()
            def capture(response):
                u = urlsplit(response.url)
                if u.hostname == HOST and response.request.resource_type in ('xhr','fetch') and len(report['capture_events']) < 100:
                    report['capture_events'].append(dict(path=u.path, method=response.request.method, status=response.status, query_keys=sorted(set(k.split('=')[0] for k in u.query.split('&') if k))))
            page.on('response', capture)
            for i in range(max_pages):
                if time.monotonic() >= deadline: break
                target = URL if i == 0 else URL + f'page/{i+1}/'
                response = page.goto(target, wait_until='domcontentloaded', timeout=30000)
                if not response or response.status != 200 or urlsplit(page.url).hostname != HOST:
                    report['stop_reason'] = 'navigation_failed'
                    break
                try:
                    page.wait_for_function("document.body && /\\d+\\s+bis\\s+\\d+\\s+von\\s+\\d+/.test(document.body.innerText)", timeout=12000)
                except Exception:
                    pass
                page.wait_for_timeout(1000)
                html = page.content()
                rows = links(html)
                match = RANGE.search(page.locator('body').inner_text(timeout=5000))
                bounds = list(map(int, match.groups())) if match else None
                new = len(rows.keys() - found.keys())
                found.update(rows)
                soup = BeautifulSoup(html, 'html.parser')
                controls = []
                for el in soup.select('a,button,input,[role=button]'):
                    label = ' '.join(filter(None, [el.get_text(' ', strip=True), el.get('aria-label'), el.get('title'), el.get('value')]))
                    if re.search(r'weiter|nächste|next|mehr laden|load more|pagination|seite', label, re.I) or el.get('rel') == ['next']:
                        controls.append(dict(tag=el.name, label=label[:120], classes=el.get('class', [])))
                report['pages'].append(dict(page=i+1, returned=len(rows), new=new, visible_range=bounds, pagination_controls=controls[:30]))
                if not rows or not new:
                    report['stop_reason'] = 'empty_or_repeated_page'
                    break
                if bounds and bounds[1] >= bounds[2]:
                    report['stop_reason'] = 'reported_end'
                    break
                page.wait_for_timeout(700)
            for item in list(found.values())[:limit]:
                if time.monotonic() >= deadline: break
                try:
                    response = page.goto(item['url'],wait_until='domcontentloaded',timeout=30000)
                    if not response or response.status != 200 or urlsplit(page.url).hostname != HOST or urlsplit(page.url).path.rstrip('/') != urlsplit(item['url']).path.rstrip('/'):
                        raise ValueError('navigation failed')
                    page.wait_for_timeout(800)
                    record, body = parse_detail(page.content(),item)
                    job, reason = normalize(record, body)
                    record['production_status'] = reason
                    if job:
                        if jobs is not None: jobs.append(job)
                        try:
                            from main import evaluate_opportunity
                            record['matching_review'] = evaluate_opportunity(job)
                        except Exception as exc:
                            record['matching_error'] = type(exc).__name__
                    report['samples'].append(record)
                except Exception as exc:
                    report['errors'].append(dict(stage='detail',url=item['url'],type=type(exc).__name__,reason=str(exc) if isinstance(exc,ValueError) else None))
                page.wait_for_timeout(700)
            browser.close()
    except Exception as exc:
        report['errors'].append(dict(stage='discovery', type=type(exc).__name__))
        report['stop_reason'] = 'exception'
    report['candidates'] = list(found.values())
    report['unique_ids'] = len(found)
    totals = [x['visible_range'][2] for x in report['pages'] if x['visible_range']]
    report['reported_counts'] = totals
    report['count_matches_reported_total'] = bool(totals and all(t == len(found) for t in totals))
    report['unprocessed'] = len(found)-len(report['samples'])
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--diagnostic', action='store_true', required=True)
    parser.add_argument('--pages', type=int, default=30, choices=range(1,101), metavar='1-100')
    parser.add_argument("--limit",type=int,default=300,choices=range(1,301),metavar="1-300")
    args = parser.parse_args()
    report = diagnostic(args.pages,args.limit)
    with open('faps_diagnostic.json', 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print('Unique IDs:', report['unique_ids'], 'Pages:', len(report['pages']), 'Errors:', report['errors'], 'Stop:', report['stop_reason'])
