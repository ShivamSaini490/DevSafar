# DevSafar Backend

DevSafar is a Python 3.12 FastAPI service for authenticated saved chats, tab-bound
temporary chats, LangGraph trip planning, source-aware travel results, Redis-backed
limits/streams, and seven-day data retention.

The architecture sources are [Backend.pdf](../docs/Backend.pdf),
[Complete.pdf](../docs/Complete.pdf), and [Work Flow.pdf](../docs/Work%20Flow.pdf).

## Prerequisites

- Python 3.12
- PostgreSQL 16
- Redis 7
- Docker Compose v2 (optional)

Do not commit local environment files or secrets. Copy the placeholder template and fill
the local copy from a secrets manager or developer-only source:

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The application reads `backend/.env` only outside tests. Exported environment variables
take precedence. Staging and production refuse to start without `SECRET_KEY`.

## Environment variables

The table intentionally lists names only. `.env.example` contains safe placeholders and
comments; real values belong outside version control.

| Area | Variable names |
|---|---|
| Application | `APP_NAME`, `APP_VERSION`, `ENVIRONMENT`, `DEBUG`, `LOG_LEVEL`, `SECRET_KEY`, `ACCESS_TOKEN_MINUTES`, `ACCESS_TOKEN_COOKIE_NAME`, `CSRF_COOKIE_NAME`, `CORS_ALLOWED_ORIGINS`, `MAX_REQUEST_BODY_BYTES` |
| PostgreSQL | `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` |
| Redis | `REDIS_URL`, `REDIS_SOCKET_TIMEOUT_SECONDS` |
| Groq and graph | `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_EXTRACTION_MODEL`, `GROQ_EXTRACTION_FALLBACK_MODEL`, `GROQ_EXTRACTION_MAX_COMPLETION_TOKENS`, `GROQ_EXTRACTION_RETRY_MAX_COMPLETION_TOKENS`, `GROQ_EXTRACTION_REASONING_EFFORT`, `GROQ_EXTRACTION_INCLUDE_REASONING`, `GROQ_TIMEOUT_SECONDS`, `GROQ_MAX_RETRY_WAIT_SECONDS`, `GRAPH_TIMEOUT_SECONDS` |
| Maps | `MAPS_PROVIDER`, `OSRM_BASE_URL`, `NOMINATIM_BASE_URL`, `NOMINATIM_USER_AGENT`, `NOMINATIM_COUNTRY_CODE`, `MAPS_ALLOWED_HOSTS`, `MAPS_HTTP_TIMEOUT_SECONDS`, `GEOCODE_CACHE_TTL_SECONDS` |
| Tavily | `TAVILY_ENABLED`, `TAVILY_API_KEY`, `TAVILY_BASE_URL`, `TAVILY_ALLOWED_HOSTS`, `TAVILY_MAX_SEARCHES_PER_TRIP`, `TAVILY_CACHE_TTL_SECONDS`, `TAVILY_NEGATIVE_CACHE_TTL_SECONDS`, `TAVILY_TIMEOUT_SECONDS`, `TAVILY_SNIPPETS_FOR_EXTRACTION`, `ATTRACTION_SNIPPET_MAX_CHARS`, `TAVILY_EXCLUDED_DOMAINS`, `ATTRACTIONS_PER_DESTINATION` |
| Planning rules | `BOOKING_ALLOWED_HOSTS`, `FUEL_COST_PER_KM`, `MAX_DRIVING_HOURS_PER_DAY`, `DRIVING_LATEST_ARRIVAL_HOUR`, `MIN_STAY_HOURS_PER_DESTINATION`, `FOOD_ESTIMATE_PER_DAY_PER_TRAVELER`, `BUDGET_BUFFER_PERCENT` |
| Estimate inputs | `ESTIMATE_TRAIN_*_INR_PER_KM`, `ESTIMATE_BUS_*_INR_PER_KM`, `ESTIMATE_FLIGHT_*_INR`, `ESTIMATE_*_SPEED_*_KMPH`, `ESTIMATE_*_OVERHEAD_*_HOURS`, `ESTIMATE_TRAIN_DISTANCE_THRESHOLD_KM`, `ESTIMATE_HOTEL_*_INR`, `ESTIMATE_FOOD_*_PER_DAY_PER_TRAVELER`, `ESTIMATE_LOCAL_TRANSPORT_*_PER_DAY_PER_TRAVELER` |
| RAG | `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `RAG_ENABLED`, `EMBEDDING_MODEL`, `EMBEDDING_CACHE_DIR`, `RAG_TOP_K`, `RAG_SCORE_THRESHOLD`, `RAG_TIMEOUT_SECONDS`, `RAG_MODEL_LOAD_TIMEOUT_SECONDS`, `RAG_CACHE_TTL_SECONDS` |
| Email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_TIMEOUT_SECONDS`, `SMTP_FROM_EMAIL`, `DEV_OTP_EMAIL_FALLBACK_ENABLED` |
| OTP | `OTP_EXPIRY_MINUTES`, `OTP_MAX_ATTEMPTS`, `OTP_RESEND_COOLDOWN_SECONDS`, `RESET_GRANT_EXPIRY_MINUTES` |
| Login and OTP limits | `LOGIN_RATE_LIMIT_PER_IP`, `LOGIN_RATE_LIMIT_PER_EMAIL`, `LOGIN_RATE_LIMIT_WINDOW_SECONDS`, `OTP_REQUEST_RATE_LIMIT_PER_IP`, `OTP_REQUEST_RATE_LIMIT_PER_EMAIL`, `OTP_REQUEST_RATE_LIMIT_WINDOW_SECONDS`, `OTP_VERIFY_RATE_LIMIT_PER_IP`, `OTP_VERIFY_RATE_LIMIT_PER_EMAIL`, `OTP_VERIFY_RATE_LIMIT_WINDOW_SECONDS` |
| Temporary chat | `TEMPORARY_CHAT_TTL_SECONDS`, `TEMPORARY_CHAT_MAX_MESSAGES`, `TEMPORARY_CHAT_MAX_BYTES`, `TEMPORARY_CHAT_RATE_LIMIT_PER_IP`, `TEMPORARY_CHAT_RATE_LIMIT_PER_SESSION`, `TEMPORARY_CHAT_RATE_LIMIT_WINDOW_SECONDS` |
| Planning admission | `PLANNING_RUNS_PER_HOUR`, `PLANNING_RUNS_PER_DAY`, `PLANNING_RUNS_PER_HOUR_GUEST`, `PLANNING_RUNS_PER_TEMP_SESSION`, `PLANNING_MAX_CONCURRENT`, `PLANNING_STREAM_MAX_SECONDS`, `PLANNING_STREAM_TTL_SECONDS`, `PLANNING_STREAM_HEARTBEAT_SECONDS`, `GROQ_DAILY_CALL_BUDGET`, `TAVILY_DAILY_SEARCH_BUDGET` |
| Cleanup | `CLEANUP_ENABLED`, `CLEANUP_INTERVAL_SECONDS`, `CLEANUP_BATCH_SIZE` |
| Tracing | `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `LANGSMITH_ENDPOINT` |
| Compose-only | `DEVSAFAR_ENV_FILE`, `API_PORT`, `REDIS_PORT` |
| Tests-only | `TEST_DATABASE_URL`, `TEST_REDIS_URL` |

## Migrations and running the API

From the repository root, `./dev.ps1` starts the frontend and API. Use
`./backend/dev.ps1` from the root or `./dev.ps1` from `backend` when Vite is already
running. The backend-only launcher uses the project's Python 3.12 environment on
port `8011` and leaves Vite running. It waits for PostgreSQL and Redis and applies
migrations before starting the API. Add `-SkipDependencies` to use already-running services.

If a bare `uvicorn` command shows Python 3.14, `No module named 'langgraph'`, or port
`8000`, stop that process with `Ctrl+C` and use the backend launcher. Bare `uvicorn`
uses the executable on your shell's PATH and its own default port.

To start the API manually after PostgreSQL and Redis are ready, run from `backend`:

```powershell
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8011 --reload
```

The Compose `app` profile also publishes the API on host port `8011` by default. Run
one API instance at a time. Liveness is `GET /api/v1/health`. Readiness is
`GET /api/v1/ready` and checks only PostgreSQL and Redis.

Planning SSE reads use a dedicated Redis connection. Its socket timeout is always larger
than the bounded `XREAD BLOCK` interval, while ordinary Redis commands use
`REDIS_SOCKET_TIMEOUT_SECONDS`. A Redis read timeout becomes a heartbeat; bounded
connection failures produce a safe terminal SSE failure instead of escaping the response.

Attraction extraction uses `max_completion_tokens`, because reasoning tokens count toward
the generated completion budget. GPT-OSS extraction defaults to low reasoning effort and
excludes reasoning text. An empty `finish_reason=length` result gets one larger-budget
retry; all attempts still share the three-call per-city cap and Redis-backed Groq budget.

## How estimates work and what they are not

The estimate engine is deterministic Python and makes no external calls. Road distance
comes from the configured maps result; flight geometry uses the two already-geocoded city
points; when a map distance is absent but both cities have reviewed airport coordinates,
their great-circle distance is used only as a labelled `rough planning range` fallback.
Decimal arithmetic applies configurable rate ranges for road, train, bus, flight,
hotel tiers, food, and local transport. Every generated price is labelled `estimate`, has
a source and timestamp, and carries the note `rough planning range`.

These numbers are **not fares, timetables, availability, or booking quotes**. A missing
distance stays unknown when neither map distance nor reviewed coordinates exist. A flight
stays unknown when either city is absent from the
reviewable airport mapping. Non-road feasibility stays unverified until an actual
timetable provider is added. No estimate is ever promoted to `live_quote`.

**PLACEHOLDER - owner must verify every default below against official sources before
production use.** The detailed verification checklist is
[`ESTIMATE_RATES_TO_VERIFY.md`](../docs/ESTIMATE_RATES_TO_VERIFY.md).

| Config keys | Placeholder defaults | Meaning |
|---|---:|---|
| `FUEL_COST_PER_KM` | 12.00 | Private-road cost per kilometre |
| `ESTIMATE_TRAIN_SLEEPER_INR_PER_KM`, `ESTIMATE_TRAIN_3AC_INR_PER_KM`, `ESTIMATE_TRAIN_2AC_INR_PER_KM` | 0.75 / 1.50 / 2.25 | Train class range |
| `ESTIMATE_BUS_ORDINARY_INR_PER_KM`, `ESTIMATE_BUS_AC_INR_PER_KM`, `ESTIMATE_BUS_SLEEPER_INR_PER_KM` | 1.20 / 2.00 / 2.50 | Bus type range |
| `ESTIMATE_FLIGHT_BASE_MIN_INR`, `ESTIMATE_FLIGHT_BASE_MAX_INR` | 2500 / 4500 | Flight base range |
| `ESTIMATE_FLIGHT_PER_KM_MIN_INR`, `ESTIMATE_FLIGHT_PER_KM_MAX_INR` | 3.00 / 7.00 | Flight distance rate range |
| `ESTIMATE_FLIGHT_MIN_FARE_MIN_INR`, `ESTIMATE_FLIGHT_MIN_FARE_MAX_INR` | 3000 / 5000 | Flight minimum range |
| `ESTIMATE_ROAD_SPEED_MIN_KMPH`, `ESTIMATE_ROAD_SPEED_MAX_KMPH` | 40 / 65 | Road formula speed range |
| `ESTIMATE_TRAIN_SPEED_MIN_KMPH`, `ESTIMATE_TRAIN_SPEED_MAX_KMPH` | 45 / 70 | Train formula speed range |
| `ESTIMATE_BUS_SPEED_MIN_KMPH`, `ESTIMATE_BUS_SPEED_MAX_KMPH` | 35 / 55 | Bus formula speed range |
| `ESTIMATE_FLIGHT_SPEED_MIN_KMPH`, `ESTIMATE_FLIGHT_SPEED_MAX_KMPH` | 650 / 800 | Flight formula speed range |
| `ESTIMATE_TRAIN_OVERHEAD_MIN_HOURS`, `ESTIMATE_TRAIN_OVERHEAD_MAX_HOURS` | 1 / 2 | Station overhead range |
| `ESTIMATE_BUS_OVERHEAD_MIN_HOURS`, `ESTIMATE_BUS_OVERHEAD_MAX_HOURS` | 0.5 / 1 | Bus overhead range |
| `ESTIMATE_FLIGHT_OVERHEAD_MIN_HOURS`, `ESTIMATE_FLIGHT_OVERHEAD_MAX_HOURS` | 3 / 5 | Airport overhead range |
| `ESTIMATE_TRAIN_DISTANCE_THRESHOLD_KM` | 100 | Adds station-availability caution below this distance |
| `ESTIMATE_HOTEL_BUDGET_MIN_INR`, `ESTIMATE_HOTEL_BUDGET_MAX_INR` | 1000 / 1800 | Budget tier per night |
| `ESTIMATE_HOTEL_STANDARD_MIN_INR`, `ESTIMATE_HOTEL_STANDARD_MAX_INR` | 2000 / 3500 | Standard tier per night |
| `ESTIMATE_HOTEL_COMFORT_MIN_INR`, `ESTIMATE_HOTEL_COMFORT_MAX_INR` | 4000 / 6500 | Comfort tier per night |
| `ESTIMATE_FOOD_MIN_PER_DAY_PER_TRAVELER`, `ESTIMATE_FOOD_MAX_PER_DAY_PER_TRAVELER` | 400 / 800 | Food per day per traveller |
| `ESTIMATE_LOCAL_TRANSPORT_MIN_PER_DAY_PER_TRAVELER`, `ESTIMATE_LOCAL_TRANSPORT_MAX_PER_DAY_PER_TRAVELER` | 250 / 600 | Local transport per day per traveller |

The root Compose file keeps PostgreSQL and Redis as standalone defaults. The optional
application profile builds the backend, waits for both dependencies to become healthy,
runs Alembic, and then starts Uvicorn on loopback:

```powershell
docker compose -f ..\docker-compose.yml --profile app up --build
```

Set `DEVSAFAR_ENV_FILE` to an uncommitted env-file path when the default local path is not
appropriate. The FastEmbed cache is a named volume. `EMBEDDING_CACHE_DIR` can point to a
different mounted directory.

## Tests and quality checks

Tests require a real PostgreSQL database named exactly `devsafar_test` and a real Redis.
They never load `backend/.env` and never mock authentication, ownership, rate-limit, or
retention enforcement.

```powershell
$env:TEST_DATABASE_URL='postgresql+asyncpg://devsafar:replace-with-local-dev-password@127.0.0.1:5433/devsafar_test'
$env:TEST_REDIS_URL='redis://127.0.0.1:6379/15'
.venv\Scripts\ruff.exe check .
.venv\Scripts\mypy.exe app
.venv\Scripts\pytest.exe
```

The autouse fixture removes every application Settings environment variable before each
non-live test and injects only isolated test configuration. A `live` test preserves only
the explicitly supported live integration variables. This cleanup rule prevents developer
shell exports from silently changing ordinary tests.

External-service tests are opt-in:

```powershell
.venv\Scripts\pytest.exe -m live
```

Export only the provider variables needed by the selected live test. Never paste them into
the repository, test output, or issue reports.

## End-to-end smoke test

Start a migrated API and run:

```powershell
.venv\Scripts\python.exe scripts\smoke_e2e.py
.venv\Scripts\python.exe scripts\smoke_e2e.py --base-url http://127.0.0.1:8011
```

The script checks health/readiness, signup/login/profile, saved async SSE, stored trip
retrieval, one sync plan, temporary async SSE, generic forgot-password behavior, logout,
and account cleanup. It prints one `PASS` or `FAIL` per step, exits non-zero on failure,
and never prints passwords, cookies, OTPs, or tokens. No live travel-provider key is
required: stub or degraded `data_sources` are valid structural results.

The smoke account is random and is deleted at the end, including on an earlier failure
when authentication is still available.

## RAG document ingestion

Curated Markdown documents live in `app/rag/documents/`. Each non-example document must
include the provenance front matter enforced by the ingestion code. Validate locally
without embeddings or Qdrant writes:

```powershell
.venv\Scripts\python.exe scripts\ingest_knowledge.py --dry-run
```

After configuring Qdrant, Redis, and the embedding cache, ingest with:

```powershell
.venv\Scripts\python.exe scripts\ingest_knowledge.py
```

RAG content is untrusted context. It cannot override prompts or deterministic date,
budget, route, or booking-link checks, and it must not claim live fares or availability.

## Security model

- Passwords use Argon2id. JWT access tokens contain `sid` and `jti`, are sent only in an
  HttpOnly SameSite=Lax cookie, and are accepted only while the matching database session
  remains active.
- Authenticated writes use double-submit CSRF protection. Logout revokes the active
  session; password change and password reset revoke every session.
- OTP request/resend responses are generic. OTP verifiers and reset grants are keyed
  hashes; attempts, expiry, cooldown, and single use are database-enforced.
- Ownership and expiry are applied in repository queries. Cross-user and expired
  conversations, trips, messages, and streams return 404 rather than revealing existence.
- Temporary chat context is HMAC-bound to a random tab session plus token, stored only in
  Redis with TTL, never persisted in PostgreSQL, and never traced to LangSmith.
- Login, OTP, temporary-chat, saved/guest planning, per-user active-run, and global
  concurrency limits are Redis-backed. Every 429 uses the standard error body and
  `Retry-After`.
- Request bodies and message lengths are bounded. Provider snippets and RAG chunks are
  treated as data. Booking redirects must be HTTPS and match the exact host allowlist.
- API responses use `nosniff`, no-referrer, anti-framing, and no-store headers. CORS uses
  explicit origins with credentials and never allows `*`.
- Structured logging redacts configured secrets, credentials, OTPs, JWTs, cookies, email
  addresses, and connection URLs. User prompts are not logged.

## Retention and cleanup

Saved conversations have `expires_at = created_at + 7 days`; activity never extends it.
Every read rejects expired data immediately. The cleanup loop deletes conversations,
messages, trips, itinerary versions, and matching Redis planning streams in batches and is
idempotent. Temporary chat and planning streams use Redis TTLs.

Account deletion cascades through conversations, messages, trips, and itineraries.
Deletion from the active database does not instantly remove retained backups; production
backup expiry and purge procedures must match the published retention promise.

## Price sources, statuses and fallback

Flight and hotel prices follow one deterministic chain:

1. Reuse the short-lived Redis result for the exact same query.
2. If enabled and within both SerpApi counters, request a current Google Flights or
   Google Hotels search result through SerpApi.
3. After provider failure, use one or two comparable rows as `previous`, or three or more
   rows as an `estimated` median with observed min/max and sample count.
4. If history is unusable, use the deterministic `formula_estimate` range.
5. If the provider successfully returns no matching result, return `unavailable` and stop;
   do not substitute history or a formula.

`live_search_result` means only that the provider returned a numeric search result now. It
is never a booking claim, every quote is `bookable=false`, and the response states that it
is a search result rather than a confirmed booking. Unknown amounts remain `null`, never
zero. Budget totals include only numeric components and list unavailable components in
`omitted_categories`. `known_subtotal` and `estimated_total_min` sum each category's
`amount` or lower bound; `estimated_total_max` uses each amount or upper bound. Provider
search components are also summed into `live_based_total_min/max`, while formula,
historical, and configured-rule components go into `estimate_based_total_min/max`.
`mixed_confidence=true` means both groups are present; it is not a guaranteed combined
price.

| Key | Default | Purpose |
|---|---:|---|
| `GOOGLE_SERP_API_KEY` | empty | Owner-supplied SerpApi secret; never commit it. |
| `SERPAPI_ENABLED` | `false` | Enables current flight/hotel searches when a key exists. |
| `SERPAPI_MONTHLY_BUDGET` | `250` | Shared Redis-backed monthly flight + hotel call cap. |
| `SERPAPI_MAX_SEARCHES_PER_TRIP` | `3` | Per-trip call cap after cache lookup. |
| `FLIGHT_CACHE_TTL_SECONDS` | `900` | Exact-query flight cache TTL. |
| `HOTEL_CACHE_TTL_SECONDS` | `1800` | Exact-query hotel cache TTL. |
| `PRICE_HISTORY_ENABLED` | `true` | Enables storage of successful live provider quotes. |
| `PRICE_HISTORY_MAX_AGE_DAYS` | `90` | Maximum observation age for fallback comparison. |
| `PRICE_HISTORY_RETENTION_DAYS` | `180` | Cleanup retention for anonymized price rows. |
| `ALLOW_DEMO_PRICE_DATA` | `false` | Allows explicitly demo-tagged rows in fallback. |

Price history stores no prompt, user ID, conversation ID, or trip ID. Provider terms for
caching and storing search results must be checked and approved by the owner before live
use. Set `PRICE_HISTORY_ENABLED=false` to disable storing new provider results.

### Train, bus, and weather providers

- RailRadar is opt-in and uses the verified trains-between-stations schedule endpoint.
  Its current public endpoint reference does not expose a verifiable fare response
  contract, so this code does **not** guess a fare call. RailRadar times are display-only;
  train prices remain labelled formula/history estimates and never imply seat availability.
- `app/data/city_stations.json` maps reviewed city aliases to station codes. Unknown cities
  do not trigger a provider call. `app/data/popular_trains.json` intentionally starts as
  `[]`; an owner may add reviewed train records in a future task, but train numbers must
  never be invented from memory.
- Qrail is not called even when `QRAIL_ENABLED=true`: its current public authenticated REST
  endpoint and response contract could not be verified. The startup warning makes this
  explicit.
- The Apify actor `maximedupre~redbus` is an **unofficial scraped-listing source**. Every
  result keeps that warning, price is per seat, returned seat information is copied only
  when present, and a listing is never a confirmed booking. Each cache miss may run a paid
  actor, so both monthly and per-trip Redis counters apply.
- WeatherAPI supplies only dates in the configured free-plan three-day window. A farther
  date is `unavailable`; today's weather is never substituted as a future forecast.
  Open-Meteo is used only after WeatherAPI failure and only after coordinates resolve from
  the existing geocoder/cache. Open-Meteo output includes CC BY 4.0 attribution. A
  `stale_snapshot` can represent current conditions only when its age is at most 60 minutes.
  The public Open-Meteo free endpoint is for non-commercial use; production/commercial use
  needs owner review and the appropriate service plan.
- Train, bus, weather, flight, and hotel work is launched concurrently. Provider schedule
  times remain display data and cannot by themselves change feasibility to `true`.

| Key | Default | Purpose |
|---|---:|---|
| `RAIL_RADAR_API_KEY` | empty | Owner-supplied RailRadar secret; sent as a Bearer header. |
| `RAILRADAR_ENABLED` | `false` | Enables verified RailRadar schedule discovery. |
| `RAILRADAR_MONTHLY_BUDGET` | `100` | Local monthly request guard. |
| `RAILRADAR_PER_MINUTE` | `10` | Local per-minute request guard. |
| `RAILRADAR_MAX_CALLS_PER_TRIP` | `3` | Per-trip RailRadar call cap after cache lookup. |
| `TRAIN_CACHE_TTL_SECONDS` | `1800` | Exact train-query cache TTL. |
| `TRAIN_DEFAULT_CLASSES` | `SL,3A,2A` | Ordered configured class codes; no availability claim. |
| `TRAIN_DEFAULT_QUOTA` | `GN` | Configured quota context for comparable history. |
| `QRAIL_API_KEY` | empty | Reserved owner key; unused until docs are verifiable. |
| `QRAIL_ENABLED` | `false` | Safe-disabled; currently emits a warning and makes no call. |
| `APIFY_API_KEY` | empty | Owner-supplied Apify token; sent as a Bearer header. |
| `BUS_PROVIDER_ENABLED` | `false` | Enables the unofficial redBus actor source. |
| `APIFY_MONTHLY_RUN_BUDGET` | `50` | Local monthly paid-run guard. |
| `BUS_MAX_RUNS_PER_TRIP` | `1` | Per-trip actor-run cap after cache lookup. |
| `BUS_CACHE_TTL_SECONDS` | `900` | Exact bus-query cache TTL. |
| `WEATHER_API_KEY` | empty | Owner-supplied WeatherAPI key. |
| `WEATHER_ENABLED` | `false` | Enables WeatherAPI with Open-Meteo fallback. |
| `WEATHER_CACHE_TTL_SECONDS` | `3600` | Exact destination/date forecast cache TTL. |

### Connecting routes

When a trip leg lacks a mapped local airport or railway station, the response can
include up to three nearby airport or station alternatives. Airports are ranked
within 350 km and stations within 150 km by straight-line distance to the
destination's mapped reference point. A road transfer links the airport to a
station before the onward train. When the destination does not have a mapped
station, a road leg connects the arrival station to the destination. Road
directions are also available as a fallback.

The offline airport snapshot uses Indian locations marked for scheduled service in
[OurAirports](https://ourairports.com/data/) (public domain). Station coordinates
come from [DataMeet Indian Railways](https://github.com/datameet/railways) (CC0).
The curated JSON catalogs override matching codes, including the
[Indian Railways North Central zone stations](https://indianrailways.gov.in/station_name.pdf)
and [Noida International Airport](https://www.niairport.in/en/passengers/transport/transport/public-transport)
transfer to Palwal. A catalog entry is a geographic candidate. It cannot confirm
current passenger service. Refresh both snapshots explicitly with
`python scripts/refresh_connection_catalog.py` from the backend directory.

For places without catalog coordinates, set `MAPS_PROVIDER=osm` to use the
configured geocoder. The existing flight and rail providers are used when
configured and within their existing limits. Search results apply to individual
segments. Alternatives do not establish connection feasibility, guaranteed fares,
or a through ticket, and they do not change the selected trip budget.

## Known limitations

- Hotel results are labelled stubs unless an approved provider is configured.
- There are no fabricated live fares, room inventories, seat counts, or confirmed
  bookings; unavailable prices remain unknown.
- Current deterministic feasibility is road-focused. Non-road transport entries are
  comparison/redirect metadata, not verified schedules.
- The public OSRM demo server is testing-only and must not be treated as a production SLA.
- Nominatim use must follow its usage policy, including an identifying user agent, caching,
  low request volume, attribution, and migration to an approved production service when
  traffic grows.
- The LangGraph checkpointer remains deferred; saved results persist in application tables.

## Deployment checklist

- [ ] Terminate HTTPS at a trusted load balancer or reverse proxy; enable secure cookies.
- [ ] Store all secrets in a managed secrets manager; keep env files out of images and Git.
- [ ] Rotate `SECRET_KEY`, database, Redis, SMTP, Groq, Tavily, Qdrant, and LangSmith keys
      through a rehearsed rotation procedure.
- [ ] Put a WAF and rate-aware edge controls in front of the API.
- [ ] Restrict database, Redis, Qdrant, and provider egress networking by least privilege.
- [ ] Run Alembic before application rollout and use health/readiness gates.
- [ ] Configure encrypted PostgreSQL backups, test restores, document backup retention,
      and ensure expiry/purge timing matches the seven-day chat policy and account deletion
      disclosures.
- [ ] Persist and monitor the embedding cache volume; do not bake downloaded models or
      secrets into the image.
- [ ] Alert on readiness failures, authentication abuse, 429 spikes, cleanup failures,
      provider degradation, and planning timeouts without logging sensitive payloads.
