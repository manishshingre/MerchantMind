# MerchantMind architecture

## Stage 1 implementation

MerchantMind is a local growth demo for Morning Crumb Bakery and Corner Chair Salon. It uses seeded sales and business data to rank offers by expected incremental contribution profit. The merchant approves an offer, the app simulates delivery to a treatment group, and the resulting experiment informs future recommendations.

| Component | Role |
| --- | --- |
| **Next.js dashboard** | TypeScript, Tailwind CSS, and Recharts power Today, Business Profile, Growth Insights, Recommendations, Campaigns, and Guardrails. Server-side requests and actions call the FastAPI service. The browser receives dashboard data and controls. |
| **FastAPI backend** | Versioned routes under `/api/v1` handle onboarding, insights, offer ranking, approvals, campaign execution, and demo controls. Python computes forecasts, eligibility, and experiment outcomes locally. |
| **PostgreSQL** | SQLAlchemy handles data access and Alembic applies schema migrations. Merchant-scoped tables store transactions, profiles, stock, consent, approval versions, assignments, delivery events, experiment results, and learning state. Public research is shared by taxonomy version, category, and objective. |
| **OpenAI adapters** | GPT-6 Luna is the default for category suggestions, public research, and localized template selection. A merchant confirms the suggested category or selects one manually. Research uses Responses web search followed by structured extraction from cited notes. Cached or curated research is available when live search fails. |
| **Docker Compose** | Runs the dashboard, API, database, and a one-shot migration service. The API starts after migrations succeed. Compose reads local settings from the repository-root `.env` and passes the OpenAI key to the API container. |

## How the workflow fits together

1. **Onboard and inspect.** The profile records the confirmed category, objective, hours, catalogue, and offer limits. Insights uses the merchant’s demo clock to compute hourly order rates, average basket value, item affinities, and customer segments from the previous eight weeks.
2. **Rank and approve.** Category playbooks generate candidates for slow hours, basket value, repeat visits, or waste reduction. Guardrails check eligibility and a seeded Monte Carlo model ranks feasible candidates by expected incremental contribution profit. Approval binds to a specific recommendation version, reserves the budget, and saves the treatment and holdout assignments.
3. **Run and learn.** Advancing the demo clock triggers simulated delivery and measurement for scheduled campaigns. The backend rechecks eligibility and records one delivery per eligible treatment recipient. Measurement compares contribution profit per assigned buyer with a customer-level confidence interval. A profitable result boosts the strategy, a measured loss can retire it, and an inconclusive result leaves preferences unchanged.

## System diagram

```mermaid
flowchart LR
    Merchant["Merchant browser"] --> Dashboard["Next.js dashboard"]
    Dashboard <-->|"Internal HTTP API"| API["FastAPI"]
    API <-->|"SQLAlchemy"| DB[("PostgreSQL")]
    Migration["Alembic migration service"] -->|"Applies schema"| DB
    API <-->|"Classification, cited research, and template selection"| OpenAI["OpenAI Responses API"]
    API --> Simulator["In-process delivery simulator"]
    Simulator -->|"Treatment delivery events"| DB
```

## Data flow diagram

```mermaid
flowchart TD
    Seed["Demo seed"] --> Data[("Merchant transactions, catalogue, stock and consent")]
    Profile["Confirmed profile and guardrails"] --> Insights["Eight-week insights"]
    Data --> Insights
    Clock["Merchant demo clock"] --> Insights
    Profile -->|"Category and objective"| Research["OpenAI research, cache or curated playbook"]
    Data --> Rank["Candidate eligibility and profit ranking"]
    Profile --> Rank
    Insights --> Rank
    Research -->|"Strategy evidence"| Rank
    Rank --> Offer["Versioned recommendation"]
    Offer --> Approval{"Merchant approves the version"}
    Approval -->|"Approved"| Schedule["Reserve budget and assign treatment and holdout"]
    Schedule --> Send["Recheck eligibility and simulate treatment delivery"]
    Clock -->|"Advance through the campaign window"| Send
    Send --> Measure["Compare treatment and holdout profit"]
    Data --> Measure
    Measure --> History["Campaign result and audit history"]
    Measure -->|"Conclusive outcome"| Learning[("Merchant strategy preferences")]
    Learning -->|"Next recommendation run"| Rank
```

The app uses synthetic fixtures with independent clocks for the bakery and salon. OpenAI receives profile descriptions and taxonomy for classification, category and objective for research, and approved templates for localized copy. The backend extracts strategies from cited public notes and fills in copy placeholders locally. Customer identifiers stay in the local backend. See the [demo and test commands](./README.md) for setup.
