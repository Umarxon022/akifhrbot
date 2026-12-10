# Delivery status

## Verified locally

- Persistent demo employee registration through the browser.
- Uzbek default and Russian interface, desktop navigation and 390px mobile layout without document-level horizontal overflow.
- Sixteen automated API/domain/recovery checks (each test includes multiple assertions).
- JavaScript syntax check.
- Render Blueprint JSON Schema validation.
- Fictional records are explicitly labeled DEMO; application data is excluded from Git.

## Implemented but not verified against live services

- The bot token is verified and 16 commands are registered in Telegram. Live command responses and Mini App integration still require the deployed HTTPS service.
- PostgreSQL schema/runtime and row-lock concurrency need the deployed database or PostgreSQL CI.
- Render deployment is blocked by the selected workspace’s payment-method requirement (HTTP 402). No AKIF resources were created. Production MFA enrollment, scheduled delivery and off-server backup scheduling remain pending.

## Simplified or incomplete against the full long-term brief

- Attendance includes arrival/departure and overnight handling. Break tracking, geofences, rotating QR verification, attendance corrections, automatic late/early/overtime classification and holiday calendars remain to implement.
- Shift entry is a filtered list with overlap detection, not a full drag-and-drop calendar or automated staffing optimizer.
- Payroll accepts reviewed units, verified-service totals and adjustments as manual inputs. Automatic attendance/medical-service import, overtime/night/holiday rules, advance-ledger reconciliation and multi-component statutory tax rules require authorized clinic policy and integration work. Current calculation implements a configurable gross-based tax rate and approved manual deductions.
- Requests have a working staged workflow. Configurable multi-approver chains, automatic leave-balance accrual and downstream leave/attendance/payroll effects are not yet implemented; approval records alone do not change wages or employment status.
- KPI, quality, tasks and recruitment have persistent records and state transitions. Advanced weighted KPI compensation, checklist templates, evidence reviews, recurring tasks, recruitment interview scheduling and onboarding/offboarding automation remain to implement.
- Documents support encrypted PDF/image/text upload and authorization. Photo profile support, native Excel import/export, printable PDF payslips and bulk employee import remain to implement; CSV exports are available.
- Reports include the dashboard, monthly payroll CSV and deterministic daily report records. Configurable schedules/recipients, weekly/monthly automated summaries and report templates remain to implement.
- Monitoring integrations, configurable retention, automated off-server backups, production penetration testing, MFA self-enrollment/recovery UI, scalable encrypted object storage and concurrency/load tests remain production hardening work.

No real payroll payment, employee outreach or production notification has been performed. This file deliberately distinguishes working initial modules from the full enterprise specification.
