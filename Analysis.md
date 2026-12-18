# Source analysis — MultiAgentAI Task Manager

## Executive synthesis

The attached 14-page PDF is a **draft, approval-oriented delivery roadmap**, not a final software requirements specification or a production security design. Its central recommendation is a deliberately narrow first release: **one authenticated owner/operator, multiple company workspaces, and dependable task and note workflows**. The owner can see all active companies together or focus on one; company-owned records must still be authorized at the database/server layer, not merely hidden by the interface.

The roadmap explicitly defers employee/team logins, collaboration, AI, voice, calendar automation, reminders, projects, attachments, reports, and exports to later releases. Its 15-week schedule is indicative and depends on staffing, budget, sponsor, technical decisions, and security review. The approval request authorizes planning direction only—not spend, procurement, final technology, or a committed launch date.

I then extended the browser prototype into a **functional local full-stack MVP**. `index.html` remains the responsive interface; `app.py` provides a Flask JSON API; `schema.sql` creates the SQLite database. Account registration/login now verifies password hashes, writes use CSRF tokens, and workspace records are read and saved under the authenticated owner ID. This is a functional development build, not a public-production deployment: it does not yet have email verification/recovery, production WSGI hosting, managed backups, a hosted database, or PostgreSQL RLS. Configure deployment security and operations before exposing it to the internet.

## 1. Source and status

- **Document:** *Multi-Company Personal Management Platform — Project Development Roadmap* / *My Business Command Center*.
- **Prototype name:** **MultiAgentAI Task Manager**, renamed from the source concept's working title for this website package.
- **Type and status:** Project roadmap and approval proposal; draft for management review.
- **Issue date in the PDF:** 7 December 2026.
- **Length:** 14 pages, including a concept-to-roadmap traceability appendix.
- **Planning basis:** Indicative 15-week plan; resources and budget require approval.
- **Metadata intentionally incomplete:** document owner, business sponsor, technical approver, start date, organization/department, names, and sign-off fields are left for management to complete.

The source says the product concept is based on a separate feature presentation. This review uses the roadmap PDF supplied here; it does not assume that any unprovided source presentation or approved company standard is available.

## 2. Product definition and operating model

### Vision

One secure workspace for an owner to **capture → organize → execute → review** work across multiple businesses, without switching between disconnected tools.

### Initial workspaces and example activity

| Workspace | Activity represented in the source |
|---|---|
| **MarketPlusAI** | Software/IT development, website and app work, client follow-ups, development tasks, marketing and sales notes. |
| **Pure Reach Connect** | Digital services, client requirements, CRM/ERP/AI-related work, social content, service delivery. |
| **MetaX** | Team coordination activities, meeting planning, posters and announcements, member follow-ups, campaigns and events. |

“Team coordination” describes work to track. It does **not** authorize team-member accounts in the MVP. Release 1 is for one owner/operator; future memberships and roles require a separate approved release. Adding a company should be a product/data operation, not a code change.

Meetings have a deliberately modest treatment: Release 1 can use a **Meeting Notes** note category; Release 2 can add simple company-tagged calendar entries. A meeting-minutes workflow is not included.

## 3. Scope by release

### Release 1 — MVP

- Owner authentication (in a real product), profile/settings, and one owner identity.
- Create, edit, and soft-archive/restore companies.
- All-company dashboard and company-specific workspaces; persistent company selector.
- Persistent Quick Add task entry, with the active company as the default where applicable.
- Tasks: title, description, company, due date/time, priority, status; pinning; filters; completion; validated moves between companies.
- Notes: company tag, categories, pinning, and conversion to a linked task.
- Basic global search across tasks and notes.
- Dashboard counts derived from saved records and governed by the business rules below.
- Company-scoped authorization enforced outside the client interface.

**Explicitly out of the MVP:** team-member access, AI, voice, Kanban, calendar, reminders, projects/subtasks, attachments, complex recurrence, third-party CRM/ERP integration, and a native mobile application.

### Release 2 — Productivity

- Calendar month/week/day views, company colors, drag-and-drop rescheduling, simple meeting entries.
- Reminders (in-app and optional email), scheduled processing, retry handling, and delivery logs.
- Projects/subtasks, task checklists, and a Kanban-style board.
- Private file attachments.
- Core reports: task status, created vs. completed, overdue, completion rate, priority breakdown, and company workload comparison.
- Approved PDF/Excel exports; bounded simple recurrence only after schedule rules and edge cases are validated.

The prioritization table places projects/subtasks, basic calendar, private attachments, and core reports at P1; reminders, simple recurrence, and board/checklist/meeting/workload items at P2 or capacity-dependent; advanced recurrence exceptions and extensive exports at P3/fast-follow. Advanced automation, complex recurrence exceptions, meeting-minutes workflows, and broad integration scope need separate estimation.

### Release 3 — Scale

- Team invitations, company memberships, and role-based permissions.
- Comments and activity history; PWA/mobile improvements.
- AI task suggestions/summaries and voice-to-task, only after security, privacy, operating-cost, and business-value review.

## 4. MVP interaction and UX requirements

- Five MVP navigation destinations: **Dashboard, My Tasks, Companies, Notes & Ideas, Settings**. Calendar, Projects, Files & Links, and Reports appear only when their later-release capabilities exist.
- Persistent selector for **All Companies** or an active company. Context filters lists and creation defaults, but is only a convenience—not an access-control boundary.
- Switching companies must clear/refresh stale company-specific detail views.
- Global search initially covers tasks and notes; projects and files join when those capabilities are enabled.
- Premium SaaS direction: dark navy shell/sidebar with blue and cyan accents, clear type, low clutter, and responsive desktop/tablet/mobile behavior.
- The concept calls for Quick Add to remain available from any screen.

The prototype follows this navigation and visual direction. It includes a responsive sidebar, global search, workspace switching, and a persistent Quick Add action.

## 5. Domain model and critical security requirements

### Entities identified

- **User:** authentication identity, profile, account status.
- **Company:** `id`, `owner_id`, name, logo, color, status, creation time.
- **Task:** company, optional project and source-note references, title, description/checklist, due date/time, priority, status, pin state.
- **Note:** company, title, content, category, pin state, creation time.
- **Project:** company, name, dates, status, progress/milestones.
- **Meeting:** company, title, start/end, optional notes link.
- **Reminder:** company, linked record, scheduled time, status and delivery metadata.
- **Attachment:** company, linked record, private storage key, uploader and metadata.
- **Future membership:** company, user, role and membership status.

Detailed ER design, constraints, indexes, migrations, and retention rules are future architecture deliverables.

### Company isolation

- Every company-owned record must carry a non-null company reference and an explicit owner/future-membership relationship.
- With PostgreSQL, the recommendation is row-level security (RLS) on company-owned tables. Each read/write must authorize the authenticated owner for that company.
- Client filtering helps usability, but is **not** the security control. Validate inserts, updates, moves, exports, and deletes server-side.
- The future team model must use explicit memberships and roles; never infer access from a company ID or hidden control.
- Negative tests must deny cross-company reads, writes, deletes, moves, exports, and attachment access.

### Private attachment rules (Release 2)

Use private object storage; store company/entity/uploader metadata; authorize metadata before issuing short-lived signed URLs; apply the same checks to upload/download/delete/replace. A hard-to-guess path is not permission. Test URL and selector tampering.

### Note-to-task conversion

Create a task with `source_note_id`; copy only selected action-item content; keep the original note available and unchanged; make creation of the task and link transactional; prevent accidental duplicate conversion; and keep company association consistent unless the owner chooses another permitted company.

### Company archive behavior

Archiving is a **soft state**, not a cascade delete. Archived companies leave default selectors and dashboard summaries; their historical records remain available in an owner archive; new task creation is blocked until restore; restoring brings the same records back. Permanent deletion/retention needs separate approval.

The full-stack MVP implements an archive view for retained tasks and notes and validates that new task/company references belong to the authenticated owner. SQLite does not provide PostgreSQL RLS; before production, review the server authorization design, retention rules, and operational safeguards.

## 6. KPI and business-rule definitions

- **Open tasks:** status is neither Completed nor Deleted. In Progress and Overdue are subsets of Open; dashboards must not sum those overlapping categories as if they were disjoint. Archived-company treatment is separate.
- **Overdue:** incomplete task whose due date/time is earlier than current time in the owner's configured timezone. A date-only task becomes overdue after its due date ends in that timezone.
- **Today's tasks:** tasks due on the current local calendar date in the owner's configured timezone; date-only tasks count throughout that day; no-due-date tasks are excluded.
- **Completion rate (cohort):** tasks due in the selected period that are Completed as of period end divided by tasks due in that period, bounded to 0–100%. Show numerator and denominator. Report “completed in period” (throughput) and “created in period” separately. Exclude undated tasks from the rate and report them separately.
- **Company open-task count:** group open tasks by company; omit archived companies from the default active snapshot, but retain them in archive reporting.
- **Project progress:** choose either milestone completion or a documented task-based calculation before reporting.
- **Dashboard reconciliation:** counts should reconcile to persisted records at 100% in UAT. Cross-company negative authorization tests must all pass. Note conversion must preserve the source and link integrity. Numeric adoption, latency, availability, and service-level targets are still open decisions.

The prototype uses the configured timezone for “today” and overdue checks, treats date-only items as due through that day, keeps completed/in-progress/overdue counts distinct, and labels the prototype's data as local-only.

## 7. Delivery plan, gates, effort, and budget basis

| Phase | Indicative weeks | Main output / gate |
|---|---:|---|
| Initiation and discovery | 1–2 | Charter, stakeholder map, prioritized scope, SRS baseline, risk review. |
| Architecture and UX | 3–4 | Architecture decision record, data model, security approach, approved wireframes/prototype. |
| MVP implementation | 5–8 | Auth, companies, switching, Quick Add, dashboard, tasks, notes, search. |
| MVP hardening and UAT | 9–10 | Integration/security tests, fixes, UAT, production readiness, MVP release decision. **MVP live at Week 10.** |
| Productivity build | 11–13 | Approved Release 2 scope; QA embedded from Week 12. |
| Productivity QA and launch | 14–15 | Regression/UAT, deployment, handover for approved scope. |

Gates are proposed at the ends of Weeks **2, 4, 8, 10, 13, and 15**. The source explicitly rejects squeezing broad Release 2 testing into a single final QA week.

Capacity assumptions: two full-time full-stack developers; PM/coordinator plus BA function (combined or part-time); UX concentrated in Weeks 3–4; QA embedded, with heavier effort in Weeks 9–10 and 14–15; timely stakeholder review; no major integrations, AI, complex workflow engine, or native mobile in the estimate. If capacity is short, extend the schedule, reduce Release 2 scope, or add approved capacity—do not silently compress testing.

Indicative effort is approximately **49 person-weeks / 1,950 hours**: engineering 30, PM/analysis about 8, design about 3, QA about 8. The PDF gives an illustrative India-market ROM of roughly **₹4–10 lakh build**, **₹15,000–₹30,000 monthly operating costs**, and **10–15% contingency**, all explicitly non-binding planning aids to be replaced by approved quotes and a resource-loaded estimate.

## 8. QA, acceptance journeys, and top risks

### Minimum QA coverage

Authentication/session recovery; workspace switching and stale-state clearing; archive/restore; moves; direct API/storage authorization; task/note CRUD and validation; pinning and Quick Add defaults; transactional conversion and duplicate prevention; dashboard/date-rule reconciliation; private file validation; calendar/reminder timezone, delivery, retry, and bounded recurrence behavior in Release 2; responsive screens; regression and UAT.

### MVP acceptance journeys

1. Create three companies and see them in the selector.
2. A MarketPlusAI task appears in that workspace and all-company view, but not in Pure Reach Connect.
3. Quick Add uses the active company and its association is validated server-side.
4. Switching company changes the creation default and clears stale detail data.
5. Move a task; validate the target company and refresh both workspace views.
6. Deny a request for another company's record/attachment.
7. Convert a note; keep the note intact and link the task back to it.
8. Archive a company; remove it from active selectors, retain history, and block new tasks.
9. Reconcile overdue and completion metrics to the approved timezone and non-overlapping KPI rules.

### Top risks and mitigations

1. **Company isolation failure:** design RLS/server authorization first; secure storage policies; negative tests across every data path (technical lead).
2. **Scope/schedule pressure:** protect the MVP boundary, prioritize Release 2, monitor capacity weekly, and use change control (PM/sponsor).
3. **Reminder/file reliability:** specify scheduling semantics, retries/logs, authorization, failure/recovery tests (backend/QA).

Stakeholder availability, data-model rework, hosting constraints, and deployment readiness remain additional project risks.

## 9. Governance, decisions, and change control

Accountabilities include sponsor (priority/scope/funding/final approval), PM/coordinator (schedule/dependencies/RAID/change control/gates), BA/product owner (requirements/KPIs/acceptance), technical lead (architecture/security/quality), developers, QA, and IT/DevOps (environments/secrets/monitoring/backup/recovery).

Change control: log request/reason/requester → assess scope, effort, schedule, cost, architecture, security, and testing → identify what leaves the release → obtain sponsor and technical approval → update SRS, backlog, schedule, risk log, and release notes. An AI request arriving mid-MVP should not bypass this; assess data/privacy, cost, security, use case, and acceptance, then normally defer it to Release 3 unless it is essential and an approved trade-off exists.

Before implementation commitment, management must confirm: sponsor/product owner; project start and launch target; named roles and capacity; budget/procurement; technology and hosting after IT/security review; data classification/residency/retention/backup/recovery; final Release 2 scope; and numeric adoption/latency/availability/service targets. The roadmap's approval limitation is important: planning approval alone does not authorize spending, procurement, a final stack, or a committed production date.

## 10. Concept-to-roadmap traceability (Appendix A, all 16 slides)

| Concept slide | Requirement summary | Placement in the roadmap |
|---|---|---|
| 1 | Working title / website feature brief | Cover, headers, executive summary. |
| 2 | One dashboard, company spaces, personal capture/track/complete | Vision, operating model, releases. |
| 3 | MarketPlusAI, Pure Reach Connect, MetaX; add-company action | Initial workspaces; company creation is a product operation. |
| 4 | Nine-item navigation concept | Five MVP destinations; later destinations enabled with their release. |
| 5 | KPI tiles, company snapshot, Today/Upcoming, persistent Quick Add | Dashboard and KPI rules; Quick Add in scope. |
| 6 | Task form and actions: project/checklist/due/priority/status/reminder/file/Kanban/pin/move/repeat/subtask/comments | MVP: task basics, pin, Quick Add, validated move. Release 2: Kanban/checklist/reminder/recurrence. Release 3: comments. |
| 7 | Quick notes, company tag, pin, six categories, action item → linked task | Release 1 notes and transactional conversion. |
| 8 | Calendar views, company colors, rescheduling, reminders, recurrence | Release 2; bounded scope and QA. |
| 9 | Projects, milestones, file uploads/links, credential guidance | Release 2 project/attachment model; credentials are not a product feature. |
| 10 | Reports, time filters, PDF/Excel export | Release 2 reports/approved exports; extensive exports may fast-follow. |
| 11 | Premium navy/blue/cyan, mobile-first, global search | UX direction and responsive acceptance; MVP search covers tasks/notes. |
| 12 | Owner first; team later; TLS, password/session security, backups, audit, private files | Owner MVP; security controls and later team scope. |
| 13 | Capture → Organize → Execute → Review | Product vision/workflow. |
| 14 | MVP → Productivity → Scale; voice-to-task | Releases 1–3; voice is Release 3. |
| 15 | Company, Task, Note, Project, Reminder, Attachment, User, Role | Enriched domain model, including source-note link and meeting entry. |
| 16 | One login, one workspace, one clear plan | Product positioning. |

## 11. Current full-stack implementation

### Frontend

The premium responsive dark-navy/blue/cyan interface remains a self-contained `index.html` using HTML, CSS, vanilla JavaScript, and inline SVGs. It includes the dashboard, company switcher, company/task/note workflows, global search, Settings, Quick Add, account forms, and mobile layouts. Browser local storage is used only for the optional remembered email; business records are fetched from the server.

### Backend and persistence

- **Flask/Python API:** serves the page and `/api/*` routes. Run locally through `python app.py` or the launcher scripts.
- **SQLite schema:** `users`, `companies`, `tasks`, and `notes`, with indexes, checks, owner/company foreign keys, and a unique note-to-task source link.
- **Password/auth:** Werkzeug scrypt hashes; the raw password is never returned. Signed Flask session cookie is `HttpOnly`, `SameSite=Lax`, and can be marked `Secure` by deployment config.
- **CSRF:** each unsafe API method requires a token from the signed session.
- **Owner separation:** API derives owner ID from the authenticated session, scopes database reads/writes to that owner, validates every company reference, and uses database foreign keys/checks. SQLite itself does not provide PostgreSQL RLS.
- **Workspace API:** `GET /api/bootstrap` loads the owner's workspace; `PUT /api/workspace` validates and commits the owner's full snapshot in one transaction. This is intentionally simple for a single-owner MVP. Replace it with resource-level CRUD and revision/conflict checks before large datasets or collaboration.
- Other routes: register, login, demo session, logout, password-recovery message, health, JSON export, sample-data reset.
- **Tests:** `tests/test_app.py` covers registration/login, scrypt hashing, CSRF, two-account isolation, workspace save/validation, duplicate registration, and generic failed-login behavior.

### What is not finished for public production

Password reset currently explains that email delivery is not configured; it sends no reset email. There is no email verification, MFA, third-party identity provider, PostgreSQL RLS, managed database, automatic backups/restore, centralized audit/logging, managed rate limiter, production WSGI server config, or real hosting/deployment pipeline. The built-in Flask server and default demo route are for local development/evaluation only: set `COOKIE_SECURE=1`, use a strong `SECRET_KEY`, disable demo access, deploy behind HTTPS with a production WSGI server, and configure backups before production.

Calendar, reminders, projects, subtasks, checklists, Kanban, private file attachments, reports/PDF/Excel exports, integrations, AI, voice, team roles, and native/PWA scope remain later-release work. The JSON export is a data backup, not the roadmap's reporting/export feature.
