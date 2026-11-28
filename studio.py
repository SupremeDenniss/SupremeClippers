"""Single-user local review studio. No OAuth secrets or publishing endpoints exposed."""
import argparse, html, secrets, os, tempfile, shutil, webbrowser
from datetime import date, timedelta
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit, urlencode
from urllib.request import urlopen
from urllib.error import HTTPError
import clipper as c

WORK=c.ROOT/'data'; DB=WORK/'clips.db'; TOKEN=secrets.token_urlsafe(32)

def acquire(db,cid,permission,editorial,work=WORK):
    """Official broadcaster/editor-only Twitch download; fail closed on denied access."""
    clip=c.get_clip(db,cid); c.ensure_unqueued(db,cid)
    if not cid.startswith('twitch:') or not permission.strip() or not editorial.strip():
        raise ValueError('Twitch clip ID, rights evidence and editorial context required.')
    c.env_load(); client=os.environ.get('TWITCH_CLIENT_ID'); token=os.environ.get('TWITCH_EDITOR_TOKEN'); editor=os.environ.get('TWITCH_EDITOR_ID')
    if not all((client,token,editor)): raise ValueError('No authorized editor token/ID configured. Obtain the file from the rights holder and use local import.')
    headers={'Client-Id':client,'Authorization':'Bearer '+token}
    base='https://api.twitch.tv/helix/'
    try:
        rows=c.request_json(base+'clips?'+urlencode({'id':cid[7:]}),headers)['data']
        if not rows: raise ValueError('Clip not found.')
        rows=c.request_json(base+'clips/downloads?'+urlencode({'editor_id':editor,'broadcaster_id':rows[0]['broadcaster_id'],'clip_id':cid[7:]}),headers)['data']
        url=next((r.get('landscape_download_url') or r.get('portrait_download_url') for r in rows if r['clip_id']==cid[7:]),None)
        if not url or urlsplit(url).scheme!='https': raise ValueError('No authorized download available.')
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'clip.mp4'
            with urlopen(url,timeout=60) as r,p.open('wb') as out:
                total=0
                while chunk:=r.read(1024*1024):
                    total+=len(chunk)
                    if total>500*1024*1024: raise ValueError('Download exceeds 500 MB.')
                    out.write(chunk)
            c.import_media(db,cid,p,permission,editorial,work)
    except HTTPError as e: raise ValueError(f'Twitch download rejected (HTTP {e.code}); check editor authorization or import a supplied file.') from None

def e(x): return html.escape(str(x if x is not None else ''),quote=True)
def form(action,body='',cid=''):
    return f'<form method="post" action="/"><input type="hidden" name="csrf" value="{TOKEN}"><input type="hidden" name="action" value="{e(action)}"><input type="hidden" name="id" value="{e(cid)}">{body}</form>'
def button(label): return '<button>'+e(label)+'</button>'
def input_(name,placeholder='',type_='text',value=''): return f'<input name="{e(name)}" type="{e(type_)}" placeholder="{e(placeholder)}" value="{e(value)}">'
def safe_source(url): return url if urlsplit(url).scheme in ('https','http') else '#'
CSS='''body{background:#121215;color:#eee;font:15px system-ui;margin:0 auto;padding:24px;max-width:1200px}h1{font-size:25px;letter-spacing:2px}h2{font-size:19px}a{color:#fca5a5}button{background:#b91c1c;color:white;border:0;padding:9px 14px;cursor:pointer}input,textarea,select{background:#222228;color:#eee;border:1px solid #555;padding:8px;margin:4px;max-width:95%}textarea{width:95%}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px;border-bottom:1px solid #333}section{border:1px solid #38383d;padding:16px;margin:16px 0}form{margin:8px 0}small{color:#aaa}.note{background:#292024;padding:10px}video{max-height:460px;max-width:100%}nav{display:flex;gap:10px;flex-wrap:wrap}'''

def page(db,cfg,cid='',msg=''):
    today=c.now().astimezone(c.ZoneInfo(cfg['timezone'])).date(); tomorrow=today+timedelta(days=1)
    counts=db.execute('SELECT COUNT(*) n, SUM(source_file IS NOT NULL) imported, SUM(output_file IS NOT NULL) rendered, SUM(reviewed_sha IS NOT NULL) approved FROM clips WHERE synthetic=0').fetchone()
    out=[f'<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>SupremeClippers Studio</title><style>{CSS}</style><h1>SUPREMECLIPPERS / STUDIO</h1><small>Local-only • no automatic posting • five daily candidates</small>',f'<p>{counts["n"]} discovered | {counts["imported"] or 0} imported | {counts["rendered"] or 0} rendered | {counts["approved"] or 0} reviewed</p>']
    if msg: out.append('<p class="note">'+e(msg)+'</p>')
    out += ['<nav><a href="/">Home</a></nav>',form('discover',button('Refresh Twitch discovery')),form('batch', '<label><input type="checkbox" name="whisper"> Whisper captions (optional)</label><select name="device"><option>cpu</option><option>cuda</option></select>'+button('Render up to 5 imported clips'))]
    if cid:
        row=c.get_clip(db,cid)
        out.append(f'<section><h2>{e(row["title"])}</h2><p>{e(row["streamer"])} · {e(row["id"])} · {e(row["views"])} views</p><a target="_blank" rel="noopener noreferrer" href="{e(safe_source(row["source_url"]))}">Watch original</a>')
        if row['synthetic']: out.append('<p>Test footage: not publishable.</p>')
        else:
            fields='<label>Permission evidence (commercial reuse, music, platform rights)</label><textarea required name="permission">'+e(row['permission'])+'</textarea><label>Original editorial explanation / commentary (supply actual commentary in footage)</label><textarea required name="editorial">'+e(row['editorial'])+'</textarea>'
            out.append(form('import',fields+'<label>Authorized local video path</label>'+input_('path',r'C:\path\clip.mp4')+button('Import file'),cid))
            if cid.startswith('twitch:'): out.append(form('acquire',fields+button('Download via authorized Twitch editor API'),cid))
            if row['source_file']:
                out.append(form('render',input_('intro','Optional short editorial opening')+'<label><input type="checkbox" name="whisper"> Whisper captions</label><select name="device"><option>cpu</option><option>cuda</option></select>'+button('Render vertical video'),cid))
            if row['output_file']:
                out.append(f'<video controls preload="metadata" src="/video?{urlencode({"id":cid})}"></video>')
                out.append(form('approve','<label><input type="checkbox" name="reviewed" required> I watched this final file and verified rights, originality, captions, audio and suitability.</label>'+button('Approve local asset'),cid))
        out.append('</section>')
    out.append('<section><h2>Register other authorized footage</h2>'+form('add',input_('title','Clip title')+input_('streamer','Creator name')+input_('url','Original source URL')+input_('duration','Duration seconds',type_='number')+'<select name="category"><option>irl</option><option>gaming</option></select>'+button('Register candidate'))+'</section>')
    out.append('<section><h2>Production files</h2><table><tr><th>Clip</th><th>State</th></tr>')
    for row in db.execute('SELECT * FROM clips WHERE source_file IS NOT NULL AND synthetic=0 ORDER BY observed_at DESC LIMIT 100'):
        state='Approved' if row['reviewed_sha'] else ('Rendered' if row['output_file'] else 'Imported')
        out.append(f'<tr><td><a href="/?{urlencode({"id":row["id"]})}">{e(row["title"])}</a></td><td>{state}</td></tr>')
    out.append('</table></section>')
    out.append('<section><h2>Candidate shortlist</h2><table><tr><th>Score</th><th>Streamer / category</th><th>Views</th><th>Clip / review</th></tr>')
    for row in c.shortlist(db,20,max_age=cfg['lookback_hours']):
        out.append(f'<tr><td>{c.score(row)}</td><td>{e(row["streamer"])} / {e(row["category"])}</td><td>{row["views"]:,}</td><td><a href="/?{urlencode({"id":row["id"]})}">{e(row["title"])}</a></td></tr>')
    out.append('</table></section>')
    out.append('<section><h2>Publishing handoff</h2><p>One MP4 per clip, three destinations. Local plans are NOT scheduled posts.</p>'+form('plan',input_('day',type_='date',value=tomorrow.isoformat())+button('Plan & export approved clips'))+'<p>Exports: <code>export/YYYY-MM-DD/</code>. Send manifest and MP4s to ChatGPT for vidIQ draft review and scheduling.</p><table><tr><th>Time (Eastern)</th><th>Title</th><th>State</th><th>YT / TT / IG</th></tr>')
    for row in db.execute('SELECT * FROM queue ORDER BY slot DESC LIMIT 60'):
        out.append(f'<tr><td>{e(c.parse(row["slot"]).astimezone(c.ZoneInfo(cfg["timezone"])).strftime("%b %d %H:%M"))}</td><td>{e(row["title"])}</td><td>{e(row["state"])}</td><td>{e(row["youtube_status"] or "—")} / {e(row["tiktok_status"] or "—")} / {e(row["instagram_status"] or "—")}</td></tr>')
    out.append('</table></section></html>'); return ''.join(out)

def dispatch(db,cfg,f):
    action=f.get('action'); cid=f.get('id',''); whisper=f.get('whisper')=='on'; device=f.get('device','cpu')
    if device not in ('cpu','cuda'): raise ValueError('Invalid device.')
    if action=='discover':
        n=0
        for row in c.Twitch().clips(cfg): c.upsert(db,row); n+=1
        return f'Observed {n} Twitch clips.'
    if action=='add':
        title=f['title'].strip(); streamer=f['streamer'].strip(); url=f['url'].strip(); duration=float(f['duration']); category=f['category']
        if not title or not streamer or not 5<=duration<=180 or category not in ('irl','gaming') or urlsplit(url).scheme not in ('https','http'): raise ValueError('Provide title, creator, source URL, duration 5–180 seconds, and category.')
        cid='manual:'+secrets.token_hex(8); c.upsert(db,dict(id=cid,streamer=streamer,category=category,title=title,source_url=url,created_at=c.stamp(c.now()),duration=duration,views=0)); f['id']=cid; return 'Registered candidate. Import the authorized file next.'
    if action=='import': c.import_media(db,cid,f['path'].strip('"'),f['permission'],f['editorial'],WORK); return 'Imported rights-documented source.'
    if action=='acquire': acquire(db,cid,f['permission'],f['editorial']); return 'Authorized source downloaded.'
    if action=='render': return 'Rendered '+str(c.render(db,cid,WORK/'rendered',whisper=whisper,device=device,intro=f.get('intro') or None))
    if action=='batch':
        rows=[r for r in c.ranked(db) if r['source_file'] and r['permission'] and r['editorial'] and not r['output_file']][:5]
        for r in rows: c.render(db,r['id'],WORK/'rendered',whisper=whisper,device=device); db.commit()
        return f'Rendered {len(rows)} clips. Watch and approve each.'
    if action=='approve':
        if f.get('reviewed')!='on' or c.get_clip(db,cid)['synthetic']: raise ValueError('Explicit non-demo review required.')
        c.approve(db,cid); return 'Locally approved; not published.'
    if action=='plan':
        day=date.fromisoformat(f['day']); n=c.plan(db,cfg,day); m=c.export(db,cfg,c.ROOT/'export'/day.isoformat(),day); return f'Planned {n} new and exported {m} clips. Nothing uploaded.'
    raise ValueError('Unknown action.')

class Handler(BaseHTTPRequestHandler):
    def valid(self): return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def respond(self,body,status=200):
        self.send_response(status); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.end_headers(); self.wfile.write(body.encode())
    def do_GET(self):
        if not self.valid(): return self.respond('Invalid host',403)
        u=urlsplit(self.path); q=parse_qs(u.query); cid=q.get('id',[''])[0]
        db=c.db_open(DB)
        try:
            if u.path=='/video':
                row=c.get_clip(db,cid); path=Path(row['output_file'] or '').resolve(); base=(WORK/'rendered').resolve()
                if not path.is_file() or not path.is_relative_to(base): return self.respond('Not found',404)
                self.send_response(200); self.send_header('Content-Type','video/mp4'); self.send_header('Content-Length',str(path.stat().st_size)); self.send_header('Cache-Control','no-store'); self.end_headers()
                with path.open('rb') as f: shutil.copyfileobj(f,self.wfile)
            elif u.path=='/': self.respond(page(db,c.config(),cid,q.get('msg',[''])[0]))
            else: self.respond('Not found',404)
        except (ValueError,OSError) as ex: self.respond(e(ex),400)
        finally: db.close()
    def do_POST(self):
        if not self.valid(): return self.respond('Invalid host',403)
        try: size=int(self.headers.get('Content-Length','0'))
        except ValueError: return self.respond('Invalid request',400)
        if not 0<size<=65536: return self.respond('Invalid size',400)
        f={k:v[0] for k,v in parse_qs(self.rfile.read(size).decode('utf-8'),keep_blank_values=True).items()}
        if not secrets.compare_digest(f.get('csrf',''),TOKEN): return self.respond('Invalid token',403)
        db=c.db_open(DB)
        try:
            with db: msg=dispatch(db,c.config(),f)
        except Exception as ex: msg='ERROR: '+str(ex)
        finally: db.close()
        self.send_response(303); self.send_header('Location','/?'+urlencode({'id':f.get('id',''),'msg':msg[:800]})); self.end_headers()

def main():
    p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=8765); p.add_argument('--no-browser',action='store_true'); a=p.parse_args()
    server=HTTPServer(('127.0.0.1',a.port),Handler); url=f'http://127.0.0.1:{server.server_port}/'; print('SupremeClippers Studio:',url,flush=True)
    if not a.no_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
if __name__=='__main__': main()
