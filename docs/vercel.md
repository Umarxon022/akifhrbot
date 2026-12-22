# Vercel deployment

Project: `akif-hr`, Frankfurt (`fra1`). Neon database: `akif-hr-db`, free plan, production environment only. GitHub repository `Umarxon022/akifhrbot` is connected for automatic deployments.

`index.py` exports the FastAPI application. `vercel.json` selects FastAPI and runs `python -m app.vercel_build`. The build uses the direct database URL for idempotent schema migration and first-owner creation. Runtime uses the pooled Neon URL with SQLAlchemy NullPool. No demo data is seeded. Preview builds refuse deployment until a separate preview database/configuration is provisioned.

Production environment requires `APP_ENV=production`, `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `DATA_ENCRYPTION_KEY`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `PUBLIC_URL`, and `NOTIFICATIONS_ENABLED=false`. The Neon connection supplies database values. Application secrets are held in ignored `.env.vercel-secrets` locally and must be stored as production-only Vercel secrets. Never upload this file as source.

After deployment, verify `/health`, administrator email-and-password login, unauthorized webhook rejection, and the static UI. Set PUBLIC_URL to the verified production origin, redeploy, then run `python -m app.setup_telegram` with production URL and credentials to register the webhook and Mini App menu. Scheduled reminders and backups are not enabled by this configuration.

The initial owner login is `owner@akif.local`; the generated password is in the local ignored secrets file. Retain the encryption key securely for backups. Remove bootstrap password from Vercel after successful owner enrollment.

Status: production deployment READY at https://akif-hr-umarxonturakulov-4710s-projects.vercel.app (runtime commit 8c56784). Verified health, static assets, production owner login, authenticated data access, unauthorized webhook rejection and a synthetic /help webhook response. Telegram webhook and Mini App configuration are verified separately by setup_telegram. No real employee message or attendance flow has been tested end-to-end. Owner setup instructions are stored privately in `.env.owner-access.txt`. Error-level runtime log scan returned no matching logs. Scheduled jobs, off-server backup scheduling and external monitoring are not configured.

## Optional phone verification through Telegram Gateway

Free Telegram contact sharing and AKIF invitations work without Gateway. Typed Uzbek numbers prompt contact sharing by default. To enable paid verification, set the production-only secret `TELEGRAM_GATEWAY_TOKEN` from the [Telegram Gateway account](https://gateway.telegram.org/) and set `TELEGRAM_GATEWAY_ENABLED=true` after approving delivery charges. Redeploy and test with a consenting employee whose number is unique on the roster. A bot token cannot substitute for a Gateway token.

A six-digit AKIF code expires after five minutes or five incorrect attempts. Delivery is limited to one attempt per minute, three per 15 minutes and six per rolling day per sender or employee, with an overall limit of 100 attempts per rolling day. Both identifiers count toward each limit. Disabling the flag and redeploying stops Gateway requests. Do not ask users for Telegram account sign-in codes.
