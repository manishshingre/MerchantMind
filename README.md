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

The seed creates independent bakery, salon, café, restaurant, dairy, kirana, and apparel fixtures with eight weeks of synthetic activity and two additional weeks to reveal by advancing each clock. The `dairy-sparse` fixture starts with seven days of history and lacks stock observations. Running the seed again preserves all existing rows and clock positions. Local Compose enables demo mode by default. Set `DEMO_MODE=false` in `.env` to disable demo routes and the seed command.

## TimesFM demand forecast (hackathon only)

Run `docker compose --profile forecast up -d --build` to start the optional CPU forecasting service. On Today, select a merchant and choose **Forecast the next 24 hours**. The first request downloads the TimesFM 3.0 checkpoint and can take several minutes and significant disk space and memory. Model files are cached in the `model-cache` Docker volume. The model weights have a [non-commercial license](https://huggingface.co/google/timesfm-3.0-pytorch); this setup is for a non-commercial hackathon demo.

The service forecasts hourly transaction counts from the previous 56 days of demo data. It uses the merchant's opening hours to set closed-hour forecasts to zero. Incomplete current hours are excluded. The **Check forecast accuracy** button performs seven rolling 24-hour holdouts and compares open-hour mean absolute error with the same hour one week earlier. It also reports observed P10–P90 coverage. This synthetic backtest is not evidence of real-world accuracy or calibrated intervals.

Recommendation generation requests TimesFM and selects a low-demand, open, eligible hour in the next 24 hours. The forecast mean informs baseline purchase assumptions and its P90 informs the conservative spare-capacity limit. The separate Monte Carlo offer-profit model still uses assumed response rates; a demand forecast does not establish the causal effect of an offer. When the model is unavailable or a candidate falls outside the forecast window, the offer evidence says that the historical hourly baseline was used. Changing the profile or demo clock during inference invalidates that forecast for the new ranking.

The **Ask your growth partner** panel streams actual LangGraph activity from a supervisor to specialized insights, forecast, research, guardrails and offer agents. Each specialist runs a small graph with a scoped tool against existing merchant services. An offer request runs these specialists in sequence and creates pending recommendation drafts; the merchant must still approve or reject a version in Recommendations. The research agent reads cached or curated research; a fresh web search still requires the explicit action in Growth insights. If TimesFM fails, the activity log shows the failure and offer generation labels the historical-baseline fallback.

Add `OPENAI_API_KEY` to the local `.env`, then run `docker compose up -d api` to apply it. The supervisor uses OpenAI to route questions, with local intent routing as a fallback. Each specialist uses its own LangGraph model/tool loop, with `OPENAI_AGENT_MODEL` selecting the tool-calling model (default `gpt-4.1-mini`). The model chooses whether to inspect the profile first and then selects the task tool; merchant ID and forecast data are supplied by the server, not model-generated arguments. A missing or failed LLM is shown in the agent activity, and the workflow stops rather than pretending an agent ran.

The user's question, tool descriptions and, if selected, the business profile or aggregate sales context are sent to OpenAI. Customer IDs and raw transactions are not sent by these specialist tool loops. This incurs API usage. The model does not write final numeric claims: answers are rendered from structured tool results. Agents cannot approve, edit, activate or send campaigns. Agent activity and chat messages are held in the current browser session; underlying drafts, decisions and audit records are stored in PostgreSQL.

The files in `data/synthetic/` contain the original Stage 1 fixtures and two additional `*-realistic` synthetic merchants. Install the latter with:

```sh
docker compose exec api python -m merchantmind.realistic_demo
```

This adds separate merchant IDs and preserves existing merchants, clocks and campaign data. The additional fixtures contain 26 weeks of history and two future demo weeks, with hourly category patterns, day-to-day variation, weekends, payday effects, gradual seasonality, varying repeat-customer propensities, inactive customers, complementary purchases, consent and bakery stock. These are designed assumptions, not samples or statistics from actual merchants. Their CSVs can be regenerated with `python -m merchantmind.realistic_demo export data/synthetic` from an environment with API dependencies. The original CSVs are generated by `python -m merchantmind.export_demo_csv`.

List the merchants and current clock positions at [localhost:8000/api/v1/demo/merchants](http://localhost:8000/api/v1/demo/merchants). The initial clock is November 22, 2026 at 18:00 in Asia/Kolkata. To reveal the next day of bakery activity on a fresh seed, use the clock action below. An advance takes an absolute timestamp with a time zone offset. Repeating the current target is safe, and rewinding returns HTTP 409.

```sh
curl -X POST http://localhost:8000/api/v1/demo/merchants/bakery/clock/advance \
  -H 'Content-Type: application/json' \
  -d '{"as_of":"2026-11-23T18:00:00+05:30"}'
```

The merchant's `/transactions` and `/stock-observations` routes return events visible at its clock. For transactions, use `after` to filter by time and `offset` and `limit` to page through the results. The routes appear in the API documentation.

## Edit a business profile

Open [Business profile](http://localhost:3000/business-profile) after seeding the demo. Choose a merchant and review its prefilled hours and catalogue. Enter a description, choose a growth objective, and review the offer limits. Catalogue margin updates from the entered price and cost. Leave a cost blank when it is unknown. Recommendations that need that cost will be held until it is entered. Save the draft, then select and confirm a business category. Changing the saved description clears the previous confirmation.

### Enable OpenAI for the live demo

Create an API key for an OpenAI project with billing enabled. In the repository root, create `.env` from `.env.example` if needed, then set `OPENAI_API_KEY` in that Git-ignored file. If upgrading an existing setup, replace its `GROQ_*` settings with the settings below. [OpenAI project API keys](https://platform.openai.com/api-keys)

```dotenv
OPENAI_API_KEY=your_openai_key_here
OPENAI_MODEL=gpt-6-luna
OPENAI_RESEARCH_MODEL=
```

`OPENAI_MODEL` defaults to `gpt-6-luna` and applies to category suggestions, localized copy, and public research. Set it to `gpt-5.4-mini` to use that model for all three. Set `OPENAI_RESEARCH_MODEL` to override the model for both research requests.

Run `docker compose up --build -d --wait` to build and start the integration. After changing the key or models, run `docker compose up -d --wait api` to reload the API configuration. The classifier sends the saved description and taxonomy to OpenAI. If a suggestion fails or is ambiguous, the saved draft stays available for manual category selection.

## View growth insights and research

Open [Growth insights](http://localhost:3000/growth-insights) and switch between merchants. At the initial clock, the café shows a quiet 15:00–16:00 hour and a grilled sandwich and espresso pairing. The restaurant shows a quiet 16:00–17:00 hour and a paneer wrap and lime soda pairing. Choose the basket value or slow hours objective to generate the corresponding menu or quiet-hour offers.

For Daily Milk Dairy, confirm the Dairy category and choose **Encourage repeat visits** or **Reduce waste**. At the initial clock, Daily Milk Dairy has 12 confirmed curd cups with a sell-by time of 18:50 IST. New Day Dairy demonstrates the clearance message when stock evidence is missing.

For Corner Kirana, confirm the Kirana category and choose the basket value objective to generate the rice-and-dal bundle. Choose **Encourage repeat visits** to generate loyalty offers for opted-in shoppers with at least two purchases in the last eight weeks and a purchase within the last 28 days.

For Market Lane Apparel, confirm the Apparel category and choose **Reduce waste** for seasonal clearance. The initial demo stock count has 12 winter jackets and a markdown deadline three days after the demo starts. The offer must fit within that deadline and the 24-hour validity of a confirmed count. Choose the basket value objective to generate the cotton-shirt and woven-belt bundle.

### Stage 2 workflow

- Business Profile supports nine growth objectives. Recommendations explain which purchase, inventory, consent, or cost evidence is missing when an objective cannot produce a feasible offer.
- **Generate recommendations** ranks by expected contribution profit. **Explore eligible offers** samples feasible offers using category priors and measured outcomes for the current objective. Use New Day Dairy with **Encourage repeat visits** to see the sparse-history forecast and approval flow.
- **Ask Partner** explains customer segments and campaign results using merchant-scoped records. **Offer copy** and **Campaign alert** previews support English, Hindi, and Marathi and use checked templates during provider outages or invalid output.
- **Growth Scorecard** compares adjacent 28-day periods. It shows metric denominators and explains unavailable results. Recorded waste comes from explicit waste observations.
- **Walk-In Bakery** records anonymous sales. With the basket value objective, it uses four randomized same-weekday, same-hour slot pairs. A public offer is simulated in the treatment slots and measured against control slots. An incomplete experiment is reported as inconclusive.

Insights cover the eight weeks ending at the merchant's demo clock. Average basket is itemized sales divided by orders, rounded to the nearest paise. Hourly rates use the current operating schedule and include open hours with zero orders. The slow-hour threshold is below 70% of the median hourly rate, with at least four open hours of observation for each compared slot. A pairing needs at least five shared orders and a lift above 1. The customer segments split identified buyers by visits in the eight-week period and whether their last visit was within the past 28 days.

Confirm a category in Business profile to unlock research. **Search public sources** uses the OpenAI Responses API to find public evidence with web search and then extract structured strategies from the cited notes. Live results keep the source URLs from OpenAI's citation metadata, the provider, and the actual UTC retrieval time. The cache is shared by taxonomy version, category, and objective for seven days. Existing cache entries retain the provider that originally retrieved them.

**Refresh public research** requests a fresh search. The app retries an API call once when OpenAI reports a short rate-limit wait within the research timeout. If live research fails or yields no usable citations, the panel shows cached research or the curated playbook.

With a configured key, run the opt-in smoke tests for classification, bakery and salon research, and localized copy against isolated demo data.

```sh
docker compose exec -e MERCHANTMIND_TEST_POSTGRES=1 \
  -e MERCHANTMIND_LIVE_CLASSIFICATION=1 -e MERCHANTMIND_LIVE_RESEARCH=1 \
  -e MERCHANTMIND_LIVE_COPY=1 api python -m pytest -q -k live_openai
```

## Rehearse the Stage 1 demo

1. Open [Today](http://localhost:3000/today) and select either merchant. In **Business profile**, save a description, request a category suggestion and explicitly confirm it. Use **Bakery** for Morning Crumb and **Barbershop** or **Beauty salon** for Corner Chair. Manual selection works when category suggestions are unavailable.
2. Open **Growth insights** to review the observed slow hour and item pairing. Click **Search public sources** for fresh research and inspect the citation and retrieval time. On a cached result, **Refresh public research** forces a new search.
3. Return to **Today** and open **Recommendations**. Generate offers and review forecast profit, the P10–P90 range, costs, evidence, and eligibility. An edited discount or redemption cap creates a pending version. Approval schedules that version and records equal treatment and holdout groups before delivery.
4. Open **Campaigns** and click **Finish experiment** to advance the clock through the approved window. Compare the model forecast to the synthetic experiment result and its 95% customer-level interval. The campaign card also reports delivery counts, spending, and the next action. **Stop campaign** halts later sends.
5. To show the seeded bakery learning case, use the **slow hours** objective and approve the highest-ranked ordinary offer whose strategy differs from the top-ranked one, skipping clearance. After a successful measurement, generate again and open **Evidence and assumptions** to see the learned adjustment. Try **Profit loss with extra cost** or **Small sample** before approval to rehearse retirement and the inconclusive outcome.

**Guardrails** shows the current thresholds and links back to the editable profile. **Reset merchant demo** clears that merchant's onboarding and campaign history and restores its fixtures and clock. Public research cache entries are shared by category and objective.

For the live judging flow, configure the OpenAI key and run the smoke tests above, then run a fresh search for each category. Every campaign send remains simulated.

## Checks

```sh
docker compose config --quiet
docker compose run --rm --no-deps -e OPENAI_API_KEY= api python -m pytest -q
docker compose exec -e MERCHANTMIND_TEST_POSTGRES=1 -e OPENAI_API_KEY= api python -m pytest -q
docker compose exec api alembic current
npm --prefix dashboard ci
npm --prefix dashboard run typecheck
npm --prefix dashboard run build
```

Run the bakery, salon, café, dairy, kirana, and apparel browser journeys at phone and desktop widths in a temporary Compose project.

```sh
npm --prefix dashboard ci
npm --prefix dashboard exec -- playwright install chromium
bash scripts/test-stage1.sh
```

If Chromium is already installed, set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to its executable path. The browser suite rehearses manual category selection and curated research with AI disabled.

To check degraded status, stop PostgreSQL with `docker compose stop db`, then refresh the dashboard. The API readiness route returns HTTP 503 while liveness stays HTTP 200. Restart PostgreSQL with `docker compose start db` and refresh again to verify recovery.
# Automatic CSV updates

The Docker API watches the existing files in `data/synthetic` every three seconds. Save edits as CSV (including when using Excel); after a stable scan, changed customer, catalogue, opening-hours, transaction, transaction-item and stock files are validated and imported together per merchant. Refresh the dashboard to see updated results. Files are mounted read-only into the container. Existing CSV contents are recorded as a baseline on first startup, protecting any existing database edits; subsequent changes are tracked across restarts. Merchants must already exist in the database. Demo-clock and merchant CSV files are not synced.

Each row is inserted or updated by its existing key. Removing a row from a CSV does not delete database records; changing a key adds a record. Invalid files or references reject the batch and leave data unchanged until fixed. Completed observed campaign comparisons recalculate after transaction or item updates; simulated scenario results remain snapshots. Campaigns still require merchant approval.

# Campaign responses and learning

New customer-assigned demo campaigns default to synthetic purchases. When the approved campaign finishes, the demo simulates customer responses and creates itemized synthetic transactions in the database for buyers, linked to the campaign and delivered customers. Purchases may legitimately be zero; they are not real sales. Campaigns can instead use recorded transactions: choose **Use recorded transactions** in the offer's demo settings, then after the campaign choose **Find customer transactions** and confirm the redemptions. An empty confirmation records zero; missing confirmation is not zero. Only delivered customers' transactions in the campaign window that include an offered item are accepted. Delivery is simulated, and redemption does not prove the offer caused a visit. Matched time-slot campaigns do not yet generate linked synthetic purchases or support response entry.

Recorded responses and delivery counts adjust the response assumptions for later offers with the same strategy, items and discount. The model can suggest bounded candidate discounts using this evidence; deterministic budget, margin, operating-hour and approval checks still apply. Small samples are blended with a prior. Old synthetic profitable/loss scenarios remain available under demo settings and are labelled separately. Completed observed campaign comparisons recalculate when transactions or item lines sync. If an edit would invalidate a confirmed redemption, the sync is rejected until that response or transaction is corrected. Review and record responses after the relevant transaction data has synced.

# CSV import preview (MM-21 demo API)

`GET /api/v1/import-templates` lists version 1 blank templates and sample download URLs for catalogue, transaction lines, and customer consent. The transaction sample references bakery catalogue items; import prerequisites are reported for merchants without those items. Prices and costs are non-negative integer paise, and timestamps must include a UTC offset. An empty customer ID means an anonymous transaction; a blank cost means unknown. Consent accepts `sms`, `email`, or `whatsapp` and explicit `true` or `false`.

Send raw UTF-8 CSV bytes with `Content-Type: text/csv` to `POST /api/v1/merchants/{merchant_id}/imports/{catalogue|transaction-lines|customer-consent}/preview?version=1`. Files are bounded to 1 MiB and 10,000 data rows. The JSON response contains row errors, proposed statuses, accepted and rejected order and sales totals, coverage, and prerequisites. Returned rejected sales totals include only rows whose quantity and price are valid; they are not a complete source reconciliation when those fields are invalid. Existing consent cannot be reliably classified by channel with the current preview logic, so incoming records older than or tied with the existing record are conservatively flagged as conflicts.

The preview returns `preview_token`. To commit, POST the same CSV bytes to `/api/v1/merchants/{merchant_id}/imports/{kind}/commit?version=1` with `Content-Type: text/csv` and `X-Preview-Token` set to that value. The server revalidates under a merchant lock, excludes rejected and conflicting rows (and their entire orders), and records a demo-operator audit entry. Exact-file retries return `already_committed`; records are keyed per merchant. Unknown transaction costs are stored as unknown; campaign profit is inconclusive when required costs are missing. Identified customers missing from the database cannot yet be committed. Consent imports store per-channel status, effective time and evidence; channel-specific opt-ins do not enable the legacy channel-less delivery flag. This endpoint is demo-mode only, with no authentication or tenant authorization, and is not a pilot import or a substitute for MM-20. The existing automatic demo CSV watcher remains separate.

