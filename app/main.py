import base64, csv, io, json, os, secrets, time, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update, delete, func, text
from sqlalchemy.exc import IntegrityError
from .db import *
from .security import *
from .domain import calculate, money
from . import invites
from .phone_link import eligible, normalize, require_manual, roster_matches

ADMIN = ('owner', 'director', 'hr')
FINANCE = ('owner', 'accountant', 'director')
MANAGEMENT = ADMIN + ('manager',)
KINDS = {'shifts', 'requests', 'kpi', 'tasks', 'quality', 'recruitment', 'documents', 'announcements', 'reports'}
TZ = ZoneInfo('Asia/Tashkent')
def uid(): return str(uuid.uuid4())
def today(): return datetime.now(TZ).date().isoformat()
def dump(value): return json.dumps(value, ensure_ascii=False)
def fail(condition, message, code=422):
    if condition: raise HTTPException(code, message)
def log(c, u, action, target, details=None):
    c.execute(audit.insert().values(id=uid(), actor=u['id'], action=action, target=target, details=dump(details or {}), at=now()))
def row(c, table, key):
    r = c.execute(select(table).where(table.c.id == key)).mappings().first()
    fail(not r, 'Record not found', 404)
    return dict(r)
def scope(c, u, employee_id):
    e = row(c, employees, employee_id)
    if u['role'] == 'employee': fail(employee_id != u['employee_id'], 'Permission denied', 403)
    if u['role'] == 'manager': fail(e['department_id'] != u['department_id'], 'Permission denied', 403)
    return e
def allowed_ids(c, u):
    q = select(employees.c.id)
    if u['role'] == 'employee': q = q.where(employees.c.id == u['employee_id'])
    if u['role'] == 'manager': q = q.where(employees.c.department_id == u['department_id'])
    return list(c.execute(q).scalars())
def notify(c, employee_id, message, key):
    for user_id in c.execute(select(users.c.id).where(users.c.employee_id == employee_id)).scalars():
        exists = c.execute(select(notifications.c.id).where(notifications.c.dedupe == key + user_id)).first()
        if not exists: c.execute(notifications.insert().values(id=uid(), user_id=user_id, text=message, status='pending', attempts=0, created_at=now(), dedupe=key + user_id))

@asynccontextmanager
async def lifespan(app):
    if PRODUCTION:
        fail(not os.environ.get('DATABASE_URL', '').startswith(('postgres',)), 'Production requires PostgreSQL', 503)
        cipher()
    yield
app = FastAPI(title='AKIF HR', lifespan=lifespan)
app.mount('/static', StaticFiles(directory=Path(__file__).parent / 'static'), name='static')

@app.middleware('http')
async def security_headers(request, call_next):
    if request.method in ('POST','PUT','PATCH'):
        body = await request.body()
        if len(body) > 8*1024*1024:
            return JSONResponse({'detail':'Request too large'},status_code=413)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"
    return response
@app.exception_handler(IntegrityError)
async def integrity_error(request, exc): return JSONResponse({'detail': 'Conflicting or duplicate record'}, status_code=409)
@app.exception_handler(ValueError)
async def value_error(request, exc): return JSONResponse({'detail': str(exc)}, status_code=422)
@app.get('/')
@app.get('/mini')
def index(): return FileResponse(Path(__file__).parent / 'static/index.html')
@app.get('/health')
def health():
    with engine.connect() as c: c.execute(text('SELECT 1'))
    return {'status':'ok'}

def session_response(c, u, mini=False):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    c.execute(sessions.insert().values(token=digest(token), user_id=u['id'], csrf=csrf, expires=int(time.time()) + 8*3600))
    if mini: return JSONResponse({'csrf':csrf,'session':token})
    res = JSONResponse({'csrf':csrf})
    res.set_cookie('akif_session', token, httponly=True, secure=PRODUCTION, samesite='lax', max_age=8*3600)
    return res

@app.post('/api/login')
async def login(request: Request):
    b = await request.json()
    with engine.begin() as c:
        # Persistent rate limit survives process restarts; no password is logged.
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat()
        target = str(b.get('email','')).lower()[:200]
        count = c.execute(select(func.count()).select_from(audit).where(audit.c.action=='login_failed', audit.c.target==target, audit.c.at>cutoff)).scalar()
        fail(count >= 10, 'Too many attempts. Retry in 15 minutes.', 429)
        u = c.execute(select(users).where(users.c.email==target, users.c.active==1)).mappings().first()
        valid = bool(u and verify_password(str(b.get('password',''))[:1024], u['password']))
        if not valid:
            log(c, {'id':'anonymous'}, 'login_failed', target)
            return JSONResponse({'detail':'Invalid credentials'}, status_code=401)
        return session_response(c, u)
@app.post('/api/logout')
def logout(request: Request):
    with engine.begin() as c:
        identity(request,c)
        c.execute(delete(sessions).where(sessions.c.token==digest(session_token(request))))
    r=JSONResponse({'ok':True})
    if 'x-mini-session' not in request.headers: r.delete_cookie('akif_session')
    return r
@app.get('/api/me')
def me(request: Request):
    with engine.connect() as c:
        u, csrf=identity(request,c)
        return {'id':u['id'],'name':u['name'],'role':u['role'],'employee_id':u['employee_id'],'csrf':csrf,'demo':not PRODUCTION,'telegram_configured':bool(os.environ.get('TELEGRAM_BOT_TOKEN'))}

@app.get('/api/data')
def data(request: Request):
    with engine.connect() as c:
        u,_=identity(request,c); ids=allowed_ids(c,u)
        es=[dict(x) for x in c.execute(select(employees).where(employees.c.id.in_(ids))).mappings()]
        if u['role']=='owner':
            linked = set(c.execute(select(users.c.employee_id).where(
                users.c.role=='employee', users.c.telegram_id.is_not(None))).scalars())
            for e in es: e['telegram_linked'] = e['id'] in linked
        for e in es:
            e['phone']=decrypt(e['phone']) if e['phone'] else ''
            e['details']=json.loads(decrypt(e['details'])) if e['details'] else {}
            if u['role'] not in FINANCE and u['role']!='employee': e.pop('base'); e.pop('details')
        if u['role']=='owner':
            automatic=set(eligible(c,es).values())
            for e in es: e['phone_link_ready']=e['id'] in automatic
        rs=[]
        for r in c.execute(select(records).order_by(records.c.date.desc())).mappings():
            if r['employee_id'] and r['employee_id'] not in ids: continue
            if not r['employee_id'] and u['role'] in ('employee','manager') and r['kind']!='announcements': continue
            if u['role']=='employee' and r['kind'] in ('recruitment','quality','reports'): continue
            item=dict(r); item['data']=json.loads(item['data']); rs.append(item)
        ps=[]
        if u['role'] in FINANCE or u['role']=='employee':
            ps=[dict(p) for p in c.execute(select(payroll).where(payroll.c.employee_id.in_(ids))).mappings()]
            for p in ps: p['data']=json.loads(p['data'])
        psids=[p['id'] for p in ps]
        visible_departments = select(departments)
        if u['role']=='employee':
            visible_departments = visible_departments.where(departments.c.id.in_([e['department_id'] for e in es]))
        return {'employees':es,'departments':[dict(d) for d in c.execute(visible_departments).mappings()], 'records':rs,'payroll':ps,
                'payments':[dict(p) for p in c.execute(select(payments).where(payments.c.payroll_id.in_(psids))).mappings()],
                'attendance':[dict(a) for a in c.execute(select(attendance).where(attendance.c.employee_id.in_(ids))).mappings()],
                'notifications':[dict(n) for n in c.execute(select(notifications).where(notifications.c.user_id==u['id']).order_by(notifications.c.created_at.desc()).limit(50)).mappings()]}

@app.post('/api/departments')
async def department_save(request: Request):
    b=await request.json(); name=str(b.get('name','')).strip(); fail(not name or len(name)>120,'Department name required')
    with engine.begin() as c:
        u,_=identity(request,c); require(u,ADMIN)
        key=b.get('id') or uid()
        if b.get('id'): row(c,departments,key); c.execute(update(departments).where(departments.c.id==key).values(name=name,active=int(bool(b.get('active',True)))))
        else: c.execute(departments.insert().values(id=key,name=name,active=1))
        log(c,u,'department_saved',key)
    return {'id':key}

@app.post('/api/employees')
async def employee_save(request: Request):
    b=await request.json()
    fail(not str(b.get('name','')).strip() or not b.get('position'),'Name and position required')
    fail(b.get('status') not in ('active','probation','leave','sick','suspended','resigned','terminated'),'Invalid status')
    fail(b.get('method') not in ('monthly','hourly','daily','shift','commission','hybrid'),'Invalid salary method')
    with engine.begin() as c:
        u,_=identity(request,c); require(u,ADMIN)
        row(c,departments,b['department_id'])
        key=b.get('id') or uid()
        old=row(c,employees,key) if b.get('id') else None
        if not old or old['start_date'] or b.get('start_date') != '':
            datetime.strptime(b.get('start_date') or '', '%Y-%m-%d')
        if old and u['role']!='owner':
            base=old['base']
        else: base=money(b.get('base',0))
        details=b.get('details',{})
        values=dict(name=str(b['name'])[:200],position=str(b['position'])[:120],phone=encrypt(str(b.get('phone',''))),department_id=b['department_id'],start_date=b['start_date'],status=b['status'],method=b['method'],base=base,details=encrypt(dump(details)))
        # A phone edit by a non-owner must not become a salary login credential.
        previous = decrypt(old['phone']) if old and old['phone'] else ''
        if u['role']!='owner' and normalize(previous)!=normalize(b.get('phone','')):
            require_manual(c, key)
        if old and (old['name']!=values['name'] or normalize(previous)!=normalize(b.get('phone',''))
                    or values['status'] not in invites.ACTIVE):
            invites.cancel(c,key)
        if old: c.execute(update(employees).where(employees.c.id==key).values(**values))
        else: c.execute(employees.insert().values(id=key,**values))
        log(c,u,'employee_saved',key)
    return {'id':key}

@app.post('/api/attendance/{action}')
def attendance_action(action: str, request: Request):
    fail(action not in ('in','out'),'Invalid action')
    with engine.begin() as c:
        u,_=identity(request,c); fail(not u['employee_id'],'Link an employee profile first')
        scope(c,u,u['employee_id'])
        c.execute(select(employees.c.id).where(employees.c.id==u['employee_id']).with_for_update()).first()
        open_row=c.execute(select(attendance).where(attendance.c.employee_id==u['employee_id'],attendance.c.check_out.is_(None))).mappings().first()
        if action=='in':
            fail(bool(open_row),'Already checked in',409)
            c.execute(attendance.insert().values(id=uid(),employee_id=u['employee_id'],day=today(),check_in=now()))
        else:
            fail(not open_row,'No open attendance record',409)
            changed=c.execute(update(attendance).where(attendance.c.id==open_row['id'],attendance.c.check_out.is_(None)).values(check_out=now()))
            fail(changed.rowcount!=1,'Attendance already closed',409)
        log(c,u,'attendance_'+action,u['employee_id'])
    return {'ok':True}

@app.post('/api/records/{kind}')
async def record_save(kind: str, request: Request):
    fail(kind not in KINDS,'Unknown module',404)
    b=await request.json(); title=str(b.get('title','')).strip(); fail(not title or len(title)>300,'Title required')
    datetime.strptime(b['date'],'%Y-%m-%d'); details=b.get('data',{}); fail(not isinstance(details,dict),'Invalid details')
    with engine.begin() as c:
        u,_=identity(request,c)
        if kind=='requests': employee_id=u['employee_id'] if u['role']=='employee' else b.get('employee_id')
        else:
            require(u,MANAGEMENT if kind in ('tasks','kpi','quality','shifts') else ADMIN)
            employee_id=b.get('employee_id')
        fail(not employee_id and kind not in ('recruitment','announcements','reports'),'Employee required')
        if employee_id: scope(c,u,employee_id)
        if kind=='shifts':
            c.execute(select(employees.c.id).where(employees.c.id==employee_id).with_for_update()).first()
            start=datetime.fromisoformat(details['start']); end=datetime.fromisoformat(details['end'])
            fail(not start.tzinfo or not end.tzinfo or end<=start,'Valid timezone-aware shift start and end required')
            for old in c.execute(select(records).where(records.c.kind=='shifts',records.c.employee_id==employee_id,records.c.status!='cancelled')).mappings():
                d=json.loads(old['data']); fail(start<datetime.fromisoformat(d['end']) and end>datetime.fromisoformat(d['start']),'Shift overlaps an existing shift',409)
        if kind=='kpi':
            fail(float(details.get('target',0))<=0 or float(details.get('actual',0))<0,'KPI target must be positive')
        if kind=='requests': fail(details.get('type') not in ('leave','sick','unpaid','advance','shift','attendance','certificate','resignation','equipment','complaint','other'),'Invalid request type')
        key=uid(); status='pending' if kind in ('requests','quality','kpi') else 'new'
        c.execute(records.insert().values(id=key,kind=kind,employee_id=employee_id,title=title,status=status,date=b['date'],data=dump(details),created_by=u['id'],created_at=now(),version=1))
        log(c,u,'record_created',key,{'kind':kind})
    return {'id':key}

@app.post('/api/records/{key}/transition')
async def record_transition(key: str, request: Request):
    b=await request.json(); status=b.get('status')
    transitions={'requests':{'pending':['review'],'review':['approved','rejected'],'approved':['completed']},'tasks':{'new':['progress'],'progress':['review'],'review':['completed','progress']},'recruitment':{'new':['screening','rejected'],'screening':['interview','rejected'],'interview':['assessment','rejected'],'assessment':['offer','rejected'],'offer':['hired','rejected']},'shifts':{'new':['cancelled']},'documents':{'new':['archived']},'announcements':{'new':['archived']},'kpi':{'pending':['approved','rejected']},'quality':{'pending':['approved','rejected']}}
    with engine.begin() as c:
        u,_=identity(request,c); r=row(c,records,key)
        if r['employee_id']: scope(c,u,r['employee_id'])
        employee_task=u['role']=='employee' and r['kind']=='tasks' and status in ('progress','review')
        if not employee_task: require(u,MANAGEMENT)
        if r['kind'] in ('requests','kpi','quality') and status=='approved': fail(r['created_by']==u['id'] and u['role']!='owner','Self approval prohibited',403)
        fail(status not in transitions.get(r['kind'],{}).get(r['status'],[]),'Invalid workflow transition',409)
        changed=c.execute(update(records).where(records.c.id==key,records.c.version==r['version']).values(status=status,version=r['version']+1))
        fail(changed.rowcount!=1,'Record changed; reload',409)
        log(c,u,'record_'+status,key,{'reason':str(b.get('reason',''))[:1000]})
        if r['employee_id']: notify(c,r['employee_id'],r['title']+': '+status,key+status)
    return {'ok':True}

@app.post('/api/payroll')
async def payroll_create(request: Request):
    b=await request.json(); datetime.strptime(b['period'],'%Y-%m')
    with engine.begin() as c:
        u,_=identity(request,c); require(u,('owner','accountant'))
        e=row(c,employees,b['employee_id']); fail(e['status'] in ('resigned','terminated','suspended'),'Employee is inactive')
        config=c.execute(select(settings.c.value).where(settings.c.key=='payroll_policy')).scalar()
        fail(PRODUCTION and not config,'Configure and verify payroll policy before production calculation',409)
        policy=json.loads(config) if config else {'version':1,'tax_bps':0,'verified':False}
        fail(PRODUCTION and not policy.get('verified'),'Payroll policy must be verified',409)
        amounts={k:money(b.get(k,0)) for k in ('commission_base','bonus','allowance','deductions')}
        result=calculate(e['base'],e['method'],float(b.get('units',1)),commission_bps=int(b.get('commission_bps',0)),tax_bps=int(policy['tax_bps']),**amounts)
        result.update(policy=policy,method=e['method'],units=float(b.get('units',1)),inputs=amounts,commission_bps=int(b.get('commission_bps',0)),evidence=str(b.get('evidence','')))
        fail(not result['evidence'].strip(),'Source evidence or calculation note required')
        key=uid(); c.execute(payroll.insert().values(id=key,employee_id=e['id'],period=b['period'],status='draft',net=result['net'],data=dump(result),created_by=u['id'],version=1))
        log(c,u,'payroll_calculated',key,{'policy_version':policy['version']})
    return {'id':key}

@app.post('/api/payroll/{key}/{action}')
async def payroll_action(key: str, action: str, request: Request):
    b=await request.json()
    with engine.begin() as c:
        u,_=identity(request,c); p=dict(c.execute(select(payroll).where(payroll.c.id==key).with_for_update()).mappings().first() or {})
        fail(not p,'Payroll not found',404)
        if action=='approve':
            require(u,('owner','director')); fail(p['status']!='review','Payroll must be reviewed first',409)
            fail(p['created_by']==u['id'] and u['role']!='owner','Self approval prohibited',403)
            c.execute(update(payroll).where(payroll.c.id==key).values(status='approved',approved_by=u['id']))
        elif action=='review':
            require(u,('owner','accountant')); fail(p['status']!='draft','Not a draft',409)
            c.execute(update(payroll).where(payroll.c.id==key).values(status='review'))
        elif action=='pay':
            require(u,('owner','accountant')); fail(p['status']!='approved','Payment requires approved, unlocked payroll',409)
            amount=money(b.get('amount',0)); paid=c.execute(select(func.coalesce(func.sum(payments.c.amount),0)).where(payments.c.payroll_id==key)).scalar()
            fail(amount<=0 or paid+amount>p['net'],'Payment exceeds outstanding salary or is zero',409)
            reference=str(b.get('reference','')).strip(); fail(not reference,'Confirmed payment reference required')
            c.execute(payments.insert().values(id=uid(),payroll_id=key,amount=amount,reference=reference,date=today(),created_by=u['id']))
            notify(c,p['employee_id'],'Ish haqi to‘lovi qayd etildi. Shaxsiy hisobingizni tekshiring.',reference)
        elif action=='lock':
            require(u,('owner','accountant')); fail(p['status']!='approved','Only approved payroll can be locked',409)
            paid=c.execute(select(func.coalesce(func.sum(payments.c.amount),0)).where(payments.c.payroll_id==key)).scalar()
            fail(paid!=p['net'],'Outstanding salary remains',409)
            c.execute(update(payroll).where(payroll.c.id==key).values(status='locked'))
        elif action=='reopen':
            require(u,('owner',)); fail(p['status']!='locked' or not str(b.get('reason','')).strip(),'Locked period and reason required')
            c.execute(update(payroll).where(payroll.c.id==key).values(status='approved'))
        else: raise HTTPException(404,'Unknown action')
        log(c,u,'payroll_'+action,key,{'reason':str(b.get('reason',''))[:1000]})
    return {'ok':True}

@app.get('/api/audit')
def audit_list(request: Request):
    with engine.connect() as c:
        u,_=identity(request,c); require(u,('owner',))
        return [dict(r) for r in c.execute(select(audit).order_by(audit.c.at.desc()).limit(200)).mappings()]

@app.get('/api/users')
def user_list(request: Request):
    with engine.connect() as c:
        u,_=identity(request,c); require(u,('owner',))
        return [dict(r) for r in c.execute(select(users.c.id,users.c.name,users.c.email,users.c.role,users.c.active,users.c.employee_id,users.c.department_id)).mappings()]
@app.post('/api/users')
async def user_save(request: Request):
    b=await request.json()
    with engine.begin() as c:
        u,_=identity(request,c); require(u,('owner',)); role=b.get('role')
        fail(role not in ('owner','director','hr','accountant','manager','employee'),'Invalid role')
        if b.get('employee_id'): row(c,employees,b['employee_id'])
        fail(role=='employee' and not b.get('employee_id'),'Employee profile required')
        fail(role=='manager' and not b.get('department_id'),'Manager department required')
        key=b.get('id') or uid(); values=dict(name=str(b['name'])[:120],email=str(b['email']).lower(),role=role,employee_id=b.get('employee_id') or None,department_id=b.get('department_id') or None,active=int(bool(b.get('active',True))))
        if b.get('password'): values['password']=password_hash(b['password'])
        fail(not b.get('id') and 'password' not in values,'Password required')
        fail(key==u['id'] and (role!='owner' or not values['active']),'Cannot revoke your own owner access')
        if b.get('id'):
            old=row(c,users,key)
            if old['employee_id']!=values['employee_id'] or old['role']!=role or not values['active']:
                if old['employee_id'] and old['role']=='employee':
                    require_manual(c, old['employee_id'])
                    invites.cancel(c,old['employee_id'])
                values['telegram_id']=None
                c.execute(delete(links).where(links.c.user_id==key))
            c.execute(update(users).where(users.c.id==key).values(**values)); c.execute(delete(sessions).where(sessions.c.user_id==key))
        else: c.execute(users.insert().values(id=key,**values))
        log(c,u,'user_saved',key)
    return {'id':key}

@app.post('/api/settings/payroll')
async def policy_save(request: Request):
    b=await request.json(); rate=int(b.get('tax_bps',0)); fail(not 0<=rate<=10000,'Invalid tax basis points')
    fail(not str(b.get('verification_note','')).strip(),'Verification note required')
    with engine.begin() as c:
        u,_=identity(request,c); require(u,('owner',))
        previous=c.execute(select(settings.c.value).where(settings.c.key=='payroll_policy')).scalar()
        policy=dict(tax_bps=rate,verified=bool(b.get('verified')),verification_note=b['verification_note'],version=json.loads(previous)['version']+1 if previous else 1,verified_by=u['id'])
        if previous: c.execute(update(settings).where(settings.c.key=='payroll_policy').values(value=dump(policy)))
        else: c.execute(settings.insert().values(key='payroll_policy',value=dump(policy)))
        log(c,u,'payroll_policy_updated','payroll_policy',policy)
    return {'ok':True}

@app.post('/api/telegram/link')
async def telegram_link(request: Request):
    with engine.begin() as c:
        u,_=identity(request,c)
        fail(u['telegram_id'] is not None,'Already linked',409)
        token=secrets.token_urlsafe(24); c.execute(delete(links).where(links.c.user_id==u['id']))
        c.execute(links.insert().values(hash=digest(token),user_id=u['id'],expires=int(time.time())+600))
        log(c,u,'telegram_link_created',u['id'])
    return {'code':token,'expires_in':600}
@app.post('/api/telegram/login')
async def telegram_login(request: Request):
    b=await request.json(); token=os.environ.get('TELEGRAM_BOT_TOKEN'); fail(not token,'Telegram is not configured',503)
    tg=validate_telegram(b.get('init_data',''),token)
    with engine.begin() as c:
        u=c.execute(select(users).where(users.c.telegram_id==str(tg['id']),users.c.active==1)).mappings().first()
        fail(not u,'Link your Telegram account in settings first',403)
        fail(u['role']!='employee','Use the administration login with email and password',403)
        employee = row(c,employees,u['employee_id'])
        fail(employee['status'] in ('suspended','resigned','terminated'),'Employee access revoked',403)
        return session_response(c,u,mini=True)

@app.post('/api/documents/{key}/upload')
async def document_upload(key: str, request: Request):
    b=await request.json(); body=base64.b64decode(b.get('body',''),validate=True)
    fail(len(body)>5*1024*1024 or not body,'File must be between 1 byte and 5 MB')
    fail(b.get('mime') not in ('application/pdf','image/jpeg','image/png','text/plain'),'PDF, PNG, JPEG or text required')
    with engine.begin() as c:
        u,_=identity(request,c); require(u,ADMIN); r=row(c,records,key); fail(r['kind']!='documents','Not a document')
        if r['employee_id']: scope(c,u,r['employee_id'])
        fid=uid(); c.execute(files.insert().values(id=fid,record_id=key,name=Path(str(b['name'])).name[:200],mime=b['mime'],body=encrypt(base64.b64encode(body).decode())))
        log(c,u,'document_uploaded',key)
    return {'id':fid}
@app.get('/api/documents/{key}/files')
def document_files(key: str, request: Request):
    with engine.connect() as c:
        u,_=identity(request,c); r=row(c,records,key); fail(not r['employee_id'] and u['role'] in ('employee','manager'),'Permission denied',403)
        if r['employee_id']: scope(c,u,r['employee_id'])
        return [dict(r) for r in c.execute(select(files.c.id,files.c.name).where(files.c.record_id==key)).mappings()]
@app.get('/api/files/{key}')
def file_download(key: str, request: Request):
    with engine.begin() as c:
        u,_=identity(request,c); f=row(c,files,key); r=row(c,records,f['record_id'])
        fail(not r['employee_id'] and u['role'] in ('employee','manager'),'Permission denied',403)
        if r['employee_id']: scope(c,u,r['employee_id'])
        log(c,u,'document_downloaded',key)
        return Response(base64.b64decode(decrypt(f['body'])),media_type=f['mime'],headers={'Content-Disposition':'attachment; filename="document"'})


@app.post('/api/telegram/webhook')
async def telegram_webhook(request: Request):
    expected=os.environ.get('TELEGRAM_WEBHOOK_SECRET','')
    provided=request.headers.get('x-telegram-bot-api-secret-token','')
    if not expected or not hmac.compare_digest(provided,expected):
        raise HTTPException(403,'Invalid webhook authentication')
    url=os.environ.get('PUBLIC_URL','').rstrip('/')
    if not url.startswith('https://'):
        raise HTTPException(503,'Telegram public URL not configured')
    from .bot import handle_update
    event=await request.json()
    if not isinstance(event,dict):
        raise HTTPException(422,'Invalid Telegram update')
    # Telegram executes this Bot API method directly from the authenticated webhook response.
    # No unsolicited employee messages are queued by command handling.
    reply=handle_update(event,url)
    return reply or {'ok':True}


@app.post('/api/initial-roster')
async def initial_roster(request: Request):
    from .roster import Roster
    from pydantic import ValidationError
    body = await request.json()
    with engine.begin() as c:
        u, _ = identity(request, c)
        require(u, ('owner',))
        try:
            batch = Roster.model_validate(body)
        except ValidationError:
            raise HTTPException(422, 'Invalid roster fields')
        if c.dialect.name == 'postgresql':
            c.execute(text('LOCK TABLE employees IN SHARE ROW EXCLUSIVE MODE'))
        fail(c.execute(select(employees.c.id).limit(1)).first() is not None,
             'Initial roster requires an empty employee directory', 409)
        deps = {d.name: d.id for d in c.execute(select(departments))}
        seen = set()
        for item in batch.rows:
            name = ' '.join(item.name.casefold().split())
            fail(name in seen or item.earned - item.advance != item.balance,
                 'Duplicate name or inconsistent balance')
            seen.add(name)
            if item.department not in deps:
                deps[item.department] = uid()
                c.execute(departments.insert().values(id=deps[item.department], name=item.department))
            employee_id = uid()
            c.execute(employees.insert().values(
                id=employee_id, name=item.name, department_id=deps[item.department],
                position=item.position, phone=encrypt(item.phone), start_date='',
                status='active', base=0, method='commission' if item.doctor else 'monthly',
                details=encrypt('{}')))
            data = item.model_dump(exclude={'name','position','phone','department'})
            if item.doctor is not None:
                fail(set(item.doctor) != {'receipts','share','duty','inpatient','bonus','expenses'}
                     or any(abs(v)>10**14 for v in item.doctor.values()), 'Invalid doctor details')
                data.update(commission=item.doctor['share'] + item.doctor['inpatient'],
                            allowance=item.doctor['duty'], bonus=item.doctor['bonus'])
            data['basic'] = item.earned - sum(data.get(k,0) for k in ('commission','allowance','bonus'))
            c.execute(payroll.insert().values(
                id=uid(), employee_id=employee_id, period=batch.period, status='imported',
                net=item.earned, data=dump(data), created_by=u['id']))
        log(c, u, 'initial_roster', batch.period, {'count':len(seen)})
        return {'count':len(seen)}


@app.post('/api/telegram/employees/{employee_id}/{action}')
async def pair_employee(employee_id: str, action: str, request: Request):
    body = await request.json()
    with engine.begin() as c:
        owner, _ = identity(request, c)
        require(owner, ('owner',))
        if action in ('code','replace'):
            fail(employee_id in roster_matches(c).values(), 'Use Telegram Share Contact for this employee', 409)
        employee = c.execute(select(employees).where(
            employees.c.id == employee_id).with_for_update()).mappings().first()
        fail(not employee, 'Employee not found', 404)
        accounts = c.execute(select(users).where(users.c.employee_id == employee_id,
            users.c.role == 'employee').with_for_update()).mappings().all()
        fail(len(accounts)>1, 'Review duplicate employee accounts first', 409)
        account = accounts[0] if accounts else None
        if action == 'unlink':
            fail(not account or not account['telegram_id'], 'No linked account', 409)
            key = account['id']
            require_manual(c, employee_id)
            invites.cancel(c,employee_id)
            c.execute(update(users).where(users.c.id==key).values(telegram_id=None))
            c.execute(delete(telegram_pairings).where(
                telegram_pairings.c.telegram_id==account['telegram_id']))
        elif action in ('code','replace'):
            fail(employee['status'] not in invites.ACTIVE, 'Inactive employee', 403)
            fail(account and (not account['active'] or account['telegram_id']),
                 'Account disabled or already linked', 409)
            log(c,owner,'employee_invite_'+action,employee_id)
            return invites.issue(c,employee_id,replace=action=='replace')
        else:
            raise HTTPException(404, 'Unknown action')
        c.execute(delete(links).where(links.c.user_id==key))
        c.execute(delete(sessions).where(sessions.c.user_id==key))
        log(c, owner, 'employee_telegram_'+action, employee_id)
    return {'ok':True}


@app.post('/api/telegram/invitations')
async def invitations(request: Request):
    body = await request.json()
    with engine.begin() as c:
        owner, _ = identity(request, c)
        require(owner, ('owner',))
        automatic = set(roster_matches(c).values())
        accounts = c.execute(select(users).where(users.c.role=='employee')).mappings().all()
        blocked = {a['employee_id'] for a in accounts if not a['active'] or a['telegram_id']}
        seen = set()
        for a in accounts:
            if a['employee_id'] in seen:
                blocked.add(a['employee_id'])
            seen.add(a['employee_id'])
        cards = []
        for e in c.execute(select(employees).where(employees.c.status.in_(invites.ACTIVE))
                           .order_by(employees.c.name)).mappings():
            if e['id'] in automatic or e['id'] in blocked:
                continue
            cards.append(dict(id=e['id'],name=e['name'],position=e['position'],
                              **invites.issue(c,e['id'])))
        printing = body.get('print') is True
        log(c,owner,'invites_print' if printing else 'invites_prepare','telegram',{'count':len(cards)})
        return {'count':len(cards),'cards':cards if printing else []}
