#!/usr/bin/env python3
"""Dependency-free local development server. Not a production authentication system."""
import base64, json, os, re, sqlite3, secrets, threading, time, urllib.request, urllib.error
from contextlib import contextmanager
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, unquote

ROOT=Path(__file__).resolve().parent
DB=ROOT/'data'/'catalog.sqlite3'
FILES=ROOT/'uploads'
TOKEN=os.getenv('ADMIN_TOKEN','')
PORT=int(os.getenv('PORT','8080'))
LOCK=threading.Lock()
FIELDS=('id','title','description','context','design_class','rooms','style','creator','source_url','license','dimensions','material','print_notes','installation_notes','mounting_method','outlet_requirements','cable_notes','sensor_fit_status','thumbnail_url','model_file_url','status')

@contextmanager
def db():
    conn=sqlite3.connect(DB,timeout=15)
    conn.row_factory=sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init():
    DB.parent.mkdir(exist_ok=True); FILES.mkdir(exist_ok=True)
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS designs (id TEXT PRIMARY KEY, payload TEXT NOT NULL, status TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')


        c.execute('CREATE TABLE IF NOT EXISTS migrations (name TEXT PRIMARY KEY)')
        if c.execute("INSERT OR IGNORE INTO migrations VALUES ('floor-toilet-refresh')").rowcount:
            retired = ('discrete-floor-enclosure', 'plant-pot-spiral', 'plant-pot-square-holes', 'spiral-vase', 'small-clear-vase', 'discrete-toilet-enclosure', 'toilet-enclosure-behind-hinge', 'toilet-enclosure-in-seat')
            for design_id in retired:
                row = c.execute('SELECT payload FROM designs WHERE id=?', (design_id,)).fetchone()
                if row:
                    record = json.loads(row['payload'])
                    record['status'] = 'retired'
                    c.execute('UPDATE designs SET status=?, payload=? WHERE id=?', ('retired', json.dumps(record), design_id))

def valid_design(x):
    if not isinstance(x,dict): raise ValueError('Expected a JSON object')
    d={k:x.get(k,'') for k in FIELDS}
    if not re.fullmatch('[a-z0-9][a-z0-9-]{1,63}',str(d['id'])):raise ValueError('id must be a 2-64 character lowercase slug')
    if not isinstance(d['title'],str) or not 2<=len(d['title'])<=140:raise ValueError('title must be 2-140 characters')
    if d['context'] not in ('Floor','Toilet'):raise ValueError('context must be Floor or Toilet')
    if d['design_class'] not in ('Hidden','Decorative'):raise ValueError('design_class must be Hidden or Decorative')
    if d['status'] not in ('draft','active','retired'):raise ValueError('status must be draft, active, or retired')
    if not isinstance(d['rooms'],list) or not all(isinstance(v,str) for v in d['rooms']):raise ValueError('rooms must be a string array')
    for k,v in d.items():
        if k!='rooms' and (not isinstance(v,str) or len(v)>5000):raise ValueError('Invalid field: '+k)
    for k in ('source_url','thumbnail_url','model_file_url'):
        v=d[k]
        if v and not (v.startswith('/uploads/') or v.startswith('https://')):raise ValueError(k+' must be HTTPS or an uploaded file path')
    return d

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def headers_common(self,ctype='application/json; charset=utf-8'):
        self.send_header('Content-Type',ctype)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self' 'unsafe-inline'; img-src 'self' https: data: blob:; connect-src 'self'; frame-ancestors 'none'")
    def respond(self,status,obj):
        body=json.dumps(obj).encode();self.send_response(status);self.headers_common();self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    def fail(self,status,msg):self.respond(status,{'error':msg})
    def read_json(self):
        size=int(self.headers.get('Content-Length','0'))
        if size<1 or size>22_000_000:raise ValueError('Body must be 1 byte to 22 MB')
        return json.loads(self.rfile.read(size))
    def authorized(self):
        if not TOKEN or len(TOKEN)<24:return False
        v=self.headers.get('Authorization','')
        return v.startswith('Bearer ') and secrets.compare_digest(v[7:],TOKEN)
    def require_admin(self):
        if not self.authorized():self.fail(401,'Admin authorization required');return False
        return True
    def do_GET(self):
        path=unquote(urlsplit(self.path).path)
        if path=='/api/health':return self.respond(200,{'ok':True,'admin_configured':len(TOKEN)>=24})
        if path=='/api/designs':
            with db() as c:rows=c.execute('SELECT payload FROM designs WHERE status=? ORDER BY updated_at DESC',('active',)).fetchall()
            return self.respond(200,{'designs':[json.loads(r['payload']) for r in rows]})
        if path=='/api/admin/designs':
            if not self.require_admin():return
            with db() as c:rows=c.execute('SELECT payload FROM designs ORDER BY updated_at DESC').fetchall()
            return self.respond(200,{'designs':[json.loads(r['payload']) for r in rows]})
        if path=='/':path='/index.html'
        if path in ('/index.html','/instructions.html','/admin.html','/app.js'):
            file=ROOT/path.lstrip('/')
            return self.file(file,'text/html; charset=utf-8' if path.endswith('.html') else 'application/javascript; charset=utf-8')
        if path.startswith('/assembly/'):
            name = path.removeprefix('/assembly/')
            if not re.fullmatch(r'[A-Za-z0-9-]+\.(?:pdf|png|stl)', name):
                return self.fail(404, 'Not found')
            mime = {'pdf': 'application/pdf', 'png': 'image/png', 'stl': 'application/octet-stream'}
            return self.file(ROOT / 'assembly' / name, mime[name.rsplit('.', 1)[1]])
        if path.startswith('/uploads/'):
            name=path[len('/uploads/'):]
            if not re.fullmatch(r'[a-f0-9]{32}\.(stl|step|stp|obj|png|jpg|jpeg|webp)',name):return self.fail(404,'Not found')
            ext=name.rsplit('.',1)[-1]
            types={'stl':'application/octet-stream','step':'application/octet-stream','stp':'application/octet-stream','obj':'text/plain','png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','webp':'image/webp'}
            return self.file(FILES/name,types[ext])
        return self.fail(404,'Not found')
    def file(self,file,ctype):
        if not file.is_file():return self.fail(404,'Not found')
        data=file.read_bytes();self.send_response(200);self.headers_common(ctype);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def do_POST(self):
        path=urlsplit(self.path).path
        if path not in ('/api/admin/designs','/api/admin/upload'):return self.fail(404,'Not found')
        if not self.require_admin():return
        try:
            x=self.read_json()
            if not isinstance(x,dict):raise ValueError('Expected a JSON object')
            if path=='/api/admin/designs':
                d=valid_design(x)
                with db() as c:c.execute('INSERT INTO designs (id,payload,status) VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,status=excluded.status,updated_at=CURRENT_TIMESTAMP',(d['id'],json.dumps(d),d['status']))
                return self.respond(200,{'design':d})
            ext=str(x.get('extension','')).lower().lstrip('.')
            if ext not in ('stl','step','stp','obj','png','jpg','jpeg','webp'):raise ValueError('Unsupported file extension')
            raw=base64.b64decode(x['base64'],validate=True)
            if not raw or len(raw)>15_000_000:raise ValueError('File must be under 15 MB')
            name=secrets.token_hex(16)+'.'+ext
            (FILES/name).write_bytes(raw)
            return self.respond(201,{'url':'/uploads/'+name})
        except (ValueError,KeyError,TypeError,json.JSONDecodeError) as e:return self.fail(400,str(e))
    def do_DELETE(self):
        path=urlsplit(self.path).path
        if not path.startswith('/api/admin/designs/'):return self.fail(404,'Not found')
        if not self.require_admin():return
        slug=path.rsplit('/',1)[-1]
        with db() as c:result=c.execute('DELETE FROM designs WHERE id=?',(slug,))
        self.respond(200,{'deleted':result.rowcount>0})
if __name__=='__main__':
    init()
    print(f'HomeSense running at http://127.0.0.1:{PORT} | Admin: http://127.0.0.1:{PORT}/admin.html')
    if len(TOKEN)<24:print('WARNING: ADMIN_TOKEN missing/short; admin writes disabled')
    ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()

