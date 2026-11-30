import os, sqlite3, secrets, hashlib, time, json, hmac, getpass
from pathlib import Path
from contextlib import contextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get('TOEIC_DB', str(ROOT / 'data' / 'toeic.sqlite3')))
COOKIE = 'toeic_session'
SECURE = os.environ.get('TOEIC_HTTPS', '0') == '1'
TTL = 86400
USERNAME = os.environ.get('TOEIC_USERNAME', 'Admin@123')
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

@contextmanager
def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    try:
        with c:
            yield c
    finally:
        c.close()

def init():
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY CHECK(id=1), salt TEXT, hash TEXT);
        CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires INTEGER);
        CREATE TABLE IF NOT EXISTS progress (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT);
        CREATE TABLE IF NOT EXISTS failures (ip TEXT, ts INTEGER); CREATE INDEX IF NOT EXISTS failure_time ON failures(ts);''')

def digest(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600_000).hex()

def configure(password):
    if len(password) < 8: raise ValueError('Mật khẩu cần ít nhất 8 ký tự.')
    salt = secrets.token_hex(24)
    with db() as c:
        c.execute('INSERT OR REPLACE INTO account VALUES (1,?,?)',(salt,digest(password,salt)))
        c.execute('DELETE FROM sessions')

init()
with db() as c:
    configured = c.execute('SELECT 1 FROM account WHERE id=1').fetchone()
if not configured and os.environ.get('TOEIC_PASSWORD'):
    configure(os.environ['TOEIC_PASSWORD'])

@app.middleware('http')
async def security(request, call_next):
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response

def token_hash(value): return hashlib.sha256(value.encode()).hexdigest()
def authenticated(r):
    token = r.cookies.get(COOKIE, '')
    if not token or len(token)>128: return False
    with db() as c:
        return bool(c.execute('SELECT 1 FROM sessions WHERE token=? AND expires>?',(token_hash(token),int(time.time()))).fetchone())

def require(r):
    if not authenticated(r): raise HTTPException(401,'Đăng nhập trước.')

def write_guard(r):
    # Custom header requires a same-origin script or an explicitly authorized CORS preflight; no CORS is enabled.
    if r.headers.get('X-TOEIC-Request') != '1': raise HTTPException(403)

async def body(r, limit):
    data=bytearray()
    async for chunk in r.stream():
        data.extend(chunk)
        if len(data)>limit: raise HTTPException(413)
    try: value=json.loads(data)
    except (ValueError, UnicodeError): raise HTTPException(400,'JSON không hợp lệ.')
    if not isinstance(value,dict): raise HTTPException(400)
    return value

def page(name): return HTMLResponse((ROOT/'templates'/name).read_text(encoding='utf-8'))

@app.get('/')
def index(r: Request):
    return page('index.html') if authenticated(r) else RedirectResponse('/login',303)

@app.get('/login')
def login_page(r: Request):
    return RedirectResponse('/',303) if authenticated(r) else page('login.html')

@app.post('/api/login')
async def login(r: Request):
    write_guard(r)
    data=await body(r,4096)
    username,password=data.get('username'),data.get('password')
    if not isinstance(username,str) or not isinstance(password,str) or len(password)>256 or len(username)>128: raise HTTPException(400)
    now=int(time.time()); ip=r.client.host if r.client else 'unknown'
    with db() as c:
        c.execute('DELETE FROM failures WHERE ts<=?',(now-300,))
        # Count all attempts before password verification, limiting concurrent guesses too.
        if c.execute('SELECT COUNT(*) FROM failures WHERE ip=?',(ip,)).fetchone()[0]>=8: raise HTTPException(429)
        c.execute('INSERT INTO failures VALUES (?,?)',(ip,now))
        row=c.execute('SELECT salt,hash FROM account WHERE id=1').fetchone()
    if not row: raise HTTPException(503,'Chưa thiết lập mật khẩu.')
    valid=hmac.compare_digest(digest(password,row[0]),row[1])
    if not (valid and hmac.compare_digest(username.encode(),USERNAME.encode())): raise HTTPException(401,'Sai thông tin đăng nhập.')
    token=secrets.token_urlsafe(32)
    with db() as c:
        c.execute('DELETE FROM failures WHERE ip=?',(ip,))
        c.execute('DELETE FROM sessions WHERE expires<=?',(now,))
        old=r.cookies.get(COOKIE)
        if old: c.execute('DELETE FROM sessions WHERE token=?',(token_hash(old),))
        c.execute('INSERT INTO sessions VALUES (?,?)',(token_hash(token),now+TTL))
    response=JSONResponse({'ok':True})
    response.set_cookie(COOKIE,token,max_age=TTL,httponly=True,secure=SECURE,samesite='strict',path='/')
    return response

@app.post('/api/logout')
def logout(r: Request):
    write_guard(r)
    with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(token_hash(r.cookies.get(COOKIE,'')),))
    response=JSONResponse({'ok':True}); response.delete_cookie(COOKIE,path='/',secure=SECURE,httponly=True,samesite='strict'); return response

@app.get('/api/progress')
def get_progress(r: Request):
    require(r)
    with db() as c: row=c.execute('SELECT payload FROM progress WHERE id=1').fetchone()
    return json.loads(row[0]) if row else {}

@app.put('/api/progress')
async def put_progress(r: Request):
    require(r); write_guard(r); d=await body(r,128_000)
    def integer(v,lo,hi): return type(v) is int and lo<=v<=hi
    def ids(v,n): return isinstance(v,list) and len(v)<=n and all(integer(x,0,n-1) for x in v) and len(set(v))==len(v)
    k,g,m,a,b,h=(d.get(x) for x in ('known','grammarKnown','mistakes','answered','correct','attempts'))
    if not (ids(k,501) and ids(g,40) and isinstance(m,dict) and len(m)<=501 and all(key.isascii() and key.isdecimal() and len(key)<=3 and 0<=int(key)<501 and integer(v,1,10**9) for key,v in m.items()) and integer(a,0,10**9) and integer(b,0,a) and isinstance(h,list) and len(h)<=100): raise HTTPException(400,'Tiến độ không hợp lệ.')
    for item in h:
        if not isinstance(item,dict) or not isinstance(item.get('mode'),str) or len(item['mode'])>80 or not isinstance(item.get('date'),str) or len(item['date'])>50 or not integer(item.get('total'),0,501) or not integer(item.get('score'),0,item['total']): raise HTTPException(400)
    clean=dict(known=k,grammarKnown=g,mistakes=m,answered=a,correct=b,attempts=h)
    with db() as c: c.execute('INSERT OR REPLACE INTO progress VALUES (1,?)',(json.dumps(clean,ensure_ascii=False),))
    return {'ok':True}

if __name__=='__main__':
    import sys
    if '--setup' in sys.argv:
        password=getpass.getpass('Nhập mật khẩu Admin: ')
        if password!=getpass.getpass('Nhập lại mật khẩu: '): raise SystemExit('Mật khẩu không khớp.')
        configure(password); print('Đã lưu mật khẩu dạng băm; các phiên cũ đã bị hủy.')
    else:
        import uvicorn
        uvicorn.run(app,host='127.0.0.1',port=8000)
