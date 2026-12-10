"""Register commands and the live webhook; never logs tokens or credentials."""
import os
import sys
import httpx
from .bot import command_list


def call(client,method,body):
    try:
        response=client.post(method,json=body)
        data=response.json()
        if response.status_code!=200 or not data.get('ok'):
            raise RuntimeError(f'Telegram {method} failed (HTTP {response.status_code})')
        return data['result']
    except (httpx.HTTPError,ValueError):
        raise RuntimeError(f'Telegram {method} request failed; credentials withheld') from None


def setup(commands_only=False):
    token=os.environ.get('TELEGRAM_BOT_TOKEN','')
    if not token: raise RuntimeError('TELEGRAM_BOT_TOKEN required')
    url=os.environ.get('PUBLIC_URL','').rstrip('/')
    secret=os.environ.get('TELEGRAM_WEBHOOK_SECRET','')
    if not commands_only and (not url.startswith('https://') or not secret):
        raise RuntimeError('HTTPS PUBLIC_URL and TELEGRAM_WEBHOOK_SECRET required')
    with httpx.Client(base_url=f'https://api.telegram.org/bot{token}/',timeout=30) as client:
        for language in ('','uz','ru'):
            scope={'type':'all_private_chats'}
            expected=command_list(language or 'uz')
            call(client,'setMyCommands',{'commands':expected,'scope':scope,'language_code':language})
            actual=call(client,'getMyCommands',{'scope':scope,'language_code':language})
            if actual!=expected: raise RuntimeError('Telegram command verification failed')
        if not commands_only:
            call(client,'setChatMenuButton',{'menu_button':{'type':'web_app','text':'AKIF HR','web_app':{'url':url+'/mini'}}})
            call(client,'setWebhook',{'url':url+'/api/telegram/webhook','secret_token':secret,'allowed_updates':['message'],'max_connections':10,'drop_pending_updates':False})
            result=call(client,'getWebhookInfo',{})
            if result.get('url')!=url+'/api/telegram/webhook':raise RuntimeError('Webhook verification failed')
        print('Verified 16 commands in Uzbek/default and Russian.'+(' Live webhook and Mini App menu configured.' if not commands_only else ''))

if __name__=='__main__':
    try: setup('--commands-only' in sys.argv)
    except RuntimeError as error:
        print(str(error),file=sys.stderr);sys.exit(1)
