# Streamlit Community Cloud deployment

This guide configures only the Streamlit frontend. Streamlit Community Cloud
does not host the FastAPI services, PostgreSQL, or MLflow server.

## Prerequisites

Before creating the Streamlit app:

1. Deploy the Agent API and Model API on services that provide HTTPS endpoints.
2. Configure managed PostgreSQL and MLflow for those APIs.
3. Set strong, distinct `AGENT_API_TOKEN` and `MODEL_API_TOKEN` values.
4. Ensure the Model API has a registered model with the `champion` alias.

## Create the app

1. Push this repository to GitHub later, using the intended branch.
2. In Streamlit Community Cloud, create an app from that repository and branch.
3. Select `ui/streamlit_app.py` as the main file.
4. Add the following secrets in the app settings:

```toml
AGENT_API_URL = "https://your-agent-api.example.com"
MODEL_API_URL = "https://your-model-api.example.com"
AGENT_API_TOKEN = "<secret>"
MODEL_API_TOKEN = "<secret>"
REQUIRE_API_TOKENS = "true"
REQUIRE_HTTPS_BACKEND_URLS = "true"
```

Do not put the tokens in the repository, query parameters, or frontend JavaScript.
The UI reads environment variables first and uses Streamlit secrets as a
fallback. Local development does not require a secrets file.

## Verify

1. Open the app and confirm the page renders without a backend request.
2. Refresh the System health tab.
3. Confirm the public `/health` endpoints return successfully.
4. Submit an Agent question and confirm the request succeeds with the Agent token.
5. Submit a forecast and confirm the request succeeds with the Model token.
6. Confirm the UI never sends the Agent token to the Model API or the Model token
   to the Agent API.

## Troubleshooting

- **Missing secrets:** verify all four URL/token secrets exist and the boolean
  flags are strings such as `"true"`.
- **401 responses:** verify the UI token matches the corresponding API token.
- **Mixed-content or HTTPS errors:** use HTTPS URLs for both APIs and enable
  `REQUIRE_HTTPS_BACKEND_URLS`.
- **Timeouts:** confirm the API services are running and reachable from the
  public network, and check their logs without exposing authorization headers.
- **Unavailable model:** verify the MLflow tracking URI, artifact destination,
  registered model, and `champion` alias.
- **Unavailable database:** verify managed PostgreSQL connectivity, TLS settings,
  and the `agent_ro`/`ops_ro` role grants.
