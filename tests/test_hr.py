import os, tempfile, json, hashlib, hmac, time
from urllib.parse import urlencode
os.environ['DATABASE_URL']=os.environ.get('TEST_DATABASE_URL','sqlite:///'+tempfile.mkdtemp()+'/test.db')
os.environ['APP_ENV']='demo'
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from app.main import app
from app.db import engine, employees, attendance, users, payroll, records
from app.seed import seed
from app.domain import calculate, money
from app.security import validate_telegram, digest
from app.bot import consume_link
import pytest
seed()

def client(role='owner'):
    c=TestClient(app)
    assert c.post('/api/login',json={'email':role+'@demo.akif.local','password':'AkifDemo2026!'}).status_code==200
    c.headers['x-csrf-token']=c.get('/api/me').json()['csrf']
    return c

def test_money_and_payroll_models():
    assert money('1.005')==101
    assert calculate(10000,'hourly',7.5)['net']==75000
    assert calculate(10000,'monthly',0)['net']==10000
    assert calculate(10000,'hybrid',1,commission_base=100000,commission_bps=1250,bonus=1000,tax_bps=1000,deductions=1000)['net']==20150
    with pytest.raises(ValueError): calculate(100,'monthly',1,deductions=101)
    with pytest.raises(ValueError): money('NaN')

def test_auth_csrf_and_salary_isolation():
    anon=TestClient(app); assert anon.get('/api/data').status_code==401
    emp=client('employee'); data=emp.get('/api/data').json()
    assert len(data['employees'])==1
    assert all(p['employee_id']=='emp-0' for p in data['payroll'])
    assert emp.get('/api/audit').status_code==403
    assert emp.post('/api/payroll',json={'period':'2027-01','employee_id':'emp-1'}).status_code==403
    own=client(); own.headers.pop('x-csrf-token')
    assert own.post('/api/departments',json={'name':'Untrusted'}).status_code==403
    hr=client('hr'); assert hr.get('/api/data').json()['payroll']==[]
    manager=client('manager'); data=manager.get('/api/data').json()
    assert all(e['department_id']=='dep-0' for e in data['employees'])
    assert all('base' not in e for e in data['employees'])

def test_payroll_approval_partial_payment_and_lock():
    c=client(); payload={'employee_id':'emp-0','period':'2027-02','units':1,'evidence':'Verified source reference'}
    created=c.post('/api/payroll',json=payload); assert created.status_code==200,created.text
    key=created.json()['id']
    assert c.post('/api/payroll',json=payload).status_code==409
    assert c.post(f'/api/payroll/{key}/pay',json={'amount':1,'reference':'early'}).status_code==409
    assert c.post(f'/api/payroll/{key}/review',json={}).status_code==200
    accountant=client('accountant')
    assert accountant.post(f'/api/payroll/{key}/approve',json={}).status_code==403
    assert c.post(f'/api/payroll/{key}/approve',json={}).status_code==200
    assert c.post(f'/api/payroll/{key}/pay',json={'amount':1000000,'reference':'confirmed-1'}).status_code==200
    assert c.post(f'/api/payroll/{key}/pay',json={'amount':1000000,'reference':'confirmed-1'}).status_code==409
    assert c.post(f'/api/payroll/{key}/lock',json={}).status_code==409
    assert c.post(f'/api/payroll/{key}/pay',json={'amount':20000000,'reference':'overpay'}).status_code==409
    assert c.post(f'/api/payroll/{key}/pay',json={'amount':17000000,'reference':'confirmed-2'}).status_code==200
    assert c.post(f'/api/payroll/{key}/lock',json={}).status_code==200
    assert c.post(f'/api/payroll/{key}/pay',json={'amount':1,'reference':'locked'}).status_code==409
    assert c.post(f'/api/payroll/{key}/reopen',json={}).status_code==422
    assert c.post(f'/api/payroll/{key}/reopen',json={'reason':'Authorized reconciliation'}).status_code==200

def test_requests_and_workflow():
    c=client('employee')
    r=c.post('/api/records/requests',json={'title':'Leave request','date':'2027-02-01','employee_id':'emp-1','data':{'type':'leave'}})
    assert r.status_code==200,r.text
    key=r.json()['id']
    with engine.connect() as con: assert con.execute(select(records.c.employee_id).where(records.c.id==key)).scalar()=='emp-0'
    assert c.post(f'/api/records/{key}/transition',json={'status':'approved'}).status_code==403
    owner=client(); assert owner.post(f'/api/records/{key}/transition',json={'status':'approved'}).status_code==409
    assert owner.post(f'/api/records/{key}/transition',json={'status':'review'}).status_code==200
    assert owner.post(f'/api/records/{key}/transition',json={'status':'approved'}).status_code==200
    assert owner.post(f'/api/records/{key}/transition',json={'status':'rejected'}).status_code==409

def test_attendance_duplicate_and_overnight():
    c=client('employee')
    assert c.post('/api/attendance/in',json={}).status_code==409
    with engine.begin() as con: con.execute(update(attendance).where(attendance.c.employee_id=='emp-0').values(day='2020-01-01',check_in='2020-01-01T18:00:00+00:00'))
    assert c.post('/api/attendance/out',json={}).status_code==200
    assert c.post('/api/attendance/out',json={}).status_code==409
    assert c.post('/api/attendance/in',json={}).status_code==200
    assert c.post('/api/attendance/in',json={}).status_code==409

def test_shift_conflicts():
    c=client(); b={'title':'Night shift','date':'2027-03-01','employee_id':'emp-0','data':{'start':'2027-03-01T20:00:00+05:00','end':'2027-03-02T08:00:00+05:00'}}
    assert c.post('/api/records/shifts',json=b).status_code==200
    b['data']['start']='2027-03-02T07:00:00+05:00'
    assert c.post('/api/records/shifts',json=b).status_code==409

def test_telegram_validation_and_one_time_link():
    token='test-token'; values={'auth_date':str(int(time.time())),'user':json.dumps({'id':12345})}
    secret=hmac.new(b'WebAppData',token.encode(),hashlib.sha256).digest()
    values['hash']=hmac.new(secret,'\n'.join(f'{k}={v}' for k,v in sorted(values.items())).encode(),hashlib.sha256).hexdigest()
    assert validate_telegram(urlencode(values),token)['id']==12345
    with pytest.raises(ValueError): validate_telegram(urlencode(values),'wrong-token')
    with pytest.raises(ValueError): validate_telegram(urlencode(values),token,now=int(time.time())+400)
    c=client('employee'); code=c.post('/api/telegram/link',json={}).json()['code']
    assert consume_link(code,12345)
    assert not consume_link(code,12345)

def test_revocation():
    c=client('employee')
    with engine.begin() as con: con.execute(update(employees).where(employees.c.id=='emp-0').values(status='suspended'))
    assert c.get('/api/data').status_code==403
    with engine.begin() as con: con.execute(update(employees).where(employees.c.id=='emp-0').values(status='active'))

def test_document_access():
    import base64
    c=client(); r=c.post('/api/records/documents',json={'title':'Contract','date':'2027-01-01','employee_id':'emp-1','data':{}})
    key=r.json()['id']; uploaded=c.post(f'/api/documents/{key}/upload',json={'name':'contract.txt','mime':'text/plain','body':base64.b64encode(b'Private document').decode()})
    assert uploaded.status_code==200
    fid=uploaded.json()['id']; assert c.get('/api/files/'+fid).content==b'Private document'
    emp=client('employee'); assert emp.get('/api/files/'+fid).status_code==403
    assert emp.get(f'/api/documents/{key}/files').status_code==403

def test_encrypted_backup_restore(tmp_path):
    from sqlalchemy import create_engine, func
    from app.backup import backup, restore
    from app.db import meta
    target=create_engine('sqlite:///'+str(tmp_path/'restore.db')); meta.create_all(target)
    path=tmp_path/'snapshot.enc'; backup(engine,path)
    assert b'Dilshod' not in path.read_bytes()
    restore(target,path)
    with target.connect() as c: assert c.execute(select(func.count()).select_from(employees)).scalar()==8
    with pytest.raises(ValueError): restore(target,path)

def test_scheduler_deduplication():
    from app.jobs import run
    from app.db import notifications
    from sqlalchemy import func
    run()
    with engine.connect() as c: before=c.execute(select(func.count()).select_from(notifications)).scalar()
    run()
    with engine.connect() as c: assert c.execute(select(func.count()).select_from(notifications)).scalar()==before

def test_employee_persistence_and_encryption():
    c=client(); payload={'name':'Fictional test employee','position':'Test','department_id':'dep-0','start_date':'2027-01-01','status':'active','method':'monthly','base':'1000000.01','phone':'+998000000000'}
    result=c.post('/api/employees',json=payload); assert result.status_code==200,result.text
    eid=result.json()['id']
    with engine.connect() as con:
        e=con.execute(select(employees).where(employees.c.id==eid)).mappings().one()
        assert e['base']==100000001; assert '+998' not in e['phone']
    second=client(); assert any(e['id']==eid for e in second.get('/api/data').json()['employees'])

def test_bot_command_catalog():
    from app.bot import command_list
    uz=command_list(); ru=command_list('ru')
    assert len(uz)==16
    assert [x['command'] for x in uz]==[x['command'] for x in ru]
    assert len({x['command'] for x in uz})==16
    assert all(1<=len(x['description'])<=256 for x in uz+ru)
    assert {'start','help','checkin','checkout','salary','schedule','language'} <= {x['command'] for x in uz}

def test_bot_welcome_language_groups_and_help():
    from app.bot import handle_update
    def event(i,text,kind='private'):
        return {'update_id':900000+i,'message':{'from':{'id':998811,'language_code':'ru'},'chat':{'id':998811,'type':kind},'text':text}}
    result=handle_update(event(1,'/start'),'https://example.test')
    assert 'xush kelibsiz' in result['text'] # Uzbek is default, even for a Russian Telegram client.
    assert result['reply_markup']['keyboard'][0][0]['request_contact']
    result=handle_update(event(2,'/help'),'https://example.test')
    assert '/salary' in result['text'] and '/checkin' in result['text']
    assert handle_update(event(3,'/salary','group'),'https://example.test') is None
    result=handle_update(event(4,'/ru'),'https://example.test')
    assert 'Добро пожаловать' in result['text']
    assert handle_update(event(4,'/ru'),'https://example.test') is None
    result=handle_update(event(5,'/start invalid-code'),'https://example.test')
    assert 'Код привязки' in result['text']

def test_bot_linked_privacy_revocation_and_attendance():
    from app.bot import handle_update
    from app.security import password_hash
    from sqlalchemy import delete, func
    user_id='bot-test-employee'; tg=998822
    with engine.begin() as c:
        c.execute(users.insert().values(id=user_id,email='bot-test@example.invalid',name='Bot test',password=password_hash('FictionalTest123!'),role='employee',employee_id='emp-7',telegram_id=str(tg),active=1))
    def event(i,command):
        return {'update_id':910000+i,'message':{'from':{'id':tg},'chat':{'id':tg,'type':'private'},'text':command}}
    try:
        salary=handle_update(event(1,'/salary'),'https://example.test')
        assert '6500000' not in salary['text']
        assert salary['reply_markup']['inline_keyboard'][0][0]['web_app']['url']=='https://example.test/mini?view=payroll'
        for i,cmd in enumerate(('/start','/menu','/ru','/uz'),20):
            menu=handle_update(event(i,cmd),'https://example.test')['reply_markup']
            assert 'keyboard' not in menu
            urls=[b['web_app']['url'] for row in menu['inline_keyboard'] for b in row]
            assert len(set(urls))==10
            assert 'https://example.test/mini?view=payroll' in urls
        first=handle_update(event(2,'/checkin'),'https://example.test')
        assert 'kelishingiz qayd etildi' in first['text']
        assert handle_update(event(2,'/checkin'),'https://example.test') is None
        assert 'allaqachon' in handle_update(event(3,'/checkin'),'https://example.test')['text']
        assert 'ketishingiz qayd etildi' in handle_update(event(4,'/checkout'),'https://example.test')['text']
        assert 'Ochiq davomat' in handle_update(event(5,'/checkout'),'https://example.test')['text']
        with engine.begin() as c:
            c.execute(update(employees).where(employees.c.id=='emp-7').values(status='suspended'))
        assert 'bog‘lanmagan' in handle_update(event(6,'/salary'),'https://example.test')['text']
    finally:
        with engine.begin() as c:
            c.execute(update(employees).where(employees.c.id=='emp-7').values(status='active'))
            c.execute(delete(users).where(users.c.id==user_id))

def test_webhook_authentication_and_replay(monkeypatch):
    monkeypatch.setenv('TELEGRAM_WEBHOOK_SECRET','unit-test-secret')
    monkeypatch.setenv('PUBLIC_URL','https://example.test')
    c=TestClient(app)
    event={'update_id':920001,'message':{'from':{'id':998833},'chat':{'id':998833,'type':'private'},'text':'/help'}}
    assert c.post('/api/telegram/webhook',json=event).status_code==403
    headers={'x-telegram-bot-api-secret-token':'unit-test-secret'}
    first=c.post('/api/telegram/webhook',json=event,headers=headers)
    assert first.status_code==200 and first.json()['method']=='sendMessage'
    second=c.post('/api/telegram/webhook',json=event,headers=headers)
    assert second.status_code==200 and second.json()=={'ok':True}

@pytest.mark.parametrize('stored_totp', [None, 'legacy-encrypted-secret'])
def test_production_admin_password_login(monkeypatch, stored_totp):
    import app.main as main
    from app.security import password_hash
    monkeypatch.setattr(main, 'PRODUCTION', True)
    email='password-only-'+str(bool(stored_totp)).lower()+'@test.akif.local'
    with engine.begin() as con:
        con.execute(users.insert().values(id=email, email=email, name='Admin test', role='owner',
            password=password_hash('TestPassword123!'), totp=stored_totp, active=1))
    c=TestClient(app, base_url='https://testserver')
    assert c.post('/api/login', json={'email':email,'password':'wrong'}).status_code==401
    assert c.post('/api/login', json={'email':email,'password':'TestPassword123!'}).status_code==200
    assert c.get('/api/me').json()['role']=='owner'
    with engine.begin() as con:
        con.execute(update(users).where(users.c.email==email).values(active=0))
    assert c.post('/api/login', json={'email':email,'password':'TestPassword123!'}).status_code==401


def test_initial_roster(monkeypatch):
    from sqlalchemy import create_engine
    from app import main
    from app.db import meta
    from sqlalchemy.pool import StaticPool
    db = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread':False})
    meta.create_all(db)
    with engine.connect() as src, db.begin() as dest:
        for u in src.execute(select(users).where(users.c.role.in_(['owner','hr']))).mappings():
            dest.execute(users.insert().values(**dict(u, employee_id=None)))
    monkeypatch.setattr(main,'engine',db)
    owner, hr = client(), client('hr')
    item = dict(name='A', department='Clinic', position='Nurse', phone='123',
                earned=100, advance=120, balance=-20, source='sheet 1', day='12', night='')
    payload = dict(period='2026-11', rows=[item,item])
    url = '/api/initial-roster'
    assert hr.post(url,json=payload).status_code==403
    assert owner.post(url,json=payload).status_code==422
    payload['rows'].pop()
    assert owner.post(url,json=payload).json()=={'count':1}
    assert owner.post(url,json=payload).status_code==409
    assert hr.get('/api/data').json()['payroll']==[]
    data = owner.get('/api/data').json()
    assert data['employees'][0]['phone']=='123'
    e = data['employees'][0]
    assert e['start_date']==''
    assert owner.post('/api/employees',json=dict(e,phone='+998901234567')).is_success
    updated=owner.get('/api/data').json()
    assert updated['employees'][0]['start_date']==''
    assert updated['employees'][0]['phone_link_ready']
    assert updated['payroll']==data['payroll']
    assert data['payroll'][0]['data']['balance']==-20
    assert not data['payments']


def test_employee_codes_and_private_mini_sessions(monkeypatch):
    import re
    from app.bot import build_reply
    from app.db import employee_invites
    token='unit-test-bot'
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN',token)
    owner=client()
    def send(tg, text, **extra):
        with engine.begin() as c:
            return build_reply(c,{'from':{'id':tg},'chat':{'id':tg,'type':'private'},
                                  'text':text,**extra},'https://example.test')
    def login(tg):
        fields={'auth_date':str(int(time.time())),'user':json.dumps({'id':tg})}
        key=hmac.new(b'WebAppData',token.encode(),hashlib.sha256).digest()
        fields['hash']=hmac.new(key,'\n'.join(f'{k}={v}' for k,v in sorted(fields.items())).encode(),hashlib.sha256).hexdigest()
        return owner.post('/api/telegram/login',json={'init_data':urlencode(fields)})
    path='/api/telegram/employees/'
    assert login(701).status_code==403
    assert '12' in send(701,'/code')['text']
    assert client('hr').post(path+'emp-2/code',json={}).status_code==403
    assert client('hr').post('/api/telegram/invitations',json={'print':True}).status_code==403
    batch=owner.post('/api/telegram/invitations',json={}).json()
    assert batch['count']>0 and not batch['cards']
    cards=owner.post('/api/telegram/invitations',json={'print':True}).json()['cards']
    code=next(x['code'] for x in cards if x['id']=='emp-2')
    assert code==owner.post(path+'emp-2/code',json={}).json()['code']
    with engine.begin() as c:
        c.execute(update(employee_invites).where(employee_invites.c.employee_id=='emp-2').values(expires=0))
    assert 'web_app' not in str(send(701,code))
    for tg,eid in [(701,'emp-2'),(702,'emp-3')]:
        old=owner.post(path+eid+'/code',json={}).json()['code']
        code=owner.post(path+eid+'/replace',json={}).json()['code']
        assert 'web_app' not in str(send(tg,old))
        assert 'web_app' not in str(send(tg,code,forward_origin={'type':'user'}))
        assert login(tg).status_code==403
        welcome=send(tg,code[:4]+' '+code[4:8]+' '+code[8:])
        assert 'inline_keyboard' in welcome['reply_markup']
        assert 'web_app' not in str(send(703,code))
        assert login(703).status_code==403
        res=login(tg)
        assert res.status_code==200 and 'set-cookie' not in res.headers
        headers={'x-mini-session':res.json()['session'],'x-csrf-token':res.json()['csrf']}
        data=owner.get('/api/data',headers=headers).json()
        assert [e['id'] for e in data['employees']]==[eid]
        assert len(data['departments'])==1
        assert {p['employee_id'] for p in data['payroll']}=={eid}
        assert {p['payroll_id'] for p in data['payments']} <= {p['id'] for p in data['payroll']}
        assert owner.get('/api/users',headers=headers).status_code==403
        assert owner.post(path+'emp-4/code',headers=headers,json={'code':code}).status_code==403
        assert owner.get('/api/me').json()['role']=='owner'
        assert owner.post(path+eid+'/unlink',json={}).status_code==200
        assert owner.get('/api/data',headers=headers).status_code==401
        assert login(tg).status_code==403


def test_contact_linking_and_revocation():
    from app.bot import build_reply
    from app.phone_link import normalize
    from app.security import encrypt
    from app.db import telegram_pairings
    assert normalize('90 654-32-10') == '998906543210'
    assert normalize('+998 (90) 654-32-10') == '998906543210'
    assert normalize('906543210', local=False) is None
    assert normalize('+998906543210 ext 5') is None
    owner = client()
    def create(name, phone):
        result = owner.post('/api/employees',json=dict(name=name,phone=phone,
            department_id='dep-0',position='Test',start_date='2026-11-01',
            status='active',method='monthly',base=0))
        return result.json()['id']
    number = '998906543210'
    eid = create('Test Contact', '+998 (90) 654-32-10')
    other = create('Test Duplicate', '90 6543210')
    path = '/api/telegram/employees/'+eid
    def event(tg=891,kind='private',**fields):
        message={'from':{'id':tg},'chat':{'id':tg,'type':kind},
                 'contact':{'phone_number':number,'user_id':tg},**fields}
        with engine.begin() as c:
            return build_reply(c,message,'https://example.test')
    def linked():
        with engine.connect() as c:
            return c.execute(select(users.c.telegram_id).where(users.c.employee_id==eid)).scalar()
    assert event()['reply_markup']['keyboard'][0][0]['request_contact']
    assert not linked()
    with engine.begin() as c:
        c.execute(update(employees).where(employees.c.id==other).values(phone=encrypt('')))
    assert owner.post(path+'/code',json={}).status_code==409
    assert event(kind='group') is None
    event(contact={'phone_number':number,'user_id':892})
    event(contact={'phone_number':number})
    event(forward_origin={'type':'user'})
    event(contact={'phone_number':'998901234567','user_id':891})
    assert not linked()
    with engine.begin() as c:
        c.execute(update(employees).where(employees.c.id==eid).values(status='suspended'))
    event()
    assert not linked()
    with engine.begin() as c:
        c.execute(update(employees).where(employees.c.id==eid).values(status='active'))
        build_reply(c,{'from':{'id':891},'chat':{'id':891,'type':'private'},'text':'/code'},'https://example.test')
    reply=event()
    assert 'web_app' in reply['reply_markup']['inline_keyboard'][0][0]
    assert linked()=='891'
    with engine.connect() as c:
        assert not c.execute(select(telegram_pairings).where(telegram_pairings.c.telegram_id=='891')).first()
    event(tg=892)
    assert linked()=='891'
    assert owner.post(path+'/unlink',json={}).status_code==200
    event()
    assert not linked()


def test_invitation_attempt_limit():
    from app.bot import build_reply
    with engine.begin() as c:
        for _ in range(6):
            reply=build_reply(c,{'from':{'id':9811},'chat':{'id':9811,'type':'private'},
                                  'text':'0000 0000 0000'},'https://example.test')
        assert '15 daqiqa' in reply['text']


def test_bot_issued_phone_login():
    import re
    from app.bot import build_reply
    from app.db import phone_challenges
    owner=client()
    def send(sender,value,**fields):
        with engine.begin() as c:
            return build_reply(c,dict({'from':{'id':sender},'chat':{'id':sender,'type':'private'},
                                       'text':value},**fields),'https://example.test')
    def create(number):
        result=owner.post('/api/employees',json=dict(name='Phone login test',phone=number,
            department_id='dep-0',position='Test',start_date='2026-11-01',
            status='active',method='monthly',base=0))
        return result.json()['id']
    number='+998 90 111 15 16'
    eid=create(number)
    reply=send(9871,number)
    assert reply['reply_markup']['keyboard'][0][0]['request_contact']
    assert 'web_app' not in str(reply)
    def share(sender,number,**kwargs):
        return send(sender,'',contact={'phone_number':number,'user_id':sender},**kwargs)
    def get_code(sender,number):
        answer=share(sender,number)
        assert answer['protect_content'] and 'web_app' not in str(answer)
        return re.search(r'\b[0-9]{6}\b',answer['text']).group()
    assert '6 xonali' in send(9871,'90 111 15 16')['text']
    for bad in [share(9871,'+998901111517'),share(9871,number,forward_date=12345),
                send(9871,'',contact={'phone_number':number,'user_id':9872})]:
        assert 'web_app' not in str(bad) and not re.search(r'[0-9]{6}',bad['text'])
    code=get_code(9871,number)
    assert 'web_app' not in str(send(9871,'90 111 15 16'))
    assert 'web_app' not in str(send(9871,code))
    code=get_code(9871,number)
    assert 'web_app' not in str(send(9872,code))
    assert 'web_app' not in str(send(9871,code,forward_date=12345))
    assert 'web_app' not in str(send(9871,str((int(code)+1)%1000000).zfill(6)))
    assert 'inline_keyboard' in send(9871,code)['reply_markup']
    with engine.connect() as c:
        assert c.scalar(select(users.c.employee_id).where(users.c.telegram_id=='9871'))==eid
        assert c.scalar(select(phone_challenges.c.secret).where(phone_challenges.c.telegram_id=='9871')) is None
    assert owner.post('/api/telegram/employees/'+eid+'/unlink',json={}).is_success
    assert 'web_app' not in str(send(9871,code))
    for i in (2,3,4):
        num='+99890111152'+str(i)
        create(num)
        sender=9900+i
        send(sender,num)
        code=get_code(sender,num)
        if i==2:
            with engine.begin() as c:
                c.execute(update(phone_challenges).where(phone_challenges.c.telegram_id==str(sender)).values(created=0))
        elif i==3:
            for _ in range(5):
                send(sender,str((int(code)+1)%1000000).zfill(6))
        else:
            create(num)
        assert 'web_app' not in str(send(sender,code))
