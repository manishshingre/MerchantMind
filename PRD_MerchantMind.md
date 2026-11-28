# PRD: MerchantMind — AI Business Partner for Paytm Merchants (not to be used)

| | |
|---|---|
| **Hackathon** | Paytm Build for India AI Hackathon — Track 1: Merchant Growth AI |
| **Track brief** | "Build the AI business partner for every Paytm merchant. Think beyond payments; identify opportunities where AI can become a trusted business copilot for millions of merchants." |
| **Version** | 1.0 (hackathon MVP) |
| **Status** | Ready to build |
| **Reference code** | `engine_poc.py` (runnable proof of concept of the decision engine, synthetic data) |

> **Honesty note.** All merchant numbers in this document (ticket size, margins, response rates) are **synthetic assumptions** used to demonstrate the method. The hackathon prototype runs on a synthetic transaction generator unless Paytm provides sandbox data. Paytm-specific integrations (Soundbox, offers, notification APIs) are shown as **integration points to be mocked**, not as confirmed available APIs.

---

## 1. Problem Statement

**Small merchants have transaction data but no analyst.** A café owner sees money coming in, but not that Tuesday 3–5 pm is 60% below her own average, who her lapsed customers are, or which discount would actually make money. Discounting by gut feel often loses margin (discounts given to people who would have come anyway), and most merchants never measure whether an offer worked.

**Problem statement (one line):**
> *How might we turn every merchant's Paytm transaction stream into a trusted AI business partner that spots slow periods, proposes a profitable and guard-railed offer, asks the merchant for approval, executes it, and proves whether it worked?*

**Why now / why Paytm:** Paytm sees each merchant's payments at transaction level (timing, ticket size, repeat customers), owns the merchant touchpoints (app, Soundbox, QR) and the customer touchpoints (Paytm app). That is exactly the data and distribution an offer-optimisation agent needs.

## 2. Goals, Non-goals, Success Metrics

### Goals
1. **Detect** slow slots per merchant from transaction history (not generic "afternoons are slow").
2. **Recommend** one specific, profitable offer (depth, audience, slot) with an uncertainty range and a cost cap.
3. **Human-in-the-loop:** nothing reaches customers without merchant approval (or a pre-agreed autopilot envelope).
4. **Act:** notify the merchant, activate the offer, message the audience.
5. **Prove:** measure true incremental uplift with a control, not just "sales went up".
6. **Learn:** every campaign improves the next recommendation.
7. **Interact:** dashboard + conversational "Ask your partner".

### Non-goals (MVP)
- Real money movement, real customer messaging, real Paytm production data.
- Inventory / supplier management, lending products (possible later extensions).
- Fully autonomous discounting without merchant consent.

### Success metrics
| Level | Metric | MVP target (on synthetic data) |
|---|---|---|
| Product | Share of recommendations approved by merchant | ≥ 50% in demo cohort |
| Business | Incremental profit per approved campaign | > 0 with 95% CI above 0 |
| Business | Incremental transactions in target slot | measured vs control, reported with CI |
| ML | Slow-slot detection precision (vs planted dips in synthetic data) | ≥ 90% |
| ML | Forecast WAPE per hour-of-week | ≤ 25% |
| Bandit | Cumulative regret vs random offers | ≥ 5× lower after 300 rounds (POC: ~10×) |
| LLM | Numeric fidelity: every number in LLM text appears in tool output | 100% (validator-enforced) |
| UX | Time from alert to approve | < 30 seconds |

## 3. Users

| Persona | Needs | Pain |
|---|---|---|
| **Rohan, café owner (primary)** — 1 outlet, uses Paytm QR/Soundbox, speaks Marathi/Hindi/English, no analytics skill | Simple, trustworthy suggestions with a clear "why" and "how much will it cost me" | Slow afternoons, discounts that don't pay back |
| **Meera, kirana/pharmacy owner** | Repeat-customer win-back, festival-time stocking tips | Lapsed customers she can't identify |
| **Paytm merchant ops (secondary)** | Scalable, auditable AI with controls | Risk of AI mis-promising, compliance |

**Jobs to be done:** "Tell me where I'm losing sales and what to do about it, in my language, without making me do maths."

## 4. Scope

### MVP (must build for the hackathon)
- Synthetic transaction generator (≥ 3 merchant types, 8+ weeks, hourly).
- Slow-slot detection (seasonal baseline) + live "today vs forecast" view.
- Customer segments (RFM) incl. lapsed audience.
- Offer optimiser with Monte-Carlo expected profit, P10/P90 and guardrails.
- LLM agent: insight narration, offer copy (EN/HI/MR), ask-your-business Q&A with tools, policy check.
- Approval inbox with Approve / Edit / Reject; mock notification (in-app toast + Telegram/WhatsApp-style mock).
- Campaign simulation with control days + uplift measurement (switchback).
- Dashboard: Today, AI Inbox, Campaigns, Ask Partner, Guardrails; **demo clock** to fast-forward the day.

### Stretch
- Contextual bandit (Thompson) across merchants with category priors.
- Voice approval via Soundbox ("Haan bolein").
- Weather/holiday signals; combo/bundle offers; autopilot mode inside a pre-approved envelope.

## 5. User Stories & Acceptance Criteria

| ID | Story | Acceptance criteria |
|---|---|---|
| US-1 | As a merchant I see today's sales vs forecast per hour | Chart updates live (demo clock); slow slot shaded; forecast band shown |
| US-2 | I get an alert when a slot is predicted/seen to be slow | Alert created ≥ 60 min before slot start; includes slot, usual vs expected txns |
| US-3 | I see one recommended offer with expected result and cost | Card shows depth, audience size, expected incremental txns, profit P10–P90, max discount cost |
| US-4 | I can ask "why this offer?" | LLM answer cites only numbers from the tool payload; shows assumptions |
| US-5 | I approve, edit (depth, slot, audience, budget) or reject | State persisted; audit-log entry written; edit re-runs optimiser |
| US-6 | Customers get my offer only after approval | No send event exists without an `approved` record (tested) |
| US-7 | I see campaign results with confidence | Uplift vs control with 95% CI and profit; "inconclusive" shown when CI spans 0 |
| US-8 | I set guardrails | Max discount, margin floor, max daily budget, quiet hours, channels; optimiser never violates them |
| US-9 | I can ask free-form questions | "Which day is slowest?", "Who stopped coming?" answered via tools |
| US-10 | Language | Offer copy + alerts available in EN/HI/MR |

## 6. Solution Approach — the closed loop

```
 SENSE ──► DIAGNOSE ──► PROPOSE ──► APPROVE ──► ACT ──► MEASURE & LEARN
 (ML)      (ML+LLM)     (ML+LLM)    (HUMAN)     (SYSTEM)   (ML)
   ▲                                                          │
   └────────────── posterior updates, new baselines ◄─────────┘
```

**Design principle:** *Deterministic models decide; the LLM explains, words and orchestrates.* Numbers never come from the LLM.

## 7. System Architecture

```
┌─────────────┐   ┌──────────────────┐   ┌─────────────────────┐   ┌────────────────┐   ┌──────────────────┐
│ DATA SOURCES│   │ INGEST & STORE   │   │ INTELLIGENCE ENGINE │   │ AI AGENT LAYER │   │ HUMAN + ACTION   │
│ txn feed    │──►│ FastAPI consumer │──►│ forecast+slow slots │──►│ orchestrator   │──►│ approval inbox   │
│ merchant    │   │ hourly aggregates│   │ RFM/KMeans segments │   │ narrator       │   │ notify merchant  │
│ customers#  │   │ feature store    │   │ offer optimiser (MC)│   │ copywriter     │   │ activate offer   │
│ weather/hol.│   │ DuckDB/Postgres  │   │ Thompson bandit     │   │ Q&A (tools)    │   │ message customers│
│ synthetic   │   │ Redis, audit log │   │ switchback measure  │   │ policy checker │   │ dashboard        │
└─────────────┘   └──────────────────┘   └─────────────────────┘   └────────────────┘   └──────────────────┘
                              ▲                                                                   │
                              └──────────────── feedback: outcomes + merchant decisions ◄─────────┘
```

### Components
| Component | Responsibility | Tech |
|---|---|---|
| `ingest` | Consume txn events (webhook/stream or generator), validate, write | FastAPI, pydantic |
| `store` | Hourly aggregates, customer features, decisions, audit | DuckDB (MVP) → Postgres; Redis for live state |
| `engine` | Forecast, slow-slot, segments, optimiser, bandit, measurement | pandas, numpy, scikit-learn, statsmodels/LightGBM |
| `agent` | LLM orchestration with tool-calling, prompt templates, validators | Claude API (or any tool-calling LLM) |
| `workflow` | State machine: `detected → proposed → pending_approval → approved/rejected → live → measured` | Python state machine + DB |
| `notify` | Merchant + customer messaging (mocked adapters) | Adapter pattern: in-app / Telegram / WhatsApp / SMS / Soundbox |
| `web` | Dashboard | Next.js + Tailwind + Recharts (fallback: Streamlit) |
| `sim` | Synthetic data + demo clock + campaign simulator | numpy |

## 8. Algorithms — what runs where

| # | Stage | Algorithm | Why this choice | LLM? |
|---|---|---|---|---|
| A1 | Demand baseline per hour-of-week | Exponentially-weighted seasonal mean (half-life 3 wks); upgrade: LightGBM Poisson with hour, dow, holiday, weather, payday | Robust with few weeks of data; explainable; cheap for millions of merchants | No |
| A2 | Slow-slot detection | Slot index = baseline / median of open hours that day; slow if index < 0.6 for ≥ 2 consecutive hours; real-time z-score of actual vs forecast for same-day dips | Merchant-specific, not generic | No |
| A3 | Capacity / headroom | P95 of historic hourly txns × slot hours − baseline | Caps unrealistic uplift | No |
| A4 | Customer segmentation | RFM + K-Means (k=4–5): regulars, new, lapsed (30d+), high-ticket, nearby-occasional | Interpretable audiences | LLM *names/describes* segments |
| A5 | Response model | Saturating curve: `inc = N_aud · p_max · (1 − e^(−k·d))`, with uncertain `p_max`, `k` | Diminishing returns on discount; uncertainty is explicit | No |
| A6 | Offer optimiser | Monte-Carlo (4,000 draws) expected incremental profit over a grid of offers; guardrails filter; tie-break to cheaper offer | Transparent, auditable, shows P10–P90 | No |
| A7 | Contextual bandit | Thompson sampling over offer arms; context = category, slot, segment; reward = measured incremental profit; priors from category | Learns merchant-specific response; safe exploration within guardrails | No |
| A8 | Causal measurement | Switchback: randomise offer on/off by day within eligible days; difference in slot txns + bootstrap 95% CI | Avoids "sales went up anyway" fallacy | No |
| A9 | Language generation | LLM | Where language is the product | **Yes** |
| A10 | Orchestration / Q&A | LLM with tool-calling | Flexible questions | **Yes** |

### Key formulas (implemented in `engine_poc.py`)

```
Slot index        = baseline_hour / median(baseline_open_hours_that_day)
Incremental txns  = min( N_aud · p_max · (1 − exp(−k·d)),  headroom )
Cannibalisation   = Q0 · share_in_audience · redeem_rate          # people who'd have come anyway
Incremental profit= Inc · T · (m − d)  −  Cannibalisation · T · d
   where T = avg ticket, m = gross margin %, d = discount depth, Q0 = baseline slot txns
Guardrails        = d ≤ d_max  AND  P(profit>0) ≥ 0.70  AND  (m − d) ≥ margin_floor  AND  cost ≤ budget
```

### Proof-of-concept result (synthetic café, Tue 3–5 pm)
| Item | Value |
|---|---|
| Baseline slot demand | ~9.2 txns / day (capacity proxy ≈ 60) |
| Recommended offer | **10% off, lapsed-customer audience (180 IDs)** |
| Expected incremental txns | +8.9 per slot-day |
| Expected incremental profit | **₹443** (P10 ₹249 – P90 ₹670) |
| Max discount cost | ₹164 / slot-day |
| Rejected by guardrails | Broadcast 25% to all customers (expected profit ≈ −₹17, P(profit>0) = 37%) |
| Switchback measurement (4 weeks) | +8.8 txns (95% CI 3.2 – 14.0); hidden true effect 10.2 → inside CI |
| Thompson sampling, 300 rounds | cumulative regret ≈ 5.2k vs ≈ 49.7k for random; 275/300 pulls on best arm |

*Insight worth stating in the demo:* **targeting beats discount depth.** Broadcasting to everyone cannibalises regulars; aiming at lapsed customers keeps the discount cost low.

## 9. LLM Design

### 9.1 Where the LLM is used (and not used)
| Use | Input (from tools only) | Output | Guard |
|---|---|---|---|
| **Insight narrator** | `get_slot_insight()` JSON | 2–3 sentence "why is this slow", in merchant's language | Number validator |
| **Offer explainer** ("why this offer?") | `get_offer_card()` JSON incl. assumptions | Plain-language rationale + assumptions + risks | Must list ≥ 1 risk |
| **Copywriter** | offer + merchant tone + language | 3 variants EN/HI/MR ≤ 160 chars | Policy checker pass |
| **Policy checker** (second LLM call) | draft copy + offer terms | `{pass, issues[]}` | Block on: false scarcity, wrong discount %, missing T&C, misleading claims |
| **Ask-your-business Q&A** | question | answer + tool trace | Tools only, refuse if no tool covers it |
| **Orchestrator** | merchant context | decides which tools to call, sequence | Max 6 tool calls; schema-validated args |

**LLM never:** computes forecasts or profit, picks discount depth, approves/sends anything, sees raw customer IDs (hashed IDs and aggregates only).

### 9.2 Tool contract (function calling)
```json
[
 {"name":"get_kpis","args":{"merchant_id":"str","date":"YYYY-MM-DD"}},
 {"name":"get_hourly_vs_forecast","args":{"merchant_id":"str","date":"YYYY-MM-DD"}},
 {"name":"get_slow_slots","args":{"merchant_id":"str","horizon_days":"int"}},
 {"name":"get_segments","args":{"merchant_id":"str"}},
 {"name":"propose_offer","args":{"merchant_id":"str","slot_id":"str"}},
 {"name":"get_campaign_result","args":{"campaign_id":"str"}},
 {"name":"draft_offer_copy","args":{"offer_id":"str","language":"en|hi|mr"}},
 {"name":"policy_check","args":{"copy":"str","offer_id":"str"}}
]
```
Note there is **no** `send_offer` tool: sending exists only in the workflow service, triggered by a human `approve` event.

### 9.3 System prompt skeleton
```
You are MerchantMind, a business partner for a small merchant in India.
Rules:
1. Use ONLY numbers returned by tools. Never estimate or round differently than the tool.
2. Be specific: slot, rupees, customers. Keep answers under 80 words unless asked.
3. Always state one risk or assumption when recommending an offer.
4. Reply in the merchant's preferred language ({lang}). Keep brand names in English.
5. You cannot send, activate or change anything. You can only propose; the merchant approves.
6. If no tool can answer, say so and suggest what data is needed.
```

### 9.4 Safety, quality and cost
- **Numeric validator:** regex-extract every number in LLM output; each must appear in the tool payload (± formatting). Fail → regenerate once → fallback to templated text.
- **Structured output:** offer copy returned as JSON (`{lang, text, disclaimer}`).
- **Eval set (30 cases):** slow-slot explanations, "why" questions, out-of-scope questions, adversarial ("give 90% off to everyone") → expected refusal via guardrail.
- **Cost control:** LLM called per *surfaced opportunity* (≤ 3 / merchant / day), not per transaction; cache copy per (offer type, language); small model for copy + policy, larger for Q&A.

## 10. Human-in-the-loop & Autonomy Levels

| Level | Behaviour | MVP |
|---|---|---|
| L0 | Insights only | ✔ |
| **L1** | **Suggest → merchant approves each offer** | **✔ default** |
| L2 | Autopilot inside envelope (e.g., ≤10% off, ≤₹500/day, lapsed audience only, previously approved offer type) | Stretch |
| L3 | Fully autonomous | Not planned |

**Approval workflow states:** `detected → proposed → pending_approval → (approved | edited→re-proposed | rejected | expired) → live → completed → measured`.
Rejections ask for an optional reason (too much discount / wrong time / not now) which feeds back as a constraint.
Every transition is written to `audit_log` with actor (`system | llm | merchant`), payload hash, timestamp.

## 11. Data Model (SQL, DuckDB/Postgres)

```sql
CREATE TABLE merchants(merchant_id TEXT PRIMARY KEY, name TEXT, category TEXT, city TEXT,
  open_hour INT, close_hour INT, gross_margin DOUBLE, lang TEXT, created_at TIMESTAMP);
CREATE TABLE transactions(txn_id TEXT PRIMARY KEY, merchant_id TEXT, ts TIMESTAMP,
  amount DOUBLE, customer_hash TEXT, channel TEXT, offer_id TEXT NULL);
CREATE TABLE hourly_agg(merchant_id TEXT, ts_hour TIMESTAMP, txns INT, revenue DOUBLE,
  uniq_customers INT, PRIMARY KEY(merchant_id, ts_hour));
CREATE TABLE forecasts(merchant_id TEXT, dow INT, hour INT, mean DOUBLE, sd DOUBLE, updated_at TIMESTAMP);
CREATE TABLE customer_features(merchant_id TEXT, customer_hash TEXT, recency_d INT, freq_90d INT,
  monetary_90d DOUBLE, segment TEXT);
CREATE TABLE opportunities(opp_id TEXT PRIMARY KEY, merchant_id TEXT, dow INT, start_h INT, end_h INT,
  baseline_txns DOUBLE, slot_index DOUBLE, headroom DOUBLE, status TEXT, created_at TIMESTAMP);
CREATE TABLE offers(offer_id TEXT PRIMARY KEY, opp_id TEXT, depth DOUBLE, audience TEXT, audience_n INT,
  exp_inc_txn DOUBLE, ev_profit DOUBLE, p10 DOUBLE, p90 DOUBLE, p_pos DOUBLE, max_cost DOUBLE,
  copy_json JSON, policy_pass BOOL, status TEXT);
CREATE TABLE approvals(offer_id TEXT, decision TEXT, edits JSON, reason TEXT, decided_at TIMESTAMP);
CREATE TABLE campaigns(campaign_id TEXT PRIMARY KEY, offer_id TEXT, start_ts TIMESTAMP, end_ts TIMESTAMP,
  design TEXT, status TEXT);              -- design = 'switchback'
CREATE TABLE campaign_days(campaign_id TEXT, day DATE, arm TEXT);   -- 'offer' | 'control'
CREATE TABLE outcomes(campaign_id TEXT, uplift_txns DOUBLE, ci_lo DOUBLE, ci_hi DOUBLE,
  inc_profit DOUBLE, conclusive BOOL, measured_at TIMESTAMP);
CREATE TABLE bandit_state(merchant_id TEXT, arm TEXT, n INT, sum_reward DOUBLE, sum_sq DOUBLE);
CREATE TABLE guardrails(merchant_id TEXT PRIMARY KEY, d_max DOUBLE, margin_floor DOUBLE,
  daily_budget DOUBLE, quiet_start INT, quiet_end INT, channels JSON, autonomy_level INT);
CREATE TABLE audit_log(id BIGINT, ts TIMESTAMP, actor TEXT, action TEXT, entity TEXT, payload JSON);
```

## 12. API Specification (FastAPI)

| Method & path | Purpose |
|---|---|
| `POST /ingest/txn` | Ingest a transaction event |
| `GET /merchants/{id}/kpis?date=` | Today's KPIs vs forecast |
| `GET /merchants/{id}/hourly?date=` | Actual vs forecast by hour |
| `GET /merchants/{id}/opportunities` | Detected slow slots |
| `POST /opportunities/{id}/propose` | Run optimiser → offer card (+ LLM narration/copy) |
| `GET /offers/{id}` | Offer card incl. assumptions |
| `POST /offers/{id}/decision` | `{decision: approve|reject|edit, edits?, reason?}` |
| `GET /campaigns?merchant_id=` | Campaign list |
| `GET /campaigns/{id}/result` | Uplift, CI, profit |
| `PUT /merchants/{id}/guardrails` | Update guardrails |
| `POST /agent/chat` | Ask-your-partner (streams answer + tool trace) |
| `POST /sim/advance` | Demo clock: advance N minutes, generate txns |
| `WS /ws/merchants/{id}` | Live push: new txn, new alert, campaign update |

## 13. Dashboard / UX Specification

Wireframes: see PDF report (Fig. 6 and Fig. 7).

| Screen | Components | Behaviour |
|---|---|---|
| **Today** | 4 KPI tiles (sales, txns, avg ticket, repeat %); hourly chart with forecast band and live actual line; slow-slot shading; **AI Partner card** | Updates on every demo-clock tick; slow-slot banner appears when actual < 0.6 × forecast |
| **AI Inbox** | List of pending recommendations; each card: slot, why, offer, expected txns, profit P10–P90, max cost, preview copy (language switch), **Approve / Edit / Reject**, "Why this offer?" | Edit opens side panel: depth slider, audience select, budget; live re-optimisation preview |
| **Campaigns** | Table: campaign, slot, status, uplift vs control, profit, confidence; detail chart control vs offer | "Inconclusive" shown honestly when CI spans 0; one-click stop |
| **Customers** | Segment cards (size, avg ticket, recency), lapsed list (hashed IDs only) | LLM-written segment description |
| **Ask Partner** | Chat; suggested questions; tool-trace drawer ("how I got this") | Numeric validator on every answer |
| **Guardrails** | Max discount, margin floor, daily budget, quiet hours, channels, autonomy level | Optimiser reads these at every run |
| **Demo clock** (hackathon only) | Time display, play / pause, 1× / 4× / 16× | Drives simulator so judges see the whole loop in 3 minutes |

**UX rules:** one decision per card; always show cost cap; show uncertainty as range not single number; language toggle EN/HI/MR; works on phone width.

## 14. Synthetic Data & Demo Plan
- **Generator:** per-merchant hourly Poisson with category profile (café: lunch + evening peaks, 3–5 pm dip; kirana; pharmacy), weekend uplift, lognormal ticket (median ₹170), 600 hashed customers with visit propensities, ~30% lapsed.
- **Campaign simulator:** hidden true response `p_max` differs from prior so learning is visible.
- **Demo script (3 min):**
  1. (0:00) Today screen, demo clock runs; actual line falls under forecast band at 3 pm.
  2. (0:40) Alert + AI Partner card: "Tue–Thu 3–5 pm: 9 txns vs capacity 60."
  3. (1:00) Click *Why this offer?* — LLM explains targeting vs broadcast; show rejected 25% broadcast option.
  4. (1:30) Approve → phone mock shows merchant notification and customer message in Hindi.
  5. (1:50) Fast-forward 4 weeks → Campaigns screen shows +8.8 txns/slot, CI, profit.
  6. (2:30) Ask Partner: "Which day should I try next?" → bandit-backed answer with tool trace.
  7. (2:50) Close: architecture slide + scale path.

## 15. Tech Stack & Repo Structure

**Stack:** Python 3.11, FastAPI, DuckDB (→ Postgres), pandas/numpy/scikit-learn/statsmodels, LightGBM (optional), Redis (optional), Claude API (any tool-calling LLM), Next.js + Tailwind + Recharts (fallback Streamlit), Docker Compose.

```
merchantmind/
├─ apps/
│  ├─ api/                 # FastAPI: routers, workflow state machine, websocket
│  └─ web/                 # Next.js dashboard
├─ core/
│  ├─ sim/                 # generator.py, clock.py, campaign_sim.py
│  ├─ engine/              # baseline.py, slots.py, segments.py, optimiser.py, bandit.py, measure.py
│  ├─ agent/               # tools.py, prompts.py, orchestrator.py, validators.py, evals/
│  └─ notify/              # adapters: inapp.py, telegram.py (mock), whatsapp.py (mock), soundbox.py (mock)
├─ db/schema.sql
├─ tests/                  # unit + property tests + LLM evals
├─ docker-compose.yml
└─ README.md
```

## 16. Implementation Plan

Sized for a small team; compress by cutting stretch items. "Day" = focused working day.

| Phase | Deliverable | Key tasks | Definition of done |
|---|---|---|---|
| **P0 Setup (0.5d)** | Repo, schema, env | DuckDB schema, FastAPI skeleton, Next.js shell, LLM key | `docker compose up` shows hello dashboard |
| **P1 Data (1d)** | Synthetic generator + clock | 3 merchant types, 8 weeks, customer hashes, `/sim/advance` | Replayable, seeded; hourly_agg populated |
| **P2 Sense (1d)** | Baseline + slow slots | A1–A3, live actual-vs-forecast, alert events | Planted dips detected ≥ 90% |
| **P3 Decide (1.5d)** | Segments + optimiser | A4–A6, guardrails, offer card JSON | Unit tests: guardrails never violated; P10<EV<P90 |
| **P4 Agent (1.5d)** | LLM layer | Tools, prompts, narrator, copywriter, policy check, numeric validator, Q&A | Eval set ≥ 90% pass; 100% numeric fidelity |
| **P5 Approval + Act (1d)** | Workflow | State machine, approvals, mock notify, campaign activation | No send without approved record (test) |
| **P6 Measure + Learn (1d)** | Switchback + bandit | A7–A8, campaign result screen | CI covers hidden truth in ≥ 90% of 100 simulated runs |
| **P7 Dashboard (2d)** | All screens | Today, Inbox, Campaigns, Customers, Ask, Guardrails, demo clock | Judge can run full loop in 3 min unaided |
| **P8 Polish (1d)** | Demo + docs | Seed data, script, README, architecture slide, recorded backup video | Dry run twice |

**48-hour compression:** P0+P1 (6h) → P2+P3 (8h) → P4 (6h, Q&A minimal) → P5 (4h) → P7 (10h, three screens: Today, Inbox, Campaigns) → P6 (switchback only, 4h) → polish (6h). Skip bandit UI; keep it as a backend module + slide.

## 17. Testing & Evaluation
- **Unit:** baseline correctness, slot merge logic, optimiser monotonicity, guardrail properties (hypothesis tests).
- **Property tests:** for random inputs, recommended offer always satisfies `d ≤ d_max`, `m − d ≥ floor`, `cost ≤ budget`.
- **Simulation tests:** 100 seeded runs → CI coverage of true effect, bandit regret < random.
- **LLM evals:** 30 prompts; checks: numeric fidelity, language, no unauthorised action, refusal of out-of-scope/adversarial asks.
- **E2E:** Playwright: alert → approve → campaign live → result.

## 18. Security, Privacy, Compliance
- Customer IDs hashed (salted) before the agent layer; LLM sees aggregates and segment stats only.
- Merchants see only their own data (row-level scoping by `merchant_id`).
- Customer messaging requires consent / opt-out handling; SMS needs registered templates in India (DLT) — verify with Paytm's compliance team before any real send.
- Offer copy passes the policy checker; every send is audit-logged.
- Secrets in env vars; no PII in prompts or logs.

## 19. Risks & Mitigations
| Risk | Mitigation |
|---|---|
| Little history for new merchants | Category-level priors; wider uncertainty bands; recommend only when P(profit>0) ≥ 0.7 |
| LLM hallucinated numbers | Tools-only numbers + validator + template fallback |
| Discounts erode margin | Guardrails, cannibalisation term, tie-break to cheaper offer |
| "Sales went up anyway" | Switchback control; report "inconclusive" honestly |
| Alert fatigue | ≤ 3 opportunities / merchant / day; snooze; learn from rejections |
| Demo failure | Seeded data, offline fallback copy, recorded video |

## 20. Scalability Path ("every merchant")
- **Global models:** one LightGBM across merchants with merchant embeddings/categories → one nightly batch, vectorised.
- **Hierarchical priors:** category → city → merchant for `p_max`, `k`; cold-start solved by pooling.
- **Event-driven:** stream aggregation (Kafka/Flink) → hourly features; optimiser is a cheap vectorised job.
- **LLM cost:** ≤ 3 calls/merchant/day, cached copy templates, small model for copy/policy → cost scales with *opportunities*, not transactions.
- **Channels:** adapters make Soundbox / app / WhatsApp / SMS pluggable.

## 21. Judging Alignment
| Likely criterion | How MerchantMind answers it |
|---|---|
| Real merchant impact | Measured incremental profit with CI, not vanity sales |
| Beyond payments | Growth copilot: forecasting, offers, win-back |
| AI depth | ML for decisions, LLM for language + orchestration, bandit learning, causal measurement |
| Trust & safety | Human approval, guardrails, policy checker, audit log |
| Feasibility | Runs today on transaction data Paytm already has; adapters for channels |
| Scalability | Global models, hierarchical priors, LLM cost per opportunity |
| Demo | Demo clock plays the whole loop in 3 minutes |

*(Criteria are inferred, not taken from official rules — adjust to the published rubric.)*

## 22. Assumptions & Open Questions
1. Access to a Paytm sandbox/transaction sample? If not, synthetic data as specified.
2. Which customer channels are allowed in the demo (in-app only vs WhatsApp/SMS mocks)?
3. Can customer hashes be linked across merchants (enables cross-merchant "nearby" targeting)? MVP assumes per-merchant only.
4. Gross margin per merchant: asked at onboarding (one question) vs estimated by category.
5. Hackathon time limit and team size → choose 48-hour vs full plan in §16.

## Appendix A — Core code excerpt (from `engine_poc.py`)

```python
# Offer EV with uncertainty + guardrails
def offer_ev(q0, headroom, T, m, d, aud, n=4000):
    pmax = P_MAX[aud] * RNG.lognormal(0, .35, n)         # prior, learned by bandit
    k    = np.clip(RNG.normal(10, 2, n), 3, None)
    inc  = np.minimum(AUD_N[aud] * pmax * (1 - np.exp(-k * d)), headroom)
    cann = q0 * CANNIB[aud] * REDEEM                       # baseline buyers who redeem anyway
    profit = inc * T * (m - d) - cann * T * d
    return dict(d=d, aud=aud, inc_txn=inc.mean(), ev=profit.mean(),
                p10=np.percentile(profit, 10), p90=np.percentile(profit, 90),
                p_pos=(profit > 0).mean(), cost=(inc.mean() + cann) * T * d)

# Switchback measurement
def switchback_uplift(df, offer_days, slot=(15, 16, 17)):
    s = df[df.hour.isin(slot)].groupby("day").txns.sum()
    t, c = s[s.index.isin(offer_days)].values, s[~s.index.isin(offer_days)].values
    boots = [RNG.choice(t, len(t)).mean() - RNG.choice(c, len(c)).mean() for _ in range(3000)]
    return t.mean() - c.mean(), np.percentile(boots, [2.5, 97.5])
```
