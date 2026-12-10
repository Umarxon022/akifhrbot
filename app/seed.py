"""Explicit fictional demo seed. Refuses to run against production."""
import os, uuid, json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select
from .db import *
from .security import password_hash, encrypt
from .domain import calculate
from .migrate import migrate

def seed():
    if os.environ.get('APP_ENV','demo')!='demo': raise RuntimeError('Demo seed requires APP_ENV=demo')
    migrate()
    with engine.begin() as c:
        if c.execute(select(employees.c.id)).first(): return
        names=[('Dilshod Karimov','Kardiolog','Kardiologiya',18000000),('Malika Rasulova','Bosh hamshira','Hamshiralar',8500000),('Azizbek Tursunov','Laborant','Laboratoriya',7000000),('Shahnoza Aliyeva','HR menejer','Ma’muriyat',11000000),('Javohir Saidov','Nevrolog','Kardiologiya',16000000),('Madina Usmonova','Administrator','Ma’muriyat',6000000),('Sardor Akbarov','Laborant','Laboratoriya',7500000),('Nilufar Qodirova','Hamshira','Hamshiralar',6500000)]
        deps={name:'dep-'+str(i) for i,name in enumerate(dict.fromkeys(x[2] for x in names))}
        for name,id in deps.items(): c.execute(departments.insert().values(id=id,name=name,active=1))
        dt=datetime.now(ZoneInfo('Asia/Tashkent')); day=dt.date().isoformat(); current=dt.strftime('%Y-%m')
        for i,(name,position,dept,salary) in enumerate(names):
            eid='emp-'+str(i)
            c.execute(employees.insert().values(id=eid,name=name,position=position,department_id=deps[dept],phone=encrypt(''),start_date='2026-01-15',status='active',base=salary*100,method='monthly',details=encrypt('{}')))
            for month_offset in range(6):
                year=dt.year; month=dt.month-month_offset
                while month<1: month+=12; year-=1
                period=f'{year}-{month:02d}'; pid=f'pay-{i}-{period}'; result=calculate(salary*100,'monthly',1,bonus=(i%3)*10000000,allowance=5000000)
                result.update(policy={'version':1,'tax_bps':0,'verified':False},method='monthly',units=1,evidence='Fictional demonstration only. No legal tax assumptions.')
                c.execute(payroll.insert().values(id=pid,employee_id=eid,period=period,status='approved' if month_offset==0 else 'locked',net=result['net'],data=json.dumps(result),created_by='demo-accountant',approved_by='demo-owner',version=1))
                amount=result['net'] if month_offset>0 or i<5 else result['net']//2
                c.execute(payments.insert().values(id=str(uuid.uuid4()),payroll_id=pid,amount=amount,reference=f'DEMO-{period}-{i}',date=period+'-05',created_by='demo-accountant'))
            if i<6: c.execute(attendance.insert().values(id=str(uuid.uuid4()),employee_id=eid,day=day,check_in=dt.replace(hour=8,minute=50).astimezone(timezone.utc).isoformat()))
            for kind,title,data,status in [('kpi','Xizmat sifati',{'target':100,'actual':92+i%6,'note':'Demo evaluation'},'approved'),('tasks','Haftalik hujjatlarni tekshirish',{'note':'Fictional task'},'new'),('shifts','Kunduzgi smena',{'start':(dt+timedelta(days=1)).replace(hour=9,minute=0,second=0,microsecond=0).isoformat(),'end':(dt+timedelta(days=1)).replace(hour=18,minute=0,second=0,microsecond=0).isoformat()},'new')]:
                c.execute(records.insert().values(id=str(uuid.uuid4()),kind=kind,employee_id=eid,title=title,status=status,date=(dt+timedelta(days=1)).date().isoformat() if kind=='shifts' else day,data=json.dumps(data),created_by='demo-owner',created_at=now(),version=1))
        for i,title in [(1,'Yillik ta’til uchun ariza'),(3,'Ish joyidan ma’lumotnoma'),(6,'Smena almashtirish')]:
            c.execute(records.insert().values(id=str(uuid.uuid4()),kind='requests',employee_id='emp-'+str(i),title=title,status='pending',date=day,data=json.dumps({'type':'leave' if i==1 else 'certificate' if i==3 else 'shift','note':'Demo request'}),created_by='demo-employee',created_at=now(),version=1))
        for role,emp,dept in [('owner',None,None),('accountant',None,None),('hr','emp-3',None),('manager',None,deps['Kardiologiya']),('employee','emp-0',None)]:
            c.execute(users.insert().values(id='demo-'+role,email=role+'@demo.akif.local',name={'owner':'AKIF Demo','employee':'Dilshod Karimov'}.get(role,role.title()+' Demo'),password=password_hash('AkifDemo2026!'),role=role,employee_id=emp,department_id=dept,active=1))
if __name__=='__main__': seed()
