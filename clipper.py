"""Local-first clip discovery, review, render and publishing handoff."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone, time, date
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
UTC = timezone.utc
SCHEMA = '''
CREATE TABLE IF NOT EXISTS clips (
 id TEXT PRIMARY KEY, streamer TEXT NOT NULL, category TEXT NOT NULL,
 title TEXT NOT NULL, source_url TEXT NOT NULL, created_at TEXT NOT NULL,
 duration REAL NOT NULL, views INTEGER NOT NULL, observed_at TEXT NOT NULL,
 velocity REAL, permission TEXT, source_file TEXT, source_sha TEXT UNIQUE,
 editorial TEXT, output_file TEXT, output_sha TEXT, reviewed_sha TEXT,
 synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS queue (
 clip_id TEXT PRIMARY KEY REFERENCES clips(id), slot TEXT UNIQUE NOT NULL,
 title TEXT NOT NULL, description TEXT NOT NULL, tiktok_text TEXT NOT NULL,
 output_sha TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'planned',
 post_id TEXT UNIQUE, youtube_status TEXT, tiktok_status TEXT,
 youtube_link TEXT, tiktok_link TEXT
);
'''

def now(): return datetime.now(UTC)
def stamp(dt): return dt.astimezone(UTC).isoformat(timespec='seconds')
def parse(s): return datetime.fromisoformat(s.replace('Z', '+00:00'))
def config(): return json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
def db_open(path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30); db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA journal_mode=WAL')
    db.executescript(SCHEMA); return db

def env_load():
    p = ROOT/'.env'
    if p.exists():
        for line in p.read_text(encoding='utf-8-sig').splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                k,v = line.split('=',1); os.environ.setdefault(k.strip(),v.strip().strip('"').strip("'"))

def request_json(url, headers=None, data=None):
    with urlopen(Request(url, headers=headers or {}, data=data), timeout=30) as r:
        return json.load(r)

class Twitch:
    def __init__(self):
        env_load(); self.client = os.environ.get('TWITCH_CLIENT_ID'); secret = os.environ.get('TWITCH_CLIENT_SECRET')
        if not self.client or not secret: raise ValueError('Set TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET in .env')
        payload = urlencode({'client_id':self.client,'client_secret':secret,'grant_type':'client_credentials'}).encode()
        self.token = request_json('https://id.twitch.tv/oauth2/token',data=payload)['access_token']
    def get(self, endpoint, **params):
        return request_json('https://api.twitch.tv/helix/'+endpoint+'?'+urlencode(params,doseq=True),
                            {'Client-Id':self.client,'Authorization':'Bearer '+self.token})
    def clips(self, cfg):
        logins = [s['login'] for s in cfg['streamers']]; categories = {s['login'].lower():s['category'] for s in cfg['streamers']}
        users = self.get('users',login=logins)['data']; found = {u['login'].lower() for u in users}
        for login in logins:
            if login.lower() not in found: print('Unresolved Twitch login:',login,file=sys.stderr)
        end = now(); start = end-timedelta(hours=cfg['lookback_hours'])
        for u in users:
            cursor = None
            for _ in range(cfg['max_pages_per_streamer']):
                args = {'broadcaster_id':u['id'],'started_at':stamp(start),'ended_at':stamp(end),'first':100}
                if cursor: args['after']=cursor
                result = self.get('clips',**args)
                for c in result['data']:
                    yield dict(id='twitch:'+c['id'], streamer=u['login'], category=categories[u['login'].lower()], title=c['title'], source_url=c['url'],created_at=c['created_at'], duration=c['duration'],views=c['view_count'])
                cursor = result.get('pagination',{}).get('cursor')
                if not cursor: break

def upsert(db, c, at=None):
    at = at or now(); c = dict(c); previous = db.execute('SELECT * FROM clips WHERE id=?',(c['id'],)).fetchone()
    velocity = None
    if previous:
        hours = (at-parse(previous['observed_at'])).total_seconds()/3600
        if hours < 1/60: return # Do not erase the prior velocity from rapid reruns.
        velocity = max(0,(c['views']-previous['views'])/hours)
    c.update(observed_at=stamp(at),velocity=velocity)
    db.execute('''INSERT INTO clips(id,streamer,category,title,source_url,created_at,duration,views,observed_at,velocity)
       VALUES(:id,:streamer,:category,:title,:source_url,:created_at,:duration,:views,:observed_at,:velocity)
       ON CONFLICT(id) DO UPDATE SET views=excluded.views, observed_at=excluded.observed_at,velocity=excluded.velocity''',c)

def score(c, at=None):
    age=max(0,((at or now())-parse(c['created_at'])).total_seconds()/3600)
    velocity=c['velocity'] if c['velocity'] is not None else c['views']/max(1,age)
    return round(4*math.log1p(max(0,velocity))+1.2*math.log1p(c['views'])+10*math.exp(-age/24)+(3 if 20<=c['duration']<=90 else 0),2)

def ranked(db, ready=False):
    sql='SELECT c.* FROM clips c LEFT JOIN queue q ON q.clip_id=c.id WHERE q.clip_id IS NULL'
    if ready: sql+=' AND c.reviewed_sha IS NOT NULL AND c.synthetic=0'
    return sorted(db.execute(sql),key=lambda c:(score(c),c['id']),reverse=True)

def get_clip(db, cid):
    c=db.execute('SELECT * FROM clips WHERE id=?',(cid,)).fetchone()
    if c is None: raise ValueError('Unknown clip ID: '+cid)
    return c

def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def ensure_unqueued(db,cid):
    if db.execute('SELECT 1 FROM queue WHERE clip_id=?',(cid,)).fetchone(): raise ValueError('Clip is already queued; do not change the approved asset.')

def import_media(db,cid,media,permission,editorial,work):
    c=get_clip(db,cid); ensure_unqueued(db,cid)
    if not permission.strip() or not editorial.strip(): raise ValueError('Document reuse authorization and original editorial context.')
    p=Path(media).resolve(strict=True); sha=digest(p)
    other=db.execute('SELECT id FROM clips WHERE source_sha=? AND id!=?',(sha,cid)).fetchone()
    if other: raise ValueError('Exact duplicate of '+other['id'])
    work=Path(work)/'sources'; work.mkdir(parents=True,exist_ok=True); dest=work/(sha+p.suffix.lower())
    if not dest.exists(): shutil.copy2(p,dest)
    if digest(dest)!=sha: raise ValueError('Source copy checksum mismatch')
    db.execute('UPDATE clips SET permission=?, editorial=?, source_file=?, source_sha=?,output_file=NULL,output_sha=NULL,reviewed_sha=NULL WHERE id=?',
               (permission,editorial,str(dest.resolve()),sha,cid))

def ffprobe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],text=True))

def srt_time(seconds):
    ms=max(0,round(seconds*1000)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def transcribe(path, srt, device='cpu', model='small'):
    from faster_whisper import WhisperModel
    m=WhisperModel(model,device=device,compute_type='float16' if device=='cuda' else 'int8')
    segs,_=m.transcribe(str(path),vad_filter=True,word_timestamps=True)
    blocks=[]
    for s in segs:
        words=s.words or []
        for i in range(0,len(words),6):
            chunk=words[i:i+6]; text=''.join(w.word for w in chunk).strip()
            if text: blocks.append(f'{len(blocks)+1}\n{srt_time(chunk[0].start)} --> {srt_time(chunk[-1].end)}\n{text}\n')
    srt.write_text('\n'.join(blocks),encoding='utf-8')

def overlay_font():
    """Select a real font file instead of relying on FFmpeg's font discovery."""
    override = os.environ.get('SUPREMECLIPPERS_FONT')
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise ValueError('SUPREMECLIPPERS_FONT must point to an existing font file.')
        return path
    windows_fonts = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'
    candidates = [windows_fonts / 'arial.ttf', windows_fonts / 'segoeui.ttf',
                  Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                  Path('/usr/share/fonts/truetype/croscore/Arimo-Regular.ttf'),
                  Path('/System/Library/Fonts/Supplemental/Arial.ttf')]
    for path in candidates:
        if path.is_file():
            return path
    raise ValueError('No overlay font found. Set SUPREMECLIPPERS_FONT to a local TTF file.')

def render(db,cid,work,captions=None,whisper=False,device='cpu',intro=None):
    c=get_clip(db,cid); ensure_unqueued(db,cid)
    if not c['source_file'] or not c['permission'] or not c['editorial']: raise ValueError('Import rights-cleared media first.')
    src=Path(c['source_file']); work=Path(work).resolve(); work.mkdir(parents=True,exist_ok=True)
    if digest(src)!=c['source_sha']: raise ValueError('Source changed after import.')
    meta=ffprobe(src); length=float(meta['format']['duration'])
    if not 5<=length<=180: raise ValueError('Supply a pre-trimmed clip between 5 and 180 seconds.')
    if not any(s['codec_type']=='video' for s in meta['streams']): raise ValueError('No video stream.')
    key=hashlib.sha256(cid.encode()).hexdigest()[:16]; dest=work/(key+'.mp4')
    # Fit instead of blindly cropping facecam/gameplay; blurred duplicate fills the frame.
    with tempfile.TemporaryDirectory(dir=work) as temp:
        tmp=Path(temp); filters='[0:v]split=2[bg][fg];[bg]scale=540:960:force_original_aspect_ratio=increase,crop=540:960,boxblur=20:2,scale=1080:1920[b];[fg]scale=1080:1920:force_original_aspect_ratio=decrease[f];[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30'
        if captions: shutil.copy2(Path(captions).resolve(strict=True),tmp/'captions.srt')
        elif whisper: transcribe(src,tmp/'captions.srt',device=device)
        if (tmp/'captions.srt').exists() and (tmp/'captions.srt').stat().st_size:
            filters+=",subtitles=captions.srt:force_style='FontName=Arial,FontSize=19,Bold=1,Outline=2,Alignment=2,MarginV=55'"
        # Brand and optional user-written editorial context; reviewed visually before queueing.
        # Relative font filename avoids Windows drive-letter and filter escaping issues.
        shutil.copyfile(overlay_font(), tmp/'overlay.ttf')
        (tmp/'brand.txt').write_text('SUPREMECLIPPERS',encoding='utf-8')
        filters+=",drawtext=fontfile=overlay.ttf:textfile=brand.txt:expansion=none:fontcolor=white:fontsize=35:box=1:boxcolor=black@0.65:boxborderw=10:x=(w-tw)/2:y=70"
        if intro:
            (tmp/'intro.txt').write_text(intro,encoding='utf-8'); filters+=",drawtext=fontfile=overlay.ttf:textfile=intro.txt:expansion=none:fontcolor=white:fontsize=43:box=1:boxcolor=black@0.75:boxborderw=12:x=(w-tw)/2:y=165:enable='lt(t,4)'"
        filters+='[out]'
        args=['ffmpeg','-hide_banner','-loglevel','error','-y','-filter_complex_threads','1','-i',str(src),'-filter_complex',filters,'-map','[out]','-map','0:a:0?','-c:v','libx264','-threads','4','-preset','veryfast','-crf','21','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-movflags','+faststart',str(tmp/'render.mp4')]
        subprocess.run(args,cwd=tmp,check=True); os.replace(tmp/'render.mp4',dest)
    db.execute('UPDATE clips SET output_file=?,output_sha=?,reviewed_sha=NULL WHERE id=?',(str(dest),digest(dest),cid)); return dest

def approve(db,cid):
    c=get_clip(db,cid); ensure_unqueued(db,cid)
    if not c['output_file'] or not c['permission'] or not c['editorial']: raise ValueError('Nothing eligible to review.')
    if digest(c['output_file'])!=c['output_sha']: raise ValueError('Rendered file changed; rerender.')
    db.execute('UPDATE clips SET reviewed_sha=output_sha WHERE id=?',(cid,))

def choose(pool, limit):
    # Target 3 IRL/2 gaming, at most 2 from any one streamer; fill spare slots if available.
    selected=[]; counts={}; categories={'irl':0,'gaming':0}; targets={'irl':3,'gaming':2}
    for enforce in (True,False):
        for c in pool:
            if len(selected)>=limit: return selected
            if c['id'] in {x['id'] for x in selected} or counts.get(c['streamer'],0)>=2: continue
            if enforce and categories.get(c['category'],0)>=targets.get(c['category'],0): continue
            selected.append(c); counts[c['streamer']]=counts.get(c['streamer'],0)+1; categories[c['category']]=categories.get(c['category'],0)+1
    return selected

def plan(db,cfg,day,at=None):
    tz=ZoneInfo(cfg['timezone']); at=at or now(); slots=[]
    for t in cfg['slots']:
        slot=datetime.combine(day,time.fromisoformat(t),tzinfo=tz)
        if slot<=at: continue
        s=stamp(slot)
        if not db.execute('SELECT 1 FROM queue WHERE slot=?',(s,)).fetchone(): slots.append(s)
    pool=[]
    for c in ranked(db,ready=True):
        if c['permission'] and c['editorial'] and c['reviewed_sha']==c['output_sha'] and Path(c['output_file']).is_file() and digest(c['output_file'])==c['output_sha']: pool.append(c)
    selected=choose(pool,len(slots))
    for c,s in zip(selected,slots):
        title=re.sub(r'[<>\r\n]',' ',c['title']).strip()[:85] or c['streamer']+' stream moment'
        title=(title+' #Shorts')[:100]
        description=f"{c['editorial']}\n\nSource: {c['streamer']} — {c['source_url']}\n#streamer #shorts #supremeclippers"
        tt=f"{c['editorial']}\nSource: {c['streamer']} — {c['source_url']}\n#streamer #supremeclippers"
        db.execute('INSERT INTO queue(clip_id,slot,title,description,tiktok_text,output_sha) VALUES(?,?,?,?,?,?)',(c['id'],s,title,description,tt,c['output_sha']))
    return len(selected)

def export(db,cfg,dest,day):
    dest=Path(dest).resolve(); dest.mkdir(parents=True,exist_ok=True); tz=ZoneInfo(cfg['timezone']); entries=[]
    for c in db.execute('SELECT q.*,c.output_file,c.source_url,c.streamer,c.category,c.permission,c.synthetic FROM queue q JOIN clips c ON c.id=q.clip_id ORDER BY slot'):
        local=parse(c['slot']).astimezone(tz)
        if local.date()!=day or c['state']!='planned' or c['synthetic']: continue
        if local<=now(): continue
        if digest(c['output_file'])!=c['output_sha']: raise ValueError('Queued media checksum changed.')
        media=dest/(hashlib.sha256(c['clip_id'].encode()).hexdigest()[:16]+'.mp4'); shutil.copy2(c['output_file'],media)
        entries.append({'clip_id':c['clip_id'],'media':media.name,'sha256':c['output_sha'],'source':c['source_url'],'streamer':c['streamer'],'rights_reviewed_locally':True,'publish_at':local.isoformat(),'youtube':{'account':cfg['accounts']['youtube'],'title':c['title'],'description':c['description'],'privacy':None},'tiktok':{'account':cfg['accounts']['tiktok_display_name'],'text':c['tiktok_text'],'privacy':None,'allow_comments':None,'music_usage_confirmed':None}})
    manifest={'version':1,'status':'LOCAL_PLAN_NOT_SCHEDULED','timezone':cfg['timezone'],'entries':entries,'instructions':'Import each video once into vidIQ, create one cross-platform draft, confirm platform settings and exact times, obtain approval before scheduling. Do not submit synthetic demo assets.'}
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8'); return len(entries)

def record(db,cid,post_id,youtube,tiktok,ylink=None,tlink=None):
    if not db.execute('SELECT 1 FROM queue WHERE clip_id=?',(cid,)).fetchone(): raise ValueError('No queue entry.')
    current=db.execute('SELECT * FROM queue WHERE clip_id=?',(cid,)).fetchone()
    if current['post_id'] and current['post_id']!=post_id: raise ValueError('Keep the same vidIQ post ID to prevent duplicate posts.')
    for previous, next_status in [(current['youtube_status'],youtube),(current['tiktok_status'],tiktok)]:
        if previous=='completed' and next_status!='completed': raise ValueError('Do not overwrite a successful delivery.')
    db.execute('UPDATE queue SET post_id=?,youtube_status=?,tiktok_status=?,youtube_link=COALESCE(?,youtube_link),tiktok_link=COALESCE(?,tiktok_link),state=? WHERE clip_id=?',(post_id,youtube,tiktok,ylink,tlink,'recorded',cid))

def demo(db,work):
    cid='demo:synthetic'; upsert(db,dict(id=cid,streamer='synthetic',category='gaming',title='Synthetic test only',source_url='local:synthetic',created_at=stamp(now()),duration=6,views=0)); db.execute('UPDATE clips SET synthetic=1 WHERE id=?',(cid,))
    work=Path(work); work.mkdir(parents=True,exist_ok=True); src=work/'synthetic.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i','testsrc2=size=640x360:rate=30','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','6','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
    import_media(db,cid,src,'Generated synthetic test pattern','Test fixture only; not for publication',work)
    return render(db,cid,work/'rendered',intro='LOCAL TEST ONLY')

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--db',type=Path,default=ROOT/'data/clips.db'); p.add_argument('--work',type=Path,default=ROOT/'data'); sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('discover'); a=sub.add_parser('rank'); a.add_argument('--limit',type=int,default=30)
    a=sub.add_parser('add'); a.add_argument('id'); a.add_argument('--streamer',required=True); a.add_argument('--category',choices=['irl','gaming'],required=True); a.add_argument('--title',required=True); a.add_argument('--url',required=True); a.add_argument('--duration',type=float,required=True); a.add_argument('--views',type=int,default=0); a.add_argument('--created-at')
    a=sub.add_parser('import'); a.add_argument('id'); a.add_argument('file'); a.add_argument('--permission',required=True); a.add_argument('--editorial',required=True)
    a=sub.add_parser('render'); a.add_argument('id'); a.add_argument('--captions'); a.add_argument('--whisper',action='store_true'); a.add_argument('--device',choices=['cpu','cuda'],default='cpu'); a.add_argument('--intro')
    a=sub.add_parser('render-pending'); a.add_argument('--limit',type=int,default=5); a.add_argument('--whisper',action='store_true'); a.add_argument('--device',choices=['cpu','cuda'],default='cpu')
    a=sub.add_parser('approve'); a.add_argument('id'); a.add_argument('--reviewed',action='store_true',required=True)
    for cmd in ('plan','export'):
        a=sub.add_parser(cmd); a.add_argument('--date',type=date.fromisoformat,required=True)
        if cmd=='export': a.add_argument('--out',type=Path,default=ROOT/'export')
    sub.add_parser('queue'); sub.add_parser('demo')
    a=sub.add_parser('record'); a.add_argument('id'); a.add_argument('--post-id',required=True); statuses=['draft','scheduled','submitted','inProgress','completed','failed','cancelled','reconciliationRequired','refused']; a.add_argument('--youtube',choices=statuses,required=True); a.add_argument('--tiktok',choices=statuses,required=True); a.add_argument('--youtube-link'); a.add_argument('--tiktok-link')
    a=p.parse_args(); cfg=config(); db=db_open(a.db)
    try:
        with db:
            if a.cmd=='discover':
                n=0
                for c in Twitch().clips(cfg): upsert(db,c); n+=1
                print(f'Observed {n} Twitch clips (metadata only).')
            elif a.cmd=='rank':
                for c in ranked(db)[:a.limit]: print(f"{score(c):6.2f} {c['category']:7} {c['streamer']:14} {c['views']:8} views {c['id']} | {c['title']} | {c['source_url']}")
            elif a.cmd=='add':
                if a.views<0 or a.duration<=0: raise ValueError('Invalid duration/views.')
                created=stamp(parse(a.created_at)) if a.created_at else stamp(now()); upsert(db,dict(id=a.id,streamer=a.streamer,category=a.category,title=a.title,source_url=a.url,created_at=created,duration=a.duration,views=a.views)); print('Candidate saved.')
            elif a.cmd=='import': import_media(db,a.id,a.file,a.permission,a.editorial,a.work); print('Rights and media recorded.')
            elif a.cmd=='render': print(render(db,a.id,a.work/'rendered',a.captions,a.whisper,a.device,a.intro))
            elif a.cmd=='render-pending':
                pending=[c for c in ranked(db) if c['source_file'] and c['permission'] and c['editorial'] and not c['output_file'] and not c['synthetic']][:a.limit]
                for c in pending: print(render(db,c['id'],a.work/'rendered',whisper=a.whisper,device=a.device))
                print(f'Rendered {len(pending)} clips; review each before approval.')
            elif a.cmd=='approve': approve(db,a.id); print('Local asset approved for planning only.')
            elif a.cmd=='plan': print(f'Planned {plan(db,cfg,a.date)} clips; nothing uploaded.')
            elif a.cmd=='export': print(f'Exported {export(db,cfg,a.out,a.date)} clips; nothing scheduled.')
            elif a.cmd=='queue':
                for row in db.execute('SELECT * FROM queue ORDER BY slot'): print(json.dumps(dict(row),ensure_ascii=False))
            elif a.cmd=='record': record(db,a.id,a.post_id,a.youtube,a.tiktok,a.youtube_link,a.tiktok_link); print('External status recorded; not independently verified.')
            elif a.cmd=='demo': print('Synthetic preview (never publish):',demo(db,a.work))
    finally: db.close()

if __name__=='__main__':
    try: main()
    except (ValueError,OSError,sqlite3.Error,subprocess.CalledProcessError,ImportError) as e:
        print('ERROR:',e,file=sys.stderr); sys.exit(1)
