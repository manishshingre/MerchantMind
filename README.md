# MerchantMind

MerchantMind is a business growth partner for small Indian merchants. The implementation plan is in [the greenfield PRD](PRD_MerchantMind_Greenfield.md).

## Run locally

Start Docker with Docker Compose, then run from the repository root.

```sh
docker compose up --build
```

- Dashboard at [localhost:3000](http://localhost:3000)
- API documentation at [localhost:8000/docs](http://localhost:8000/docs)
- Liveness at [localhost:8000/api/v1/health/live](http://localhost:8000/api/v1/health/live)
- Database-backed readiness at [localhost:8000/api/v1/health/ready](http://localhost:8000/api/v1/health/ready)

Compose applies Alembic migrations after PostgreSQL starts and before launching the API. The dashboard checks readiness each time it loads. No AI credential is needed. To change the host ports or set a local database password before the first launch, copy `.env.example` to `.env` and edit it.

Use `docker compose down` to stop the stack and keep the database volume.

## Seed the demo

```sh
docker compose exec api python -m merchantmind.seed
```

The seed creates independent `bakery` and `salon` fixtures with eight weeks of synthetic activity and two additional weeks to reveal by advancing each clock. Running the seed again preserves all existing rows and clock positions. Local Compose enables demo mode by default. Set `DEMO_MODE=false` in `.env` to disable demo routes and the seed command.

List the merchants and current clock positions at [localhost:8000/api/v1/demo/merchants](http://localhost:8000/api/v1/demo/merchants). The initial clock is November 22, 2026 at 18:00 in Asia/Kolkata. To reveal the next day of bakery activity on a fresh seed, use the clock action below. An advance takes an absolute timestamp with a time zone offset. Repeating the current target is safe, and rewinding returns HTTP 409.

```sh
curl -X POST http://localhost:8000/api/v1/demo/merchants/bakery/clock/advance \
  -H 'Content-Type: application/json' \
  -d '{"as_of":"2026-11-23T18:00:00+05:30"}'
```

The merchant's `/transactions` and `/stock-observations` routes return events visible at its clock. For transactions, use `after` to filter by time and `offset` and `limit` to page through the results. The routes appear in the API documentation.

## Edit a business profile

Open [Business profile](http://localhost:3000/business-profile) after seeding the demo. Choose the bakery or salon and review its prefilled hours and catalogue. Enter a description, choose a growth objective, and review the offer limits. Catalogue margin updates from the entered price and cost. Save the draft, then select and confirm a business category. Changing the saved description clears the previous confirmation.

### Enable Groq for the live demo

Create a key in your [Groq Console](https://console.groq.com/keys). Keep your Groq organization on the Free plan for the demo. In the repository root, create `.env` from `.env.example` if needed, then set `GROQ_API_KEY` in that Git-ignored file.

```dotenv
GROQ_API_KEY=your_groq_key_here
GROQ_CLASSIFICATION_MODEL=openai/gpt-oss-20b
GROQ_RESEARCH_MODEL=openai/gpt-oss-20b
```

Run `docker compose up --build -d --wait` to build the Groq integration. After changing the key, run `docker compose up -d --wait api` to reload the API configuration. The classifier sends only the description and taxonomy to Groq. If a suggestion fails or is ambiguous, the saved draft stays available for manual category selection.

With a key configured, run the isolated live classification smoke test for both merchant descriptions.

```sh
docker compose exec -e MERCHANTMIND_TEST_POSTGRES=1 -e MERCHANTMIND_LIVE_CLASSIFICATION=1 api python -m pytest -q -k live_groq_classification
```

## View growth insights and research

Open [Growth insights](http://localhost:3000/growth-insights) and switch between the two merchants. At the initial clock, the bakery shows a quiet 15:00–16:00 hour and a croissant-and-coffee pairing. The salon shows a quiet 14:00–15:00 hour and a haircut-and-beard-trim pairing.

Insights cover the eight weeks ending at the merchant's demo clock. Average basket is itemized sales divided by orders, rounded to the nearest paise. Hourly rates use the current operating schedule and include open hours with zero orders. The slow-hour threshold is below 70% of the median hourly rate, with at least four open hours of observation for each compared slot. A pairing needs at least five shared orders and a lift above 1. The customer segments split identified buyers by visits in the eight-week period and whether their last visit was within the past 28 days.

Confirm a category in Business profile to unlock research. **Search public sources** makes two Groq calls, one to find evidence with Groq's browser search and one to extract structured strategies. Both default to GPT-OSS 20B. The server builds citations from source URLs returned by the search tool. Live results keep those URLs, their provider, and the actual UTC retrieval time. The cache is shared by taxonomy version, category, and objective for seven days.

**Refresh public research** requests a fresh search. The app retries once when Groq reports a short rate-limit wait. If the request still fails, browser search is unavailable on the project, or the search returns no verifiable sources, the panel shows cached research or the curated playbook. Run the live smoke tests with your Free-plan key to verify browser search for the project.

To run both opt-in live provider checks against isolated data with a configured key:

```sh
docker compose exec -e MERCHANTMIND_TEST_POSTGRES=1 \
  -e MERCHANTMIND_LIVE_CLASSIFICATION=1 -e MERCHANTMIND_LIVE_RESEARCH=1 \
  api python -m pytest -q -k 'live_groq'
```

## Rehearse the Stage 1 demo

1. Open [Today](http://localhost:3000/today) and select either merchant. In **Business profile**, save a description, request a category suggestion and explicitly confirm it. Use **Bakery** for Morning Crumb and **Barbershop** or **Beauty salon** for Corner Chair. Manual selection works when category suggestions are unavailable.
2. Open **Growth insights** to review the observed slow hour and item pairing. Click **Search public sources** for fresh research and inspect the citation and retrieval time. On a cached result, **Refresh public research** forces a new search.
3. Return to **Today** and open **Recommendations**. Generate offers and review forecast profit, the P10–P90 range, costs, evidence, and eligibility. An edited discount or redemption cap creates a pending version. Approval schedules that version and records equal treatment and holdout groups before delivery.
4. Open **Campaigns** and click **Finish experiment** to advance the clock through the approved window. Compare the model forecast to the synthetic experiment result and its 95% customer-level interval. The campaign card also reports delivery counts, spending, and the next action. **Stop campaign** halts later sends.
5. To show the seeded bakery learning case, use the **slow hours** objective and approve the highest-ranked ordinary offer whose strategy differs from the top-ranked one, skipping clearance. After a successful measurement, generate again and open **Evidence and assumptions** to see the learned adjustment. Try **Profit loss with extra cost** or **Small sample** before approval to rehearse retirement and the inconclusive outcome.

**Guardrails** shows the current thresholds and links back to the editable profile. **Reset merchant demo** clears that merchant's onboarding and campaign history and restores its fixtures and clock. Public research cache entries are shared by category and objective.

For the live judging flow, configure the Groq key and verify both live checks above, then run a fresh search for each category. Every campaign send remains simulated.

## Checks

```sh
docker compose config --quiet
docker compose run --rm --no-deps api python -m pytest -q
docker compose exec -e MERCHANTMIND_TEST_POSTGRES=1 api python -m pytest -q
docker compose exec api alembic current
npm --prefix dashboard ci
npm --prefix dashboard run typecheck
npm --prefix dashboard run build
```

Run the bakery and salon browser journeys at phone and desktop widths in a temporary Compose project:

```sh
npm --prefix dashboard ci
npm --prefix dashboard exec -- playwright install chromium
bash scripts/test-stage1.sh
```

If Chromium is already installed, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to its executable path. The browser suite rehearses manual category selection and curated research with AI disabled.

To check degraded status, stop PostgreSQL with `docker compose stop db`, then refresh the dashboard. The API readiness route returns HTTP 503 while liveness stays HTTP 200. Restart PostgreSQL with `docker compose start db` and refresh again to verify recovery.
