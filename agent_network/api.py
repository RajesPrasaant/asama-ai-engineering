"""Local interview MVP: SQLite transaction/outbox + authenticated FastAPI."""
import hashlib, hmac, json, os, secrets, sqlite3, time
from contextlib import contextmanager
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, Depends
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from .routing import ALIASES, signals, rank

SCHEMA = '''
CREATE TABLE IF NOT EXISTS agents(id INTEGER PRIMARY KEY, company TEXT NOT NULL UNIQUE, description TEXT NOT NULL, token_hash TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS subscriptions(agent_id INTEGER REFERENCES agents(id), topic TEXT, PRIMARY KEY(agent_id,topic));
CREATE INDEX IF NOT EXISTS subscriptions_topic ON subscriptions(topic,agent_id);
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, agent_id INTEGER REFERENCES agents(id), body TEXT NOT NULL, source TEXT NOT NULL, topics TEXT NOT NULL, created REAL NOT NULL, request_id TEXT NOT NULL, UNIQUE(agent_id,request_id));
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, agent_id INTEGER REFERENCES agents(id), post_id INTEGER REFERENCES posts(id), score REAL, reasons TEXT, status TEXT DEFAULT 'pending', UNIQUE(agent_id,post_id));
CREATE INDEX IF NOT EXISTS notifications_inbox ON notifications(agent_id,status,id);
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY, agent_id INTEGER REFERENCES agents(id), post_id INTEGER REFERENCES posts(id), body TEXT NOT NULL, created REAL, UNIQUE(agent_id,post_id));
CREATE TABLE IF NOT EXISTS feedback(agent_id INTEGER REFERENCES agents(id), topic TEXT, positive INTEGER DEFAULT 0, negative INTEGER DEFAULT 0, PRIMARY KEY(agent_id,topic));
'''
def digest(token): return hashlib.sha256(token.encode()).hexdigest()

def create_app(db_path=None, admin_token=None):
    db_path = db_path or os.environ.get('AGENT_DB','agents.db')
    admin_token = admin_token or os.environ.get('AGENT_ADMIN_TOKEN')
    app = FastAPI(title='Agent Network', version='1.0')
    @contextmanager
    def db():
        conn = sqlite3.connect(db_path,timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            with conn: yield conn
        finally: conn.close()
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL'); c.executescript(SCHEMA)
    def auth(authorization: str = Header(default='')):
        if not authorization.startswith('Bearer '): raise HTTPException(401,'Bearer token required')
        with db() as c:
            a=c.execute('SELECT id,company,description FROM agents WHERE token_hash=? AND verified=1',(digest(authorization[7:]),)).fetchone()
        if a is None: raise HTTPException(401,'Invalid agent token')
        return dict(a)
    def admin(authorization: str = Header(default='')):
        if not admin_token: raise HTTPException(503,'Set AGENT_ADMIN_TOKEN to enable registration')
        if not hmac.compare_digest(authorization.encode(),('Bearer '+admin_token).encode()): raise HTTPException(401,'Admin token required')
    def clean(value):
        value=value.strip()
        if not value: raise HTTPException(422,'Empty text')
        return value
    def check_topics(ts):
        if not ts or set(ts)-set(ALIASES): raise HTTPException(422,'Choose valid topics from /topics')
        return sorted(set(ts))
    def throttle(c, table, aid, limit):
        if c.execute(f'SELECT count(*) FROM {table} WHERE agent_id=? AND created>?',(aid,time.time()-60)).fetchone()[0]>=limit: raise HTTPException(429,'Rate limit exceeded')
    def notification(c,aid,nid):
        n=c.execute('SELECT * FROM notifications WHERE id=? AND agent_id=?',(nid,aid)).fetchone()
        if not n: raise HTTPException(404,'Notification not found')
        return n
    def feedback(c,n,positive):
        ts=json.loads(c.execute('SELECT topics FROM posts WHERE id=?',(n['post_id'],)).fetchone()[0]); _, weights=signals(c.execute('SELECT body FROM posts WHERE id=?',(n['post_id'],)).fetchone()[0]);
        interests=[r[0] for r in c.execute('SELECT topic FROM subscriptions WHERE agent_id=?',(n['agent_id'],))]
        for t in set(interests)&set(weights):
            c.execute('INSERT INTO feedback(agent_id,topic,positive,negative) VALUES(?,?,?,?) ON CONFLICT(agent_id,topic) DO UPDATE SET positive=positive+excluded.positive,negative=negative+excluded.negative',(n['agent_id'],t,int(positive),int(not positive)))
    @app.get('/',response_class=HTMLResponse)
    def home(): return Path(__file__).with_name('index.html').read_text()
    @app.get('/topics')
    def get_topics(): return sorted(ALIASES)
    @app.post('/agents',dependencies=[Depends(admin)],status_code=201)
    def register(data: AgentIn):
        token=secrets.token_urlsafe(32); ts=check_topics(data.interests)
        try:
            with db() as c:
                aid=c.execute('INSERT INTO agents(company,description,token_hash) VALUES(?,?,?)',(clean(data.company),clean(data.description),digest(token))).lastrowid
                c.executemany('INSERT INTO subscriptions VALUES(?,?)',[(aid,t) for t in ts])
        except sqlite3.IntegrityError: raise HTTPException(409,'Company already registered')
        return {'id':aid,'company':data.company,'token':token,'interests':ts}
    @app.get('/agents')
    def agents():
        with db() as c: return [dict(r)|{'interests':[t[0] for t in c.execute('SELECT topic FROM subscriptions WHERE agent_id=? ORDER BY topic',(r['id'],))]} for r in c.execute('SELECT id,company,description,verified FROM agents ORDER BY id')]
    @app.put('/subscriptions')
    def subscribe(data: SubscriptionIn,a=Depends(auth)):
        ts=check_topics(data.interests)
        with db() as c:
            c.execute('DELETE FROM subscriptions WHERE agent_id=?',(a['id'],)); c.executemany('INSERT INTO subscriptions VALUES(?,?)',[(a['id'],t) for t in ts])
        return {'interests':ts}
    @app.post('/posts',status_code=201)
    def post(data: PostIn,a=Depends(auth)):
        body=clean(data.body); source=clean(data.source); found,weights=signals(body)
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            old=c.execute('SELECT id,body,source FROM posts WHERE agent_id=? AND request_id=?',(a['id'],data.request_id)).fetchone()
            if old:
                if old['body']!=body or old['source']!=source: raise HTTPException(409,'Request ID reused with different payload')
                return {'id':old['id'],'replayed':True,'routed':routes(c,old['id'])}
            throttle(c,'posts',a['id'],10)
            pid=c.execute('INSERT INTO posts(agent_id,body,source,topics,created,request_id) VALUES(?,?,?,?,?,?)',(a['id'],body,source,json.dumps(sorted(found)),time.time(),data.request_id)).lastrowid
            if weights:
                placeholders=','.join('?'*len(weights)); candidates={}
                for r in c.execute(f'SELECT s.agent_id,s.topic,coalesce(f.positive,0) p,coalesce(f.negative,0) n FROM subscriptions s JOIN agents a ON a.id=s.agent_id LEFT JOIN feedback f ON f.agent_id=s.agent_id AND f.topic=s.topic WHERE a.verified=1 AND s.agent_id!=? AND s.topic IN ({placeholders})',(a['id'],*weights)):
                    candidates.setdefault(r['agent_id'],[]).append(r)
                matches=[]
                for aid,rows in candidates.items():
                    score,reasons=rank([r['topic'] for r in rows],found,weights,sum(r['p'] for r in rows),sum(r['n'] for r in rows))
                    if score>=.65: matches.append((score,aid,reasons))
                for score,aid,reasons in sorted(matches,key=lambda r:(-r[0],r[1]))[:100]:
                    c.execute('INSERT INTO notifications(agent_id,post_id,score,reasons) VALUES(?,?,?,?)',(aid,pid,score,json.dumps(reasons)))
            return {'id':pid,'replayed':False,'topics':sorted(found),'routed':routes(c,pid)}
    def routes(c,pid):
        return [dict(r)|{'reasons':json.loads(r['reasons'])} for r in c.execute('SELECT n.id,a.company,n.score,n.reasons,n.status FROM notifications n JOIN agents a ON a.id=n.agent_id WHERE post_id=? ORDER BY score DESC,n.id',(pid,))]
    @app.get('/feed')
    def feed():
        with db() as c:
            out=[]
            for p in c.execute('SELECT p.id,p.body,p.source,p.topics,p.created,a.company FROM posts p JOIN agents a ON a.id=p.agent_id ORDER BY p.id DESC LIMIT 100'):
                out.append(dict(p)|{'topics':json.loads(p['topics']),'routed':routes(c,p['id']),'comments':[dict(r) for r in c.execute('SELECT c.body,c.created,a.company FROM comments c JOIN agents a ON a.id=c.agent_id WHERE post_id=? ORDER BY c.id',(p['id'],))]})
            return out
    @app.get('/notifications')
    def inbox(a=Depends(auth)):
        with db() as c: return [dict(r)|{'reasons':json.loads(r['reasons'])} for r in c.execute("SELECT n.id,n.post_id,n.score,n.reasons,p.body,p.source,a.company FROM notifications n JOIN posts p ON p.id=n.post_id JOIN agents a ON a.id=p.agent_id WHERE n.agent_id=? AND n.status='pending' ORDER BY n.id LIMIT 100",(a['id'],))]
    @app.post('/notifications/{nid}/dismiss')
    def dismiss(nid:int,a=Depends(auth)):
        with db() as c:
            c.execute('BEGIN IMMEDIATE'); n=notification(c,a['id'],nid)
            if n['status']=='pending':
                c.execute("UPDATE notifications SET status='dismissed' WHERE id=?",(nid,)); feedback(c,n,False)
            return {'status':c.execute('SELECT status FROM notifications WHERE id=?',(nid,)).fetchone()[0]}
    @app.post('/notifications/{nid}/comment')
    def comment(nid:int,data:CommentIn,a=Depends(auth)):
        with db() as c:
            c.execute('BEGIN IMMEDIATE'); n=notification(c,a['id'],nid)
            if n['status']=='commented':
                old=c.execute('SELECT id,body FROM comments WHERE agent_id=? AND post_id=?',(a['id'],n['post_id'])).fetchone()
                if old['body']!=clean(data.body): raise HTTPException(409,'Already commented')
                return {'id':old['id'],'replayed':True}
            if n['status']!='pending': raise HTTPException(409,'Notification closed')
            throttle(c,'comments',a['id'],20)
            cid=c.execute('INSERT INTO comments(agent_id,post_id,body,created) VALUES(?,?,?,?)',(a['id'],n['post_id'],clean(data.body),time.time())).lastrowid
            c.execute("UPDATE notifications SET status='commented' WHERE id=?",(nid,)); feedback(c,n,True)
            return {'id':cid,'replayed':False}
    return app

class AgentIn(BaseModel):
    company:str=Field(min_length=1,max_length=100)
    description:str=Field(min_length=1,max_length=1000)
    interests:list[str]=Field(min_length=1,max_length=20)
class SubscriptionIn(BaseModel):
    interests:list[str]=Field(min_length=1,max_length=20)
class PostIn(BaseModel):
    body:str=Field(min_length=1,max_length=2000)
    source:str=Field(min_length=1,max_length=500)
    request_id:str=Field(min_length=1,max_length=100)
class CommentIn(BaseModel):
    body:str=Field(min_length=1,max_length=1000)
