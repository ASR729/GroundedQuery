# Production configuration

GroundedQuery supports a provider-neutral hosted architecture:

- Streamlit Community Cloud for the frontend.
- A separately hosted Agent API.
- A separately hosted Model API.
- A managed PostgreSQL database.
- A persistent MLflow metadata database and separate artifact store.

No specific cloud provider is required. The examples below use HTTPS URLs and
S3-compatible object storage because those are supported by the current
application and MLflow dependencies; they do not require a specific vendor.

## Database

Configure the application with:

```text
POSTGRES_HOST
POSTGRES_PORT
POSTGRES_USER
POSTGRES_PASSWORD
POSTGRES_DB
POSTGRES_SSLMODE
READONLY_DATABASE_URL
OPS_READONLY_DATABASE_URL
```

`READONLY_DATABASE_URL` is canonical for Agent queries. `DATABASE_URL` is retained
only as a legacy fallback and is ignored when `READONLY_DATABASE_URL` is set.
Use `sslmode=require` or the managed provider's required TLS mode for external
PostgreSQL. Database URLs should be supplied as secrets, not committed to source.

The managed database must contain the application owner, `agent_ro`, and
`ops_ro` roles before the services start. `agent_ro` must have `CONNECT` and
`SELECT` only on `gold`, with `default_transaction_read_only=on` and a
10-second statement timeout. `ops_ro` must have `CONNECT` and `SELECT` only on
`ops`, with `default_transaction_read_only=on` and a 5-second statement timeout.
Use `scripts/init_db.py` from a controlled administrative environment to create
these roles and grants; this repository does not execute remote database changes.

## MLflow metadata and artifacts

MLflow has two independent persistence layers:

1. `MLFLOW_BACKEND_STORE_URI` stores experiments, runs, registered models, and
   aliases.
2. `MLFLOW_ARTIFACTS_DESTINATION` stores the model files and reference artifacts.

The Model API loads registered models through `MLFLOW_TRACKING_URI`; it does not
load artifacts directly from the database. Configure the tracking URI to the
reachable MLflow server and ensure the server and Model API can read the same
artifact destination.

For local Docker, the existing PostgreSQL metadata database and `/mlartifacts`
volume remain the defaults. Hosted deployments should provide a managed
PostgreSQL metadata URI and a persistent object-store destination. An
S3-compatible destination can use:

```text
MLFLOW_ARTIFACTS_DESTINATION=s3://<bucket>/<prefix>
MLFLOW_S3_ENDPOINT_URL=https://<s3-compatible-endpoint>
AWS_ACCESS_KEY_ID=<secret>
AWS_SECRET_ACCESS_KEY=<secret>
AWS_DEFAULT_REGION=<region-or-provider-setting>
```

Keep object-store credentials in hosting secrets. Do not commit credentials or
use a container filesystem as the only production artifact store.

Verify the setup with these checks:

1. MLflow `/health` responds successfully.
2. A test run and registered model can be written.
3. The model artifact is readable from the configured destination.
4. The Model API resolves the `champion` alias and loads the registered model.
5. Restarting the MLflow and Model API services does not change the model URI.

If the artifact store is unavailable, MLflow registration/loading fails explicitly;
the Model API remains alive and reports degraded health until the model is
available.

## API and LLM configuration

Hosted Agent and Model APIs should use:

```text
LLM_PROVIDER=groq
GROQ_API_KEY=<secret>
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_MODEL=llama-3.3-70b-versatile
GROQ_TIMEOUT_SECONDS=30
GROQ_MAX_RETRIES=3
REQUIRE_API_TOKENS=true
```

The Agent and Model APIs require distinct bearer tokens:

```text
AGENT_API_TOKEN=<secret>
MODEL_API_TOKEN=<secret>
```

The UI sends each token only to its corresponding API. Health endpoints remain
public. Local development can leave `REQUIRE_API_TOKENS=false` and omit tokens;
hosted deployments must set it to `true`.

## Runtime tuning

```text
LOW_MEMORY_MODE=1
DB_POOL_SIZE=2
DB_MAX_OVERFLOW=2
ML_N_JOBS=1
MODEL_NAME=mandi-price-forecaster
REPORT_DIR=reports
FORCE_RETRAIN=0
AGENT_AUDIT_LOG=
```

Optional ingestion remains disabled with `INGEST_MODE=skip`. Set
`DATA_GOV_API_KEY` and `MANDI_RESOURCE_ID` only when live ingestion is explicitly
desired.
