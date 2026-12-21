"""LAN accounts and private version history. No login or recording leaves this machine."""
from collections import defaultdict
from contextlib import contextmanager
from hashlib import scrypt, sha256
import json
import re
import secrets
import sqlite3
from threading import Lock
from time import time
import unicodedata
from uuid import uuid4
from .reference_research import Profile

from fastapi import HTTPException

COOKIE='__Host-soul-session'
LIFE=30*86400


def _digest(value):
    return sha256(value.encode()).hexdigest()


def _password(password,salt):
    return scrypt(password.encode('utf8'),salt=salt,n=2**17,r=8,p=1,maxmem=192*1024**2,dklen=32)


def _sections(cues):
    parts={'verse':[],'chorus':[],'bridge':[]}
    for c in cues:
        if c['section'] in parts:
            parts[c['section']].append(c['text'])
    chorus=parts['chorus']
    if len(chorus)%2==0 and chorus[:len(chorus)//2]==chorus[len(chorus)//2:]:
        parts['chorus']=chorus[:len(chorus)//2]
    return '\n\n'.join('\n'.join(parts[k]) for k in parts if parts[k])


class Archive:
    def __init__(self,folder,finish):
        self.path=folder/'archive.sqlite3'
        self.finish=finish
        self.lock=Lock()
        self.failures=defaultdict(list)
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,login TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,salt BLOB NOT NULL,password BLOB NOT NULL,owner INTEGER UNIQUE);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER NOT NULL,expires INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS editions(uid INTEGER NOT NULL,project TEXT NOT NULL,generation TEXT NOT NULL,
                song TEXT NOT NULL,side TEXT NOT NULL,created REAL NOT NULL,info TEXT NOT NULL,
                PRIMARY KEY(uid,generation,side));
            CREATE INDEX IF NOT EXISTS by_song ON editions(uid,song);
            CREATE TABLE IF NOT EXISTS drafts(uid INTEGER NOT NULL,generation TEXT NOT NULL,body TEXT NOT NULL,
                PRIMARY KEY(uid,generation));
            CREATE TABLE IF NOT EXISTS config(name TEXT PRIMARY KEY);
            """)
            if not db.execute("SELECT 1 FROM config WHERE name='imported'").fetchone():
                self.import_existing(db)
                db.execute("INSERT INTO config VALUES('imported')")

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        try:
            with db:yield db
        finally:db.close()

    def import_existing(self,db):
        # Legacy jobs have no project ID. Pair only matching words and opposite
        # takes generated in the same short window. No audio files are changed.
        groups=[]
        for item in reversed(self.finish.library()):
            folder,job,_=self.finish.song(item['id'])
            request=folder/'request.json'
            log=json.loads(request.read_bytes()) if request.exists() else {}
            words=_sections(job['cues'])
            info=dict(title=item['title'],words=words,artist=log.get('artist',''),work=log.get('work',''),
                      genre=log.get('genre',''),moods=log.get('moods',[]),legacy=True)
            signature=(words,info['artist'],info['work'])
            group=next((g for g in reversed(groups) if g[0]==signature and item['created']-g[1]<600 and item['take'] not in g[2]),None)
            if not group:
                group=(signature,item['created'],set(),uuid4().hex)
                groups.append(group)
            group[2].add(item['take'])
            db.execute("INSERT INTO editions VALUES(0,?,?,?,?,?,?)",(group[3],group[3],job['id'],item['take'],item['created'],json.dumps(info)))

    def claim_available(self,request):
        value=request.headers.get('X-Arrangement-Pass','')
        if not (self.finish.ticket and value.isascii() and secrets.compare_digest(value,self.finish.ticket)):
            return False
        with self.db() as db:
            return db.execute('SELECT 1 FROM users WHERE owner=1').fetchone() is None

    def session(self,request,required=True):
        value=request.cookies.get(COOKIE,'')
        if value:
            with self.db() as db:
                user=db.execute("SELECT id,name,owner FROM users JOIN sessions ON uid=id WHERE token=? AND expires>?",
                                (_digest(value),int(time()))).fetchone()
            if user:return dict(user)
        if required:raise HTTPException(401,'请先登录。')

    def login(self,request,response,entry):
        old=_digest(request.cookies.get(COOKIE,''))
        if entry.action=='logout':
            with self.db() as db:db.execute("DELETE FROM sessions WHERE token=?",(old,))
            response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='strict')
            return {'user':None}
        name=unicodedata.normalize("NFKC",entry.username).strip()
        if not re.fullmatch(r'[\w.·-]{2,32}',name) or not 8<=len(entry.password)<=128:
            raise HTTPException(422,"用户名用 2–32 个汉字、字母或数字，密码至少 8 位。")
        login=name.casefold()
        now=int(time())
        with self.lock:
            for k in list(self.failures):
                self.failures[k]=[t for t in self.failures[k] if now-t<300]
                if not self.failures[k]:del self.failures[k]
            if len(self.failures[login])>=6 or sum(map(len,self.failures.values()))>=50:
                raise HTTPException(429,'尝试次数较多，请稍后再试。')
            claim=self.claim_available(request)
            with self.db() as db:
                row=db.execute('SELECT * FROM users WHERE login=?',(login,)).fetchone()
                salt=row['salt'] if row else secrets.token_bytes(16)
                digest=_password(entry.password,salt)
                if entry.action=='register':
                    if row:raise HTTPException(409,"用户名已被使用，请登录或换一个名字。")
                    uid=db.execute("INSERT INTO users(login,name,salt,password) VALUES(?,?,?,?)",
                                   (login,name,salt,digest)).lastrowid
                elif not row or not secrets.compare_digest(digest,row['password']):
                    self.failures[login].append(now)
                    raise HTTPException(401,'用户名或密码有误。')
                else:
                    uid,name=row['id'],row['name']
                if claim:
                    db.execute("UPDATE users SET owner=1 WHERE id=?",(uid,))
                    db.execute("UPDATE editions SET uid=? WHERE uid=0",(uid,))
                self.failures.pop(login,None)
                token=secrets.token_urlsafe(32)
                db.execute('DELETE FROM sessions WHERE token=? OR expires<=?',(old,now))
                db.execute('INSERT INTO sessions VALUES(?,?,?)',(_digest(token),uid,now+LIFE))
        response.set_cookie(COOKIE,token,secure=True,httponly=True,samesite='strict',path='/',max_age=LIFE)
        return {'user':name,'uid':uid}

    def allow(self,uid,key):
        with self.db() as db:
            if not db.execute("SELECT 1 FROM editions WHERE uid=? AND song=?",(uid,key)).fetchone():
                raise HTTPException(404,"没有找到这首歌。")

    def record(self,uid,pid,gid,req,launch):
        # Validate ownership and serialize registration before dispatching a paid job.
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute('SELECT uid FROM editions WHERE project=? LIMIT 1',(pid,)).fetchone()
            if existing and existing['uid']!=uid:raise HTTPException(404,'没有找到这个作品。')
            words=req.lyrics.manuscript()
            ref=req.reference
            info=dict(title=req.lyrics.title,words=words,artist=ref.expression_artist,timbre=ref.timbre_artist,
                      work=req.focus,genre=ref.genre,moods=ref.moods,instrument=req.instrument,
                      research_id=req.research_id,lyrics=req.lyrics.stored())
            if ref.humming_metadata:
                info['melody']=ref.humming_metadata.model_dump(exclude={'audio_url'})
            prior=db.execute('SELECT project,info FROM editions WHERE uid=? AND generation=?',(uid,gid)).fetchone()
            serialized=json.dumps(info,ensure_ascii=False,sort_keys=True)
            if prior and (prior['project']!=pid or prior['info']!=serialized):
                raise HTTPException(409,'这次词稿已变化，请另存新版本。')
            job=launch()
            db.execute("INSERT OR IGNORE INTO editions VALUES(?,?,?,?,?,?,?)",
                       (uid,pid,gid,job['id'],req.take,time(),serialized))
        return job

    def library(self,uid):
        with self.db() as db:
            rows=db.execute("""SELECT e.*,d.body FROM editions e LEFT JOIN drafts d ON e.uid=d.uid AND e.generation=d.generation
                               WHERE e.uid=? ORDER BY e.created DESC""",(uid,)).fetchall()
        result=[]
        for row in rows:
            try:
                _,job,frames=self.finish.song(row['song'])
            except HTTPException:
                continue
            info=json.loads(row['info'])
            # Rows from the brief manual-control release may carry old voice settings.
            info.pop("voice",None)
            info.pop("lead",None)
            request=self.finish.songs.root/row["song"]/"request.json"
            if request.exists():
                receipt=json.loads(request.read_bytes())
                raw=receipt.get("study")
                if raw:
                    try:
                        study=Profile.model_validate(raw)
                        if study.strength==100 and study.character_count>=1000:
                            info['study']=study.public_study()
                    except ValueError:
                        pass
            result.append(dict(id=row['song'],project=row['project'],generation=row['generation'],take=row['side'],
                duration=frames/44100,lines=len(job['cues']),created=row['created'],**info,
                draft=json.loads(row['body']) if row['body'] else None))
        return result

    def save(self,uid,draft):
        with self.db() as db:
            if not db.execute("SELECT 1 FROM editions WHERE uid=? AND generation=?",(uid,draft.generation)).fetchone():
                raise HTTPException(404,"没有找到这个版本。")
            db.execute("INSERT OR REPLACE INTO drafts VALUES(?,?,?)",(uid,draft.generation,draft.model_dump_json()))
        return {'saved':True}

