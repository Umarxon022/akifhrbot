We'll remove the AI assistant from the initial version and use your selected dashboard as the primary design reference for **AKIF HR**.

Keep the professional white interface, green financial indicators and clean charts, but introduce AKIF's red branding subtly.

## **Additional prompt for Codex**

Attach your selected dashboard image alongside this prompt in Codex.

# AKIF HR — Updated Design and Development Requirements

Continue with the previous AKIF HRM project requirements, with the following mandatory changes.

## 1. Remove AI functionality

For the current version, completely exclude:

- AI HR assistant.
- AI director assistant.
- AI chatbot.
- AI-generated recommendations.
- OpenAI API integrations.
- AI-related menus and settings.

All salary calculations, analytics, scheduled reports and notifications must use deterministic business logic.

Keep the architecture extensible for future AI integration, but do not implement it now.

## 2. UI/UX design reference

Use the attached PayFlow dashboard image as the primary visual reference for the AKIF HR administration platform.

Closely follow its:

- Sidebar navigation.
- Dashboard layout.
- Financial summary cards.
- Typography.
- White backgrounds.
- Subtle borders and shadows.
- Donut charts.
- Bar charts.
- Employee tables.
- Status indicators.
- Search and filtering controls.
- Spacing and visual hierarchy.

The interface must look like a premium enterprise SaaS product, not a generic administrative template.

Replace all PayFlow branding with AKIF HR branding.

## 3. AKIF brand identity

Maintain the clean white and green appearance of the reference design, while introducing subtle red accents inspired by the AKIF Medical logo.

Use the following provisional color palette:

- Primary brand red: #C62828
- Dark red: #A6192E
- Soft red background: #FEF2F2
- Success green: #16A34A
- Warning orange: #F59E0B
- Main background: #F8F9FC
- Card background: #FFFFFF
- Primary text: #111827
- Secondary text: #6B7280
- Borders: #E5E7EB

If an official AKIF logo is available in the repository, extract its actual brand colors and use them instead.

Use red selectively for:

- AKIF branding.
- Primary action buttons.
- Selected sidebar items.
- Important notifications.
- Overdue tasks.
- Outstanding salary payments.
- Attendance violations.

Keep green for successful payments, completed tasks, positive financial indicators and approved requests.

Do not make the entire interface red. Maintain a balanced, professional medical corporate appearance.

## 4. Main dashboard

Create the following summary cards:

- Total employees.
- Employees present today.
- Monthly salary fund.
- Salaries paid.
- Outstanding salaries.
- Pending HR requests.

Below the summary cards, display:

- Salary breakdown donut chart.
- Monthly payroll dynamics.
- Attendance statistics.
- Salary expenses by department.
- Recent salary payments.
- Pending approvals.
- Employee performance.
- Upcoming shifts.

All statistics must come from the database.

## 5. Sidebar navigation

Use Uzbek Latin as the default language.

- Boshqaruv paneli
- Xodimlar
- Bo'limlar
- Davomat
- Ish jadvali
- Ish haqi
- Hisob-kitob varaqalari
- KPI
- Ta'til va arizalar
- Vazifalar
- Sifat nazorati
- Ishga qabul
- Hujjatlar
- Hisobotlar
- Sozlamalar

Support Russian as a secondary language.

## 6. Telegram employee experience

The Telegram bot must provide a simple, professional interface for all AKIF employees.

Main menu:

- 👤 Mening profilim
- 🕒 Davomat
- 💰 Ish haqim
- 📅 Ish jadvalim
- 📊 Mening KPI
- 📋 Vazifalarim
- 📝 Arizalar
- 📢 E'lonlar
- 📄 Hujjatlar
- ⚙️ Sozlamalar

Use a Telegram Mini App for detailed salary information, calendars, employee profiles and complex forms.

The Mini App must follow the same AKIF design system as the administration dashboard.

## 7. Development priorities

Prioritize functional development in this order:

1. Employee database and authentication.
2. Telegram Bot and Mini App.
3. Attendance and work schedules.
4. Salary calculation and payroll.
5. HR requests and approvals.
6. CEO and HR dashboards.
7. KPI and quality control.
8. Recruitment and employee documents.
9. Automated reports and notifications.
10. Security, testing and deployment.

Do not spend development time on AI functionality.

Build real, functional modules with persistent database records. All buttons, filters, forms, reports and approval workflows must work.

Use fictional data only in the clearly labeled demo environment.

Proceed with implementation using these updated requirements.

## **AKIF HR — Color palette**

**AKIF Red**

\#C62828

**Dark Red**

\#A6192E

**Success Green**

\#16A34A

**Soft Red**

\#FEF2F2

**Background**

\#F8F9FC

**Typography**

\#111827

## **Final platform structure**

# **AKIF HR**

Human Resource Management System

**Telegram Bot & Mini App**

All employees

**Web administration platform**

CEO, directors, HR, accountants and managers

**Central database**

Employees, salaries, attendance, KPIs and documents

Automated payroll and reporting

Complete HR department management

Role-based staff access

AI functionality excluded from V1

The exact AKIF red color is provisional until we use the original logo. Everything else should closely follow your selected design.