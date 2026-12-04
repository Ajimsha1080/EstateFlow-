# EstateFlow AI

**Turn every property enquiry into a qualified lead and booked viewing — automatically.**

EstateFlow AI is an all-in-one AI sales and automation platform built for real estate teams in Dubai. Instead of juggling spreadsheets, disconnected chatbots, manual WhatsApp follow-ups, and separate calendars, your entire team works from one connected system where every customer interaction, AI decision, and automation step is recorded and inspectable.

> **Portfolio demonstration build.** All listings, buildings, and customers are fictional; seeded records are labelled **DEMO DATA**.

---

## Why teams use EstateFlow AI

Real estate teams lose deals in the first five minutes—not from lack of leads, but from slow replies, scattered tools, and manual follow-up.

| Without EstateFlow AI | With EstateFlow AI |
|---|---|
| Enquiries wait hours for a manual reply | **Instant AI response** grounded in your live property inventory |
| Generic chatbots invent prices or availability | **Zero hallucination on listings** — recommendations come strictly from your database with clear match reasons |
| Leads sit unprioritized in spreadsheets | **Automatic scoring & routing** assigns the right agent by workload |
| WhatsApp follow-ups are forgotten or non-compliant | **Consent & 24-hour window enforcement** built into every automated message |
| No visibility into what AI or automations did | **Full audit trail** — inspect every tool call, workflow step, timing, and outcome |

### How a customer goes from first message to booked viewing

```mermaid
flowchart LR
    A["1. Buyer Enquiry<br/>Web AI or WhatsApp"] --> B["2. Smart Extraction<br/>Location · Beds · Budget"]
    B --> C["3. Live Matching<br/>Real DB listings + reasons"]
    C --> D["4. Lead & Routing<br/>Auto-scored &amp; assigned"]
    D --> E["5. Workflow Automation<br/>Follow-up &amp; viewing booked"]
    E --> F["6. Live Analytics<br/>Conversion &amp; ROI tracked"]
```

One database, one event bus, and one audit trail power **eleven connected modules**: Overview, AI Assistant, Lead Management (CRM), Property Management, WhatsApp Automation, Automation Studio, AI Marketing Studio, Appointments, Analytics & Reports, Integrations, and Settings.

---

## Contents
- [Why teams use EstateFlow AI](#why-teams-use-estateflow-ai)
- [Quick start](#quick-start)
- [Guided demo (10 steps)](#guided-demo)
- [Demo mode vs live mode](#demo-mode-vs-live-mode)
- [Architecture](#architecture)
- [Modules](#modules)
- [Connecting live services](#connecting-live-services)
- [Security](#security)
- [Testing](#testing)
- [Project layout](#project-layout)
- [Verification status & known limitations](#verification-status--known-limitations)

---

## Quick start

### Option A: Docker Compose (Postgres + Redis + API + web)

```bash
cp .env.example .env            # defaults run in demo mode; set JWT_SECRET for anything shared
docker compose up --build
# with the optional n8n engine:
docker compose --profile n8n up --build
```

| Service | URL |
|---|---|
| Web app | http://localhost:3000 |
| API + OpenAPI docs | http://localhost:8000/docs |
| n8n (profile `n8n`) | http://localhost:5678 |

The API container runs `alembic upgrade head` and seeds the demo workspace on start. Seeding is idempotent.

### Option B: local development (no Docker)

**Backend** (Python 3.12+). SQLite is fine for local work; Postgres is the production target.

```bash
cd backend
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DATABASE_URL=sqlite:///./dev.db              # or a postgresql+psycopg:// URL
alembic upgrade head
python -m app.seed                                   # --reset to recreate demo data
uvicorn app.main:app --reload --port 8000
```

**Frontend** (Node 20+)

```bash
cd frontend
npm install
BACKEND_URL=http://localhost:8000 npm run dev        # proxies /api/* to the backend
```

Open http://localhost:3000.

### Demo accounts

There is no sign-in screen in the demo: opening the app signs you straight into the demo workspace as the admin (`DEMO_AUTO_LOGIN=true`, always off when `ENVIRONMENT=production`, and limited to the seeded demo workspace). To try another role, use **Sign out** in the sidebar, which shows the account picker. Every account uses the password **`EstateFlow2026!`**.

| Role | Email | Can |
|---|---|---|
| Admin | `layla.haddad@estateflow.demo` | everything, incl. users & workspace |
| Manager | `omar.siddiqui@estateflow.demo` | approve content, configure workflows, test integrations, audit log |
| Agent | `priya.nair@estateflow.demo` | work leads, properties, chats, viewings; run workflows |
| Viewer | `daniel.costa@estateflow.demo` | read-only |

A second workspace (`admin@isolation.demo`) exists only to prove tenant isolation: none of its data is reachable from the demo workspace.

---

## Guided demo

Click **Guided demo** in the top bar for a checklist of these steps. Progress is saved in your browser.

1. Open **AI Assistant**.
2. Send *â€œI need a 2-bedroom apartment in Dubai Marina with a budget of AED 2 million.â€*
3. The right panel shows the structured extraction: location, bedrooms, budget, intent and what's still missing.
4. Recommendations are **real listings from the database**, each with its match reasons (EF-DM-1001/1002/1003).
5. Reply *â€œI'm Sarah Thompson, +971 50 555 1234â€*. A lead is created and auto-qualified, with a score breakdown, and an agent is assigned by workload.
6. Open the lead in **Lead Management**: score breakdown, AI summary, activity timeline, duplicate detection.
7. In **Automation Studio**, run **New Lead Automation** on that lead.
8. Open the run to see each step, its status (`success` / `simulated` / `failed`), its timing and its payloads. Failed runs can be retried.
9. In **AI Marketing Studio**, generate an Instagram caption (EN or AR). It is saved as a draft for manager approval.
10. In **Analytics & Reports**, switch scope to **Recorded only** to see just what you created, with seeded demo history excluded.

---

## Demo mode vs live mode

With no credentials the platform still works end to end. Each integration switches to live independently once its environment variables are set, and the UI always shows which mode is active.

| Capability | Without credentials (demo) | With credentials (live) |
|---|---|---|
| AI (assistant, summaries, marketing) | Deterministic, database-grounded templates and hashing embeddings; labelled *deterministic demo mode* | Gemini or OpenAI with JSON-schema structured output and real embeddings. Failures surface as errors and are **never** replaced by canned text |
| WhatsApp | Customer simulator runs the real inbound pipeline; outbound messages are stored with status **`simulated`**, never shown as delivered | WhatsApp Business Cloud API: signed webhook, sends, delivery/read receipts, template messages outside the 24-hour window |
| Workflows | In-process runner, labelled *local runner (simulation)* | Dispatched to n8n with signed webhooks; n8n calls back step by step |
| Email | Recorded as `simulated` | Sent via SMTP |
| Google Sheets / HubSpot | Reported as not configured | Connection test only (no data sync) |

CRM writes are always real: scoring, assignment, statuses, appointments and content drafts.

---

## Architecture

```
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ Next.js 16 (App Router, TS, Tailwind 4) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚ 11 modules Â· login Â· guided demo Â· RBAC-aware UI Â· /api/* rewrite â†’ FastAPI (same origin)   â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                               â”‚ httpOnly JWT cookie
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ FastAPI (Pydantic v2) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚ routes: auth Â· properties Â· leads Â· assistant Â· whatsapp Â· workflows Â· marketing Â·          â”‚
â”‚         appointments Â· dashboard/analytics Â· integrations Â· users/settings/audit           â”‚
â”‚ services:                                                                                    â”‚
â”‚   ai/provider â”€â”€ Mock | Gemini | OpenAI  (structured output, embeddings)                    â”‚
â”‚   assistant â”€â”€â”€ extract â†’ merge state â†’ tools (search_properties, retrieve_knowledge,       â”‚
â”‚                 upsert_lead, request_viewing, handoff) â†’ grounded reply + guard             â”‚
â”‚   property_search â”€â”€ SQL filters + cosine re-rank + labelled "close alternatives"          â”‚
â”‚   automation â”€â”€ event bus â†’ WorkflowExecution â†’ local runner | n8n (HMAC-signed)            â”‚
â”‚   whatsapp â”€â”€â”€â”€ Cloud API, 24h window, consent, status tracking, handoff                   â”‚
â”‚   leads/scoring/duplicates Â· appointments (GST, conflicts) Â· marketing Â· analytics         â”‚
â”‚ middleware: request id Â· security headers Â· JSON logs w/ redaction Â· rate limits           â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
       PostgreSQL (SQLAlchemy 2 + Alembic)   Redis (rate limits)       n8n Â· Meta Â· SMTP Â· LLMs
```

**Event-driven automation.** Domain events (`lead.created`, `lead.qualified`, `requirement.created`, `viewing.requested`, `property.created`, `schedule.daily`) create `workflow_executions` rows inside the same transaction. A SQLAlchemy `after_commit` hook dispatches them to a worker pool, so a workflow never runs against uncommitted data. Every step is recorded as `{name, status, detail, output, duration_ms}`.

**The n8n contract.** The API POSTs a signed payload (`X-EstateFlow-Signature: sha256=HMAC(body)`) to `N8N_WEBHOOK_BASE_URL/<path>`. The n8n workflow verifies it, then calls `POST /api/v1/automation/n8n/actions/{action}` once per step (also signed). The business logic stays in the API, where it is tested and tenant-scoped, while n8n orchestrates. Finally n8n posts to `/automation/n8n/executions/{id}/complete`. Import the workflows from [`n8n/workflows/`](n8n/workflows). They are generated from the backend's definitions by `python n8n/generate_workflows.py`, so the two can't drift apart.

**Data model** (Alembic migration `0001`): `workspaces, users, properties, leads, conversations, messages, appointments, workflows, workflow_executions, generated_content, integrations, activities, audit_logs, knowledge_chunks`. Every business table carries `workspace_id`, and demo rows carry `is_demo` so analytics can separate measured results from seed data.

### Automation flow

```mermaid
flowchart TD
    A["Domain Event<br/>lead.created Â· lead.qualified Â· requirement.created<br/>viewing.requested Â· property.created Â· schedule.daily"] --> B["emit() in same DB transaction<br/>creates WorkflowExecution row"]
    B --> C["SQLAlchemy after_commit hook<br/>dispatches execution_id to worker pool"]
    C --> D{"resolve_engine(workflow)<br/>local | n8n | auto"}

    D -- "local_simulation" --> E["In-process runner<br/>executes step handlers"]
    E --> F["Records step logs<br/>{name, status, detail, output, duration_ms}"]

    D -- "n8n" --> G["POST signed payload<br/>X-EstateFlow-Signature: sha256=HMAC(body)<br/>to N8N_WEBHOOK_BASE_URL/&lt;path&gt;"]
    G --> H["n8n verifies signature &amp;<br/>orchestrates workflow steps"]
    H --> I["POST /api/v1/automation/n8n/actions/{action}<br/>(signed callback per step)"]
    I --> J["POST /api/v1/automation/n8n/executions/{id}/complete"]
    J --> F
```

**How it works end to end:**

1. **Event emission (transactional):** When a CRM, assistant, WhatsApp, or scheduler action occurs, `emit()` inserts a `WorkflowExecution` record in the *same* database transaction. If the transaction rolls back, the workflow never runs.
2. **Post-commit dispatch:** A SQLAlchemy `after_commit` listener on `SessionLocal` submits the `execution_id` to a background worker pool so workflows never read uncommitted data.
3. **Engine resolution:** Each workflow can be set to `auto`, `local`, or `n8n`. In `auto` mode, the backend dispatches to **n8n** whenever `N8N_WEBHOOK_BASE_URL` is configured, and falls back to the **local simulation** runner otherwise.
4. **Shared business logic:** Both engines execute the exact same backend step handlers (`analyze_lead`, `score_and_save`, `assign_agent`, `notify_agent`, etc.). With `n8n`, orchestration lives in n8n while every step calls back into the FastAPI action endpoints with an HMAC-SHA256 signature.
5. **Observability & retries:** Every step records `{name, status, detail, output, duration_ms}` on the `WorkflowExecution` row, visible in **Automation Studio** with one-click retry on failed runs.

| Workflow | Trigger Event | Steps |
|---|---|---|
| **New Lead Automation** | `lead.created` | AI summary â†’ score & qualify â†’ assign agent â†’ notify agent |
| **WhatsApp Follow-up** | `lead.qualified` | Generate message â†’ check consent & 24h window â†’ send via Cloud API â†’ record status |
| **Property Matching** | `requirement.created` | Search inventory â†’ rank matches â†’ send recommendations |
| **Appointment Automation** | `viewing.requested` | Check available slots â†’ confirm booking â†’ send confirmation â†’ notify agent |
| **Marketing Content Automation** | `property.created` | Generate description â†’ social captions â†’ video script (saved as drafts) |
| **Daily Report** | `schedule.daily` | Aggregate workspace KPIs â†’ compile summary â†’ deliver report |

---

## Modules

| Module | Highlights |
|---|---|
| **Overview** | KPIs, lead trend, sources, pending tasks, recent conversations and workflow runs, all computed from DB queries |
| **AI Assistant** | Requirement extraction, multi-turn state, DB-grounded recommendations with reasons, RAG over a knowledge base (DLD fees, Golden Visa, mortgages, Ejariâ€¦), lead creation and qualification, viewing requests, human handoff, a reasoning panel showing tool calls |
| **Lead Management** | Table + drag-and-drop pipeline (New â†’ Contacted â†’ Qualified â†’ Viewing Scheduled â†’ Negotiation â†’ Converted/Lost), explainable scoring, auto-assignment, duplicate detection & merge, CSV import/export, AI summary, timeline |
| **Property Management** | CRUD, search/filter/sort, AI description drafts (reviewed before saving), similar listings, linked marketing content |
| **WhatsApp Automation** | Webhook verification + signature check, inbound processing, AI replies, recommendations, lead capture, delivery status, take-over / return to AI, approved templates, 24-hour window enforcement, customer simulator |
| **Automation Studio** | Six workflows (New Lead, WhatsApp Follow-up, Property Matching, Appointment, Marketing Content, Daily Report): enable/disable, engine choice, manual runs, execution history with step timeline, errors, retry, webhook configuration, templates |
| **AI Marketing Studio** | Description, Instagram, LinkedIn, Facebook, video script, email, SEO; tone; English/Arabic (RTL); draft â†’ approve/reject; copy-to-clipboard. Nothing is auto-published |
| **Appointments** | Week calendar and list (GST), booking with conflict and business-hours checks, reschedule, reassign, complete/no-show/cancel, confirmation via the Appointment workflow |
| **Analytics & Reports** | Date range, *All* vs *Recorded only* scope, acquisition, qualification and conversion, recommendations, follow-ups, viewing conversion, workflow success/failure, conversation volume, content production, CSV export |
| **Integrations** | Gemini, OpenAI, WhatsApp, n8n, PostgreSQL, SMTP, Google Sheets, HubSpot: whether each env var is present (never its value), live connection tests, last success, last error |
| **Settings** | Workspace, users & roles (admin), AI configuration, audit log (manager+) |

---

## Connecting live services

Set variables in `.env` (see [`.env.example`](.env.example)) and restart the API. Then use **Integrations â†’ Test connection**.

**Gemini / OpenAI.** Set `AI_PROVIDER=gemini` with `GEMINI_API_KEY`, or `AI_PROVIDER=openai` with `OPENAI_API_KEY`. Property embeddings are recomputed automatically when the embedding model changes.

**WhatsApp Business Cloud API**
1. In Meta for Developers, create an app with the WhatsApp product. Note the phone number ID, a permanent access token, and the app secret.
2. Set `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN` (any string you choose) and `WHATSAPP_APP_SECRET`.
3. Set the webhook URL to `https://<public-host>/api/v1/webhooks/whatsapp` with the same verify token, and subscribe to `messages`.
4. Optional: `WHATSAPP_FOLLOWUP_TEMPLATE` is an approved template used when the 24-hour service window is closed.

Inbound POSTs without a valid `X-Hub-Signature-256` are rejected.

**n8n**
1. Run `docker compose --profile n8n up`, or use your own n8n with `NODE_FUNCTION_ALLOW_BUILTIN=crypto`, `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` and `N8N_SHARED_SECRET` set.
2. Import the six files in `n8n/workflows/` and activate them.
3. On the API, set `N8N_WEBHOOK_BASE_URL=http://n8n:5678/webhook`, `N8N_SHARED_SECRET=<same secret>` and `API_BASE_URL` to a URL n8n can reach.

Automation Studio switches to *Execution engine: n8n*. Per workflow you can force `n8n`, force `local`, or leave it on `auto`.

**SMTP.** Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` and `SMTP_FROM`.

---

## Security

- **Auth:** PBKDF2-SHA256 (310k iterations) password hashing; HS256 JWT in an httpOnly, `SameSite=Strict` cookie, with Bearer tokens also accepted. In production the API refuses to start with a weak `JWT_SECRET`.
- **RBAC:** viewer < agent < manager < admin, enforced on every route.
- **Tenant isolation:** every query is scoped by `workspace_id`, and cross-workspace IDs return 404. This is covered by tests.
- **Secrets:** read only from the environment. They are never returned by the API (Integrations reports presence booleans only), and logs pass through a redaction filter.
- **Webhooks:** Meta `X-Hub-Signature-256` and n8n HMAC-SHA256 are checked with constant-time comparison. Duplicate WhatsApp message IDs are ignored.
- **Rate limiting:** on login, AI and webhook endpoints. Redis-backed when `REDIS_URL` is set, otherwise in memory.
- **Validation:** Pydantic models on every request body, with consistent `{"detail", "errors":[{field,message}]}` responses.
- **Audit log:** logins, CRUD, exports, sends, approvals and configuration changes, with user and IP.
- **Headers:** `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` and `Permissions-Policy` on both the API and the web app (no CSP yet).

---

## Testing

```bash
cd backend && pytest -q          # 31 tests: auth, RBAC, tenant isolation, CRUD, duplicates, CSV,
                                 # assistant flows, RAG, WhatsApp webhook signatures & 24h rule,
                                 # workflows, retries, n8n signing & dispatch ordering, analytics scope
cd frontend && npm run lint && npx tsc --noEmit && npm run build
```

---

## Project layout

```
backend/
  app/api/routes/        REST endpoints (OpenAPI at /docs)
  app/services/          domain logic: assistant, ai/provider, automation, whatsapp, leads, â€¦
  app/models/            SQLAlchemy models
  app/schemas/           Pydantic request/response models
  alembic/               migrations
  app/seed.py            demo workspace (Dubai listings, leads, history)
  tests/
frontend/
  src/app/(app)/         the 11 modules
  src/components/        app shell, shared UI, forms
  src/lib/               API client, formatting, chart palette
n8n/
  workflows/*.json       importable n8n workflows (generated)
  generate_workflows.py
docker-compose.yml Â· .env.example
```

---

## Verification status & known limitations

Stated plainly, so nobody mistakes what was demonstrated:

- **Verified in this build:** backend test suite (31 passing); frontend lint, typecheck and production build; every page rendered in headless Chrome with no console errors; the guided-demo flow driven end to end through the web proxy (SQLite).
- **n8n:** the generated workflows were run through a harness that executes their Code nodes the way n8n does, against an API in n8n mode. All six workflows completed and a forged signature was rejected. They have **not** yet been imported into a real n8n instance. The signature check prefers the Webhook node's raw body and falls back to the API's compact JSON.
- **Docker Compose:** the Dockerfiles and compose file are written, but Docker wasn't available on the machine used to build this, so `docker compose up` has not been run here.
- **Live external APIs (Gemini, OpenAI, WhatsApp, SMTP)** are implemented against their documented APIs but were not called with real credentials during development. Without credentials the UI says so rather than pretending.
- **Google Sheets / HubSpot** offer connection tests only; no data sync.
- The scheduler for the Daily Report runs in the API process (single instance). For multiple replicas, move it to n8n's Cron trigger or a dedicated worker.
