"""流通扩展：预约、书单、规则、元数据、个人密码和 CSV 导出。"""
from datetime import date, timedelta
import csv, io
from fastapi import Request, Response, HTTPException
from pydantic import BaseModel, Field

class Rules(BaseModel):
    loan_days: int = Field(ge=1,le=180)
    max_loans: int = Field(ge=1,le=50)
    renewal_limit: int = Field(ge=0,le=5)
class Meta(BaseModel):
    id: str
    category: str = Field(min_length=1,max_length=50)
    location: str = Field(min_length=1,max_length=100)
    summary: str = Field(default='',max_length=2000)
class Password(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8,max_length=128)
class ID(BaseModel):
    id: str | int

def setup(app,connect,current,admin,fail,password_hash,verify,sessions):
    with connect() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS metadata(book TEXT PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE, category TEXT,location TEXT,summary TEXT);
        CREATE TABLE IF NOT EXISTS favorites(user INTEGER REFERENCES users(id) ON DELETE CASCADE,book TEXT REFERENCES books(id) ON DELETE CASCADE,PRIMARY KEY(user,book));
        CREATE TABLE IF NOT EXISTS holds(id INTEGER PRIMARY KEY,user INTEGER REFERENCES users(id) ON DELETE CASCADE,book TEXT REFERENCES books(id) ON DELETE CASCADE,created TEXT,status TEXT DEFAULT 'waiting');
        CREATE UNIQUE INDEX IF NOT EXISTS active_hold ON holds(user,book) WHERE status='waiting';
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value INTEGER);''')
        for k,v in [('loan_days',30),('max_loans',5),('renewal_limit',1)]: c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(k,v))
        for i,b in enumerate(c.execute('SELECT id,title FROM books').fetchall()):
            category='数理科学' if any(s in b['title'] for s in ('数学','时间简史')) else '文学小说'
            c.execute('INSERT OR IGNORE INTO metadata VALUES(?,?,?,?)',(b['id'],category,f'二层 · {"B" if category=="数理科学" else "A"}{i//6+1:02d}书架',''))
    def rules(c): return dict(c.execute('SELECT key,value FROM settings').fetchall())
    def enrich(c,u,books):
        meta={r['book']:dict(r) for r in c.execute('SELECT * FROM metadata')}
        for b in books: b.update(meta.get(b['id'],{'category':'未分类','location':'待编目','summary':''}))
        holds=[dict(r) for r in c.execute('SELECT h.*,u.name,b.title FROM holds h JOIN users u ON h.user=u.id JOIN books b ON h.book=b.id WHERE h.status=\'waiting\' ORDER BY h.id')]
        for h in holds:
            queue=[r for r in holds if r['book']==h['book']]
            h['position']=next(i+1 for i,r in enumerate(queue) if r['id']==h['id'])
            b=next(b for b in books if b['id']==h['book'])
            h['ready']=h['position']<=max(0,b['stock']-b['borrowed'])
        return {'rules':rules(c),'favorites':[r[0] for r in c.execute('SELECT book FROM favorites WHERE user=?',(u['id'],))], 'holds':holds if u['role']=='admin' else [h for h in holds if h['user']==u['id']]}
    @app.post('/api/saveRules')
    def save_rules(data:Rules,request:Request):
        admin(request)
        with connect() as c: c.executemany('UPDATE settings SET value=? WHERE key=?',[(v,k) for k,v in data.model_dump().items()])
        return {'ok':True}
    @app.post('/api/saveMeta')
    def save_meta(data:Meta,request:Request):
        admin(request)
        if not data.category.strip() or not data.location.strip(): fail('分类与位置不可为空')
        with connect() as c:
            if not c.execute('SELECT 1 FROM books WHERE id=?',(data.id,)).fetchone(): fail('图书不存在')
            c.execute('INSERT INTO metadata VALUES(?,?,?,?) ON CONFLICT(book) DO UPDATE SET category=excluded.category,location=excluded.location,summary=excluded.summary',(data.id,data.category.strip(),data.location.strip(),data.summary))
        return {'ok':True}
    @app.post('/api/favorite')
    def favorite(data:ID,request:Request):
        u=current(request)
        with connect() as c:
            if not c.execute('SELECT 1 FROM books WHERE id=?',(data.id,)).fetchone(): fail('图书不存在')
            if c.execute('SELECT 1 FROM favorites WHERE user=? AND book=?',(u['id'],data.id)).fetchone(): c.execute('DELETE FROM favorites WHERE user=? AND book=?',(u['id'],data.id))
            else: c.execute('INSERT INTO favorites VALUES(?,?)',(u['id'],data.id))
        return {'ok':True}
    @app.post('/api/hold')
    def hold(data:ID,request:Request):
        u=current(request)
        with connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM books WHERE id=?',(data.id,)).fetchone(): fail('图书不存在')
            if c.execute('SELECT 1 FROM loans WHERE user=? AND book=? AND returned IS NULL',(u['id'],data.id)).fetchone(): fail('已借阅此书，无需预约')
            if c.execute("SELECT 1 FROM holds WHERE user=? AND book=? AND status='waiting'",(u['id'],data.id)).fetchone(): fail('已在预约队列中')
            c.execute('INSERT INTO holds(user,book,created) VALUES(?,?,?)',(u['id'],data.id,date.today().isoformat()))
        return {'ok':True}
    @app.post('/api/cancelHold')
    def cancel_hold(data:ID,request:Request):
        u=current(request)
        with connect() as c:
            h=c.execute('SELECT * FROM holds WHERE id=?',(data.id,)).fetchone()
            if not h or (h['user']!=u['id'] and u['role']!='admin'): raise HTTPException(403,'无法取消他人的预约')
            c.execute("UPDATE holds SET status='cancelled' WHERE id=?",(data.id,))
        return {'ok':True}
    @app.post('/api/password')
    def password(data:Password,request:Request):
        u=current(request)
        with connect() as c:
            p=c.execute('SELECT password FROM users WHERE id=?',(u['id'],)).fetchone()[0]
            if not verify(data.old_password,p): fail('原密码不正确')
            c.execute('UPDATE users SET password=? WHERE id=?',(password_hash(data.new_password),u['id']))
        for t in list(sessions):
            if sessions[t][0]==u['id']: del sessions[t]
        return {'ok':True}
    @app.get('/api/export')
    def export(request:Request,kind:str='books'):
        admin(request)
        with connect() as c:
            if kind=='books': rows=c.execute('SELECT b.id ISBN,b.title 书名,b.author 作者,b.publisher 出版社,b.date 出版日期,b.price 价格,b.stock 总库存,coalesce(m.category,\'未分类\') 分类,coalesce(m.location,\'待编目\') 位置 FROM books b LEFT JOIN metadata m ON m.book=b.id').fetchall()
            elif kind=='loans': rows=c.execute('SELECT u.name 读者,b.title 书名,l.book ISBN,l.start 借阅日期,l.due 应还日期,coalesce(l.returned,\'\') 归还日期 FROM loans l JOIN users u ON u.id=l.user JOIN books b ON b.id=l.book ORDER BY l.id DESC').fetchall()
            else: fail('不支持的导出类型')
        out=io.StringIO();w=csv.writer(out)
        if rows:
            w.writerow(rows[0].keys())
            for row in rows: w.writerow(["'"+str(v) if str(v).startswith(('=','+','-','@','\t','\r')) else v for v in row])
        return Response(('\ufeff'+out.getvalue()).encode('utf-8'),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="{kind}.csv"'})
    return rules,enrich
