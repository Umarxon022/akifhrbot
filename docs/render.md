# Render deployment preparation

No AKIF Render resources have been created. Creation was attempted in Umar’s Workspace but Render returned HTTP 402 requiring payment information. `render.yaml` passes the official Render JSON Schema. Deployment, live Telegram delivery, production PostgreSQL operation and PostgreSQL concurrency have not yet been verified locally.

1. Import the GitHub repository as a Blueprint when ready. Review the web and Postgres compute plans first.
2. Supply `ADMIN_EMAIL`, a unique strong `ADMIN_PASSWORD`, `ADMIN_TOTP_SECRET`, `DATA_ENCRYPTION_KEY`, the bot token from BotFather, `TELEGRAM_WEBHOOK_SECRET` (random URL-safe value), and `PUBLIC_URL` (the actual HTTPS origin). Never commit these values. The same encryption key must be available to every service and retained separately from backups.
3. Generate a Fernet key locally with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`. Generate a TOTP secret with your credential-management process and enroll it in the owner's authenticator before login. Do not paste secrets into source files or issue comments.
4. The web startup script runs schema migration and creates the first owner if none exists. It never creates demo accounts. Remove the bootstrap password and TOTP environment values after successful enrollment; retain the data encryption key.
5. Once HTTPS health checks pass, run `python -m app.setup_telegram` with the production environment. This registers the 16 Uzbek/Russian commands, Mini App menu at `PUBLIC_URL/mini`, and the secret-protected webhook at `/api/telegram/webhook`, then verifies Telegram configuration. `--commands-only` registers menus before hosting is available. Do not run polling alongside the webhook.
6. Employees receive application accounts from an owner, sign in, generate a 10-minute link code in settings, and send `/start CODE` privately to the bot. The code is single-use and only its hash is stored. Each menu item opens the corresponding Mini App view. Telegram login is limited to employee accounts; management uses the MFA-protected administration login.
7. For an additional administrator, securely enroll a TOTP secret and run `python -m app.provision_mfa` with `MFA_USER_EMAIL` and `MFA_TOTP_SECRET` in the service environment, then remove those provisioning variables. All current sessions for that account are revoked.
8. Test using a separate staging database before importing real records. Configure and verify the payroll policy through Settings. A zero demo tax rate is not a legal production rate.
9. Scheduled reports/reminders are not provisioned by this two-resource Blueprint. To enable them later, provision a cron job running `python -m app.jobs` every 15 minutes with the same database and encryption key. Report logic uses Asia/Tashkent, creating morning/evening records during 09:00 and 18:00. Delivery remains disabled until `NOTIFICATIONS_ENABLED=true` is explicitly approved. Telegram's send API is at-least-once in ambiguous network failures: local deduplication prevents ordinary duplicate enqueueing, but a response lost after Telegram accepted a message can cause a retry duplicate.
10. Test health, MFA login, account revocation, employee confidentiality, actual Telegram linking, overnight attendance, reviewed payroll and confirmed partial payment recording after deployment.

## Backup and recovery

`python -m app.backup backup /secure/path/akif.enc` writes an encrypted database snapshot with mode 0600. Store the file off-server and keep the key separately. To restore, point `DATABASE_URL` at an EMPTY database, run `python -m app.migrate`, then `python -m app.backup restore /secure/path/akif.enc`. Restoration refuses any nonempty application table. A local restore test is included; a production backup schedule and PostgreSQL recovery drill still need deployment infrastructure.

References: [Blueprint specification](https://render.com/docs/blueprint-spec), [compute plans](https://render.com/docs/compute-plans), [secrets](https://render.com/docs/configure-environment-variables), [Telegram Mini App authentication](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app).

## Bot commands

`/start`, `/menu`, `/help`, `/profile`, `/attendance`, `/checkin`, `/checkout`, `/salary`, `/schedule`, `/kpi`, `/tasks`, `/requests`, `/announcements`, `/documents`, `/settings`, `/language`. Uzbek is the default; `/language` offers Uzbek and Russian. Check-in/out update the linked employee’s attendance. Personal information opens in the authenticated Mini App. Groups are ignored.

Webhook updates are deduplicated transactionally, including attendance changes. Replies are returned using Telegram’s webhook response method; Telegram does not confirm delivery of those replies. A lost reply can require the employee to retry the command, while attendance duplication remains prevented.
