"""Private Telegram application tracker; only the configured chat is authorized."""
import os, time, logging, hashlib
import requests
STATUSES=('new','saved','applied','interview','rejected','offer','not_interested')
LABELS={'new':'New','saved':'Saved','applied':'Applied','interview':'Interview','rejected':'Rejected','offer':'Offer','not_interested':'Not interested'}
def ident(key): return hashlib.sha256(key.encode()).hexdigest()[:24]
def migrate(db):
    cols={r[1] for r in db.execute('PRAGMA table_info(sightings)')}
    for name in ('applied_at','status_changed_at'):
        if name not in cols: db.execute(f'ALTER TABLE sightings ADD COLUMN {name} TEXT')
    db.execute('CREATE TABLE IF NOT EXISTS tracker_meta (name TEXT PRIMARY KEY, value TEXT)')
    db.commit()
def set_status(db,key,status):
    if status not in STATUSES: raise ValueError('Invalid status')
    return db.execute('UPDATE sightings SET status=?,status_changed_at=CURRENT_TIMESTAMP,applied_at=CASE WHEN ?=\'applied\' THEN COALESCE(applied_at,CURRENT_TIMESTAMP) ELSE applied_at END WHERE key=?',(status,status,key)).rowcount

def buttons(key):
    return {'inline_keyboard':[[{'text':LABELS[s],'callback_data':f's:{ident(key)}:{s}'} for s in group] for group in [('saved','applied'),('interview','not_interested'),('rejected','offer'),('new',)]]}
def api(method,payload):
    try:
        r=requests.post('https://api.telegram.org/bot'+os.environ['TELEGRAM_BOT_TOKEN']+'/'+method,json=payload,timeout=35)
        d=r.json(); return d.get('result') if r.ok and d.get('ok') else None
    except (requests.RequestException,ValueError,KeyError): return None

def reply(text,markup=None):
    p={'chat_id':os.environ['TELEGRAM_CHAT_ID'],'text':text[:4000],'disable_web_page_preview':True}
    if markup: p['reply_markup']=markup
    return api('sendMessage',p) is not None

def handle(db,u,send=reply,call=api):
    chat=os.environ.get('TELEGRAM_CHAT_ID','')
    c=u.get('callback_query')
    if c:
        if str(c.get('message',{}).get('chat',{}).get('id'))!=chat or not chat: return
        parts=c.get('data','').split(':'); msg='Unknown opportunity or action'
        if len(parts)==3 and parts[0]=='s' and parts[2] in STATUSES:
            keys=[k for (k,) in db.execute('SELECT key FROM sightings') if ident(k)==parts[1]]
            if len(keys)==1:
                set_status(db,keys[0],parts[2]); db.commit(); msg='Marked: '+LABELS[parts[2]]
        call('answerCallbackQuery',{'callback_query_id':c['id'],'text':msg}); send(msg); return
    m=u.get('message',{})
    if not chat or str(m.get('chat',{}).get('id'))!=chat: return
    cmd=m.get('text','').split(' ')[0].split('@')[0]
    filters={'/new':'new','/saved':'saved','/applied':'applied','/pending':'applied','/interviews':'interview','/offers':'offer','/rejected':'rejected','/ignored':'not_interested'}
    if cmd=='/stats':
        send('Application tracker\n'+'\n'.join(f'{LABELS.get(s,s)}: {n}' for s,n in db.execute('SELECT status,COUNT(*) FROM sightings GROUP BY status'))); return
    if cmd in filters or cmd=='/all':
        sql='SELECT key,title,url,status,applied_at FROM sightings'; args=()
        if cmd in filters: sql+=' WHERE status=?'; args=(filters[cmd],)
        rows=db.execute(sql+' ORDER BY score DESC LIMIT 20',args).fetchall()
        send(f'{len(rows)} opportunities (up to 20 shown)')
        for k,t,url,s,date in rows: send(f'{t}\nStatus: {LABELS.get(s,s)}'+(f'\nApplied: {date}' if date else '')+f'\n{url}',buttons(k))
        return
    send('Commands: /new /saved /applied /pending /interviews /offers /rejected /ignored /all /stats /help\nUse the buttons to update application status.')
def poll(connect,stop):
    while not stop.is_set():
        try:
            with connect() as db:
                row=db.execute("SELECT value FROM tracker_meta WHERE name='offset'").fetchone()
            updates=api('getUpdates',{'offset':int(row[0]) if row else 0,'timeout':20,'allowed_updates':['message','callback_query']})
            if updates is None: stop.wait(5); continue
            for u in updates:
                if stop.is_set(): return
                with connect() as db:
                    handle(db,u); db.execute("INSERT OR REPLACE INTO tracker_meta VALUES('offset',?)",(str(u['update_id']+1),))
        except Exception:
            logging.warning('Tracker polling failed; retrying'); stop.wait(5)
