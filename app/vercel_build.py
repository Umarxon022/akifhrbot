"""Production schema/bootstrap step; never seed demo records during deployment."""
import os
if os.environ.get('VERCEL_ENV') != 'production':
    raise RuntimeError('Provision a separate database before deploying previews')
# Prefer a direct connection for schema changes, before importing db-dependent modules.
if os.environ.get('DATABASE_URL_UNPOOLED'):
    os.environ['DATABASE_URL'] = os.environ['DATABASE_URL_UNPOOLED']
from .migrate import migrate
from .bootstrap import bootstrap
migrate()
bootstrap()
print('AKIF production schema and owner bootstrap verified')
