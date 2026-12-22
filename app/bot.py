"""Private-chat Telegram commands shared by webhook and optional polling transports."""
import re
from .invites import redeem
import json
import os
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select, update, delete
from sqlalchemy.exc import IntegrityError
from .db import engine, users, employees, links, settings, audit, attendance, now, telegram_updates, telegram_pairings, employee_invites
from .security import digest
from .phone_link import self_contact, normalize
from . import phone_login

MENU=['👤 Mening profilim','🕒 Davomat','💰 Ish haqim','📅 Ish jadvalim','📊 Mening KPI','📋 Vazifalarim','📝 Arizalar',"📢 E’lonlar",'📄 Hujjatlar','⚙️ Sozlamalar']
MENU_RU=['👤 Мой профиль','🕒 Посещаемость','💰 Моя зарплата','📅 Мой график','📊 Мои KPI','📋 Мои задачи','📝 Заявки','📢 Объявления','📄 Документы','⚙️ Настройки']
VIEWS=['profile','attendance','payroll','shifts','kpi','tasks','requests','announcements','documents','settings']
COMMAND_VIEWS=dict(zip(['profile','attendance','salary','schedule','kpi','tasks','requests','announcements','documents','settings'],VIEWS))
COMMANDS=[
    ('start','Boshlash va hisobni bog‘lash','Начать и привязать аккаунт'),
    ('menu','Asosiy menyu','Главное меню'),
    ('help','Foydalanish bo‘yicha yordam','Помощь по использованию'),
    ('profile','Mening profilim','Мой профиль'),
    ('attendance','Davomat va ish vaqti','Посещаемость и рабочее время'),
    ('checkin','Ishga kelishni qayd etish','Отметить начало работы'),
    ('checkout','Ishdan ketishni qayd etish','Отметить окончание работы'),
    ('salary','Shaxsiy ish haqi va to‘lovlar','Моя зарплата и выплаты'),
    ('schedule','Mening ish jadvalim','Мой график работы'),
    ('kpi','Mening KPI natijalarim','Мои результаты KPI'),
    ('tasks','Mening vazifalarim','Мои задачи'),
    ('requests','Ta’til va boshqa arizalar','Отпуска и другие заявки'),
    ('announcements','Klinika e’lonlari','Объявления клиники'),
    ('documents','Mening hujjatlarim','Мои документы'),
    ('settings','Hisob sozlamalari','Настройки аккаунта'),
    ('language','Tilni tanlash: UZ / RU','Выбрать язык: UZ / RU'),
]
TZ=ZoneInfo('Asia/Tashkent')

def command_list(language='uz'):
    return [{'command':c,'description':ru if language=='ru' else uz} for c,uz,ru in COMMANDS]

def audit_event(c,user_id,action,target):
    c.execute(audit.insert().values(id=str(uuid.uuid4()),actor=user_id,action=action,target=target,details='{}',at=now()))

def active_user(c,telegram_id):
    user=c.execute(select(users).where(users.c.telegram_id==str(telegram_id),users.c.active==1)).mappings().first()
    if user and user['employee_id']:
        employee=c.execute(select(employees).where(employees.c.id==user['employee_id'])).mappings().first()
        if not employee or employee['status'] in ('suspended','resigned','terminated'):
            return None
    return user

def bind_account(c,code,telegram_id):
    link=c.execute(select(links).where(links.c.hash==digest(code),links.c.expires>int(time.time())).with_for_update()).mappings().first()
    if not link:
        return False
    user=c.execute(select(users).where(users.c.id==link['user_id'],users.c.active==1)).mappings().first()
    if not user or user['telegram_id'] is not None:
        return False
    if user['employee_id']:
        employee=c.execute(select(employees).where(employees.c.id==user['employee_id'])).mappings().first()
        if not employee or employee['status'] in ('suspended','resigned','terminated'):
            return False
    # Do not replace another employee's binding with a stolen or forwarded code.
    existing=c.execute(select(users.c.id).where(users.c.telegram_id==str(telegram_id))).scalar()
    if existing and existing!=user['id']:
        return False
    removed=c.execute(delete(links).where(links.c.hash==digest(code)))
    if removed.rowcount!=1:
        return False
    changed=c.execute(update(users).where(users.c.id==user['id'], users.c.telegram_id.is_(None)).values(telegram_id=str(telegram_id)))
    if changed.rowcount != 1:
        return False
    c.execute(delete(telegram_pairings).where(telegram_pairings.c.telegram_id==str(telegram_id)))
    audit_event(c,user['id'],'telegram_linked',user['id'])
    return True

def consume_link(code,telegram_id):
    with engine.begin() as c:
        return bind_account(c,code,telegram_id)

def menu_markup(url,language):
    menu=MENU_RU if language=='ru' else MENU
    # Telegram reply-keyboard web apps receive no signed initData.
    # Only launch private employee pages from inline web_app buttons.
    buttons = [{'text':label, 'web_app':{'url':url+'/mini?view='+view}}
               for label, view in zip(menu, VIEWS)]
    return {'inline_keyboard':[buttons[i:i+2] for i in range(0,len(buttons),2)]}


def record_attendance(c,user,action):
    eid=user['employee_id']
    if not eid:
        return 'profile_required'
    # Serialise attendance commands and API calls for this employee in PostgreSQL.
    c.execute(select(employees.c.id).where(employees.c.id==eid).with_for_update()).first()
    opened=c.execute(select(attendance).where(attendance.c.employee_id==eid,attendance.c.check_out.is_(None))).mappings().first()
    if action=='checkin':
        day=datetime.now(TZ).date().isoformat()
        if opened or c.execute(select(attendance.c.id).where(attendance.c.employee_id==eid,attendance.c.day==day)).first():
            return 'already_in'
        c.execute(attendance.insert().values(id=str(uuid.uuid4()),employee_id=eid,day=day,check_in=now()))
    else:
        if not opened:
            return 'no_open'
        c.execute(update(attendance).where(attendance.c.id==opened['id'],attendance.c.check_out.is_(None)).values(check_out=now()))
    audit_event(c,user['id'],'attendance_'+('in' if action=='checkin' else 'out'),eid)
    return 'checked_in' if action=='checkin' else 'checked_out'

MESSAGES={
    'welcome':('AKIF HR ga xush kelibsiz! Telefon raqamingizni +998 bilan yozing yoki quyidagi tugma orqali ulashing. Raqamingiz AKIF ro‘yxatida bo‘lmasa, shaxsiy 12 xonali kodingizni kiriting.','Добро пожаловать в AKIF HR! Напишите номер с +998 или поделитесь им кнопкой ниже. Если номера нет в списке AKIF, введите личный 12-значный код.'),
    'confirm_phone':('Raqamingizni tasdiqlash uchun «📱 Telefon raqamimni ulash» tugmasini bosing. Raqamlar mos kelsa, bot 6 xonali AKIF kodini beradi.','Для подтверждения нажмите «📱 Поделиться номером». Если номера совпадут, бот выдаст 6-значный код AKIF.'),
    'otp':('AKIF kodi — {code}\n\nKirish uchun shu 6 raqamni 5 daqiqa ichida shu chatga yozing. Kodni hech kimga bermang.','Код AKIF — {code}\n\nДля входа отправьте эти 6 цифр в этот чат в течение 5 минут. Никому не сообщайте код.'),
    'otp_error':('Kod xato yoki eskirgan. Faqat AKIF kodini kiriting yoki telefon raqamingizni qayta yozing.','Код неверный или истёк. Введите только код AKIF или напишите номер заново.'),
    'mismatch':('Raqam tasdiqlanmadi. O‘z raqamingizni qayta yozing. AKIF ro‘yxatida raqam bo‘lmasa, 12 xonali kirish kodini kiriting.','Номер не подтверждён. Введите свой номер заново. Если его нет в списке AKIF, введите 12-значный код доступа.'),
    'share':('📱 Telefon raqamimni ulash','📱 Поделиться номером'),
    'manual':('🔑 Kodni kiritish','🔑 Ввести код'),
    'no_match':('Hisob avtomatik bog‘lanmadi. Quyidagi tugma orqali o‘z raqamingizni ulashing. Raqamingiz ro‘yxatda bo‘lmasa, «Kodni kiritish» tugmasini bosing. Raqam o‘zgargan bo‘lsa, rahbarga murojaat qiling.','Не удалось привязать аккаунт. Поделитесь своим номером через кнопку ниже. Если номера нет в списке, нажмите «Ввести код». Если номер изменился, обратитесь к руководителю.'),
    'enter':('AKIF bergan 12 xonali shaxsiy kirish kodini shu chatga yozing. Kod bir marta ishlaydi. Telegram SMS kodini yubormang.','Введите здесь личный 12-значный код от AKIF. Он действует один раз. Не отправляйте SMS-код Telegram.'),
    'bad_code':('Kod noto‘g‘ri, ishlatilgan yoki muddati tugagan. AKIF bergan 12 xonali kodni tekshiring.','Код неверный, использован или истёк. Проверьте 12-значный код от AKIF.'),
    'limited':('15 daqiqadan keyin qayta urinib ko‘ring.','Повторите попытку через 15 минут.'),
    'waiting':('Hisob hali bog‘lanmagan. Bog‘lash uchun /start ni bosing.','Для привязки аккаунта нажмите /start.'),
    'invalid_link':('Bog‘lash kodi yaroqsiz yoki eskirgan. Sozlamalardan yangi kod oling.','Код привязки недействителен или истёк. Получите новый код в настройках.'),
    'linked':('Hisobingiz muvaffaqiyatli bog‘landi. Quyidagi menyudan foydalaning.','Аккаунт успешно привязан. Используйте меню ниже.'),
    'menu':('AKIF HR · Shaxsiy kabinetingiz\nKerakli bo‘limni tanlang:','AKIF HR · Личный кабинет\nВыберите нужный раздел:'),
    'open':('Ma’lumotlaringizni himoyalangan shaxsiy kabinetda ko‘ring:','Просмотрите свои данные в защищённом личном кабинете:'),
    'profile_required':('Davomat uchun xodim profili kerak. HR menejeriga murojaat qiling.','Для посещаемости нужен профиль сотрудника. Обратитесь к HR.'),
    'already_in':('Bugungi kelishingiz allaqachon qayd etilgan yoki avvalgi smena yopilmagan.','Приход за сегодня уже отмечен или предыдущая смена не закрыта.'),
    'no_open':('Ochiq davomat yozuvi topilmadi. Avval /checkin buyrug‘idan foydalaning.','Открытая запись не найдена. Сначала используйте /checkin.'),
    'checked_in':('Ishga kelishingiz qayd etildi. Ish yakunida /checkout ni bosing.','Начало работы отмечено. В конце работы нажмите /checkout.'),
    'checked_out':('Ishdan ketishingiz qayd etildi. Rahmat!','Окончание работы отмечено. Спасибо!'),
    'manager':('Boshqaruv hisobingiz uchun saytga email va parol bilan kiring.','Для аккаунта управления войдите на сайт с электронной почтой и паролем.'),
    'unknown':('Buyruq topilmadi. /menu yoki /help dan foydalaning.','Команда не найдена. Используйте /menu или /help.'),
}

def build_reply(c,message,url):
    sender=message.get('from') or {};chat=message.get('chat') or {}
    if chat.get('type')!='private' or sender.get('id')!=chat.get('id') or sender.get('is_bot'):
        return None
    value=str(message.get('text','')).strip()
    if 'contact' in message:
        value = '/contact'
    if not value:
        return None
    if value in (*MESSAGES['manual'],'🔑 Kod olish','🔑 Получить код'):
        value = '/code'
    command=value.split()[0].split('@')[0].lstrip('/').lower()
    key='telegram_language_'+str(sender['id'])
    language=c.execute(select(settings.c.value).where(settings.c.key==key)).scalar() or 'uz'
    language='ru' if language=='ru' else 'uz'
    result={'method':'sendMessage','chat_id':chat['id'],'protect_content':True}
    if command in ('uz','ru'):
        if c.execute(select(settings.c.key).where(settings.c.key==key)).first():
            c.execute(update(settings).where(settings.c.key==key).values(value=command))
        else:
            c.execute(settings.insert().values(key=key,value=command))
        language=command;command='menu'
    def msg(name): return MESSAGES[name][1 if language=='ru' else 0]
    if command=='language':
        result.update(text='Tilni tanlang / Выберите язык:',reply_markup={'keyboard':[[{'text':'/uz'},{'text':'/ru'}]],'resize_keyboard':True,'one_time_keyboard':True})
        return result
    if command=='help':
        descriptions=command_list(language)
        result['text']=('AKIF HR — yordam\n\n' if language=='uz' else 'AKIF HR — помощь\n\n')+'\n'.join('/'+x['command']+' — '+x['description'] for x in descriptions)
        return result
    linked=False
    if command=='start' and len(value.split(maxsplit=1))==2 and value!='/start connect':
        linked=bind_account(c,value.split(maxsplit=1)[1],sender['id'])
        if not linked:
            result['text']=msg('invalid_link');return result
    user=active_user(c,sender['id'])
    entry = value.removeprefix('/code ').strip()
    phone_prompt = None
    safe = not any(k in message for k in ('forward_origin','forward_date','forward_from','via_bot','sender_chat','forward_sender_name'))
    number = normalize(value)
    # Preserve previously issued 12-digit invitations beginning with 998.
    if not user and number and not value.startswith('+') and re.sub(r'[ -]', '', value)==number:
        if c.scalar(select(employee_invites.c.employee_id).where(employee_invites.c.code_hash==digest(number))):
            number=None
    if not user and number:
        phone_prompt = phone_login.request_code(c,sender['id'],number) if safe else 'confirm_phone'
    elif not user and re.fullmatch('[0-9]{6}',entry):
        account_id = phone_login.verify(c,sender['id'],entry) if safe else None
        if account_id:
            user = active_user(c,sender['id'])
            audit_event(c,account_id,'telegram_phone_code_linked',user['employee_id'])
            linked = True
            command = 'menu'
        else:
            phone_prompt = 'otp_error'
    attempt = bool(re.fullmatch(r'[0-9][0-9 -]{5,24}', entry)) or value.startswith('/code ')
    if not user and not phone_prompt and attempt:
        account_id = redeem(c,sender['id'],entry) if safe else None
        if account_id=='limited':
            result['text']=msg('limited')
            return result
        if not account_id:
            audit_event(c,str(sender['id']),'invite_failed','telegram')
            result['text']=msg('bad_code')
            return result
        user=active_user(c,sender['id'])
        audit_event(c,account_id,'telegram_code_linked',user['employee_id'])
        linked=True
        command='menu'
    if not user and 'contact' in message:
        issued = phone_login.confirm(c, message)
        if issued:
            result.update(text=msg('otp').format(code=issued),reply_markup={'remove_keyboard':True})
            return result
        if issued=='':
            phone_prompt='mismatch'
        account_id = self_contact(c, message) if issued is None else None
        if account_id:
            user = active_user(c, sender['id'])
            audit_event(c, account_id, 'telegram_phone_linked', user['employee_id'])
            linked = True
            command = 'menu'
    if not user:
        if c.execute(select(users.c.id).where(users.c.telegram_id==str(sender['id']))).first():
            result.update(text=msg('waiting'),reply_markup={'remove_keyboard':True})
            return result
        text = msg(phone_prompt or ('no_match' if 'contact' in message else
                   'welcome'))
        if command=='code' and not phone_prompt:
            text = msg('enter')
        result.update(text=text,reply_markup={'keyboard':[
            [{'text':msg('share'),'request_contact':True}],
            [{'text':msg('manual')}]],'resize_keyboard':True,'one_time_keyboard':True})
        return result
    if command in ('contact','code') or value in MENU + MENU_RU:
        command='menu'
    if command in ('checkin','checkout'):
        result['text']=msg(record_attendance(c,user,command))
        return result
    if user['role']!='employee':
        result.update(text=msg('manager'),reply_markup={'inline_keyboard':[[{'text':'AKIF HR','url':url}]]})
        return result
    if command in ('start','menu'):
        result.update(text=msg('linked' if linked else 'menu'),reply_markup=menu_markup(url,language))
    elif command in COMMAND_VIEWS:
        view=COMMAND_VIEWS[command]; label=(MENU_RU if language=='ru' else MENU)[VIEWS.index(view)]
        result.update(text=msg('open'),reply_markup={'inline_keyboard':[[{'text':label,'web_app':{'url':url+'/mini?view='+view}}]]})
    else:
        result['text']=msg('unknown')
    return result

def handle_update(event,url):
    update_id=event.get('update_id')
    if not isinstance(update_id,int):
        raise ValueError('Telegram update_id required')
    with engine.begin() as c:
        # The unique key and savepoint reject concurrent redeliveries before side effects.
        try:
            with c.begin_nested():
                c.execute(telegram_updates.insert().values(id=update_id,received_at=now()))
        except IntegrityError:
            return None
        return build_reply(c,event.get('message') or {},url.rstrip('/'))

def run():
    """Optional local transport. Do not run while a webhook is active."""
    token=os.environ.get('TELEGRAM_BOT_TOKEN');url=os.environ.get('PUBLIC_URL','')
    if not token or not url.startswith('https://'):
        raise RuntimeError('TELEGRAM_BOT_TOKEN and HTTPS PUBLIC_URL required')
    client=httpx.Client(base_url=f'https://api.telegram.org/bot{token}/',timeout=35)
    with engine.connect() as c:
        offset=int(c.execute(select(settings.c.value).where(settings.c.key=='telegram_offset')).scalar() or 0)
    while True:
        try:
            response=client.post('getUpdates',json={'offset':offset,'timeout':25,'allowed_updates':['message']});response.raise_for_status();payload=response.json()
            if not payload.get('ok'): raise RuntimeError('Telegram polling failed')
            for event in payload['result']:
                body=handle_update(event,url)
                if body:
                    method=body.pop('method');sent=client.post(method,json=body);sent.raise_for_status()
                    if not sent.json().get('ok'): raise RuntimeError('Telegram delivery failed')
                offset=event['update_id']+1
                with engine.begin() as c:
                    exists=c.execute(select(settings.c.key).where(settings.c.key=='telegram_offset')).first()
                    if exists:c.execute(update(settings).where(settings.c.key=='telegram_offset').values(value=str(offset)))
                    else:c.execute(settings.insert().values(key='telegram_offset',value=str(offset)))
        except Exception:
            print('Telegram worker request failed; retrying in 10 seconds',flush=True);time.sleep(10)
if __name__=='__main__':run()
