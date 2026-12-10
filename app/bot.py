"""Telegram long-polling worker. Never reads employee salaries into group chats."""
import json, os, time
import httpx
from sqlalchemy import select, update, delete
from .db import engine, users, links, settings, audit, now
from .security import digest
from .main import uid, log

MENU=['👤 Mening profilim','🕒 Davomat','💰 Ish haqim','📅 Ish jadvalim','📊 Mening KPI','📋 Vazifalarim','📝 Arizalar',"📢 E’lonlar",'📄 Hujjatlar','⚙️ Sozlamalar']
VIEWS=['profile','attendance','payroll','shifts','kpi','tasks','requests','announcements','documents','settings']
MENU_RU=['👤 Мой профиль','🕒 Посещаемость','💰 Моя зарплата','📅 Мой график','📊 Мои KPI','📋 Мои задачи','📝 Заявки','📢 Объявления','📄 Документы','⚙️ Настройки']
def consume_link(code,telegram_id):
    with engine.begin() as c:
        link=c.execute(select(links).where(links.c.hash==digest(code),links.c.expires>int(time.time())).with_for_update()).mappings().first()
        if not link: return False
        user=c.execute(select(users).where(users.c.id==link['user_id'],users.c.active==1)).mappings().first()
        if not user: return False
        deleted=c.execute(delete(links).where(links.c.hash==digest(code)))
        if deleted.rowcount!=1: return False
        c.execute(update(users).where(users.c.id==user['id']).values(telegram_id=str(telegram_id)))
        log(c,dict(user),'telegram_linked',user['id'])
    return True

def run():
    token=os.environ.get('TELEGRAM_BOT_TOKEN'); url=os.environ.get('PUBLIC_URL','')
    if not token or not url.startswith('https://'): raise RuntimeError('TELEGRAM_BOT_TOKEN and HTTPS PUBLIC_URL required')
    client=httpx.Client(base_url=f'https://api.telegram.org/bot{token}/',timeout=35)
    with engine.connect() as c: offset=int(c.execute(select(settings.c.value).where(settings.c.key=='telegram_offset')).scalar() or 0)
    while True:
        try:
            response=client.post('getUpdates',json={'offset':offset,'timeout':25,'allowed_updates':['message']}); response.raise_for_status(); payload=response.json()
            if not payload.get('ok'): raise RuntimeError('Telegram polling failed')
            for event in payload['result']:
                msg=event.get('message',{}); text=msg.get('text',''); sender=msg.get('from',{}); chat=msg.get('chat',{})
                if chat.get('type')=='private' and sender.get('id')==chat.get('id'):
                    ru=sender.get('language_code','').startswith('ru'); linked=False
                    if text.startswith('/start '): linked=consume_link(text.split(' ',1)[1].strip(),sender['id'])
                    with engine.connect() as c: user=c.execute(select(users.c.id).where(users.c.telegram_id==str(sender['id']),users.c.active==1)).first()
                    if not user: message='Сначала получите код привязки в настройках AKIF HR.' if ru else 'Avval AKIF HR sozlamalaridan bog‘lash kodini oling.'; markup=None
                    else:
                        message=('Аккаунт привязан. ' if linked else '')+'Откройте личный кабинет:' if ru else ('Hisob bog‘landi. ' if linked else '')+'Shaxsiy kabinetingizni oching:'
                        menu=MENU_RU if ru else MENU
                        markup={'keyboard':[[{'text':menu[i],'web_app':{'url':url+'/mini?view='+VIEWS[i]}},{'text':menu[i+1],'web_app':{'url':url+'/mini?view='+VIEWS[i+1]}}] for i in range(0,len(menu),2)],'resize_keyboard':True}
                    body={'chat_id':chat['id'],'text':message}
                    if markup: body['reply_markup']=markup
                    sent=client.post('sendMessage',json=body); sent.raise_for_status()
                    if not sent.json().get('ok'): raise RuntimeError('Telegram delivery failed')
                offset=event['update_id']+1
                with engine.begin() as c:
                    exists=c.execute(select(settings.c.key).where(settings.c.key=='telegram_offset')).first()
                    if exists: c.execute(update(settings).where(settings.c.key=='telegram_offset').values(value=str(offset)))
                    else: c.execute(settings.insert().values(key='telegram_offset',value=str(offset)))
        except Exception:
            # Never log httpx exception URLs: they contain the bot token.
            print('Telegram worker request failed; retrying in 10 seconds',flush=True); time.sleep(10)
if __name__=='__main__': run()
