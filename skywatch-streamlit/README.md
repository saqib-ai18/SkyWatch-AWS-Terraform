# SkyWatch — airspace board

A Streamlit dashboard over the SkyWatch analytics API
(API Gateway → Query Lambda → DynamoDB).

The visual language is borrowed from **ATC flight progress strips** — the
printed slips a controller slides across a board — rather than a generic
metrics dashboard. One strip per contact, monospace data blocks, hard rules,
and the navy/teal/coral palette from the SkyWatch deck so the dashboard and
the presentation read as one project.

## Panels

| Tab | Shows |
|---|---|
| **Strip board** | One flight strip per contact: callsign, type, level, speed, heading, vertical rate, squawk. Emergency squawks turn the strip coral. |
| **Position plot** | Contacts on a map, plus phase and aircraft-type breakdowns. |
| **Track** | Altitude profile and ground track for one aircraft over time. |
| **Alerts** | Emergency squawks (7500/7600/7700) and rapid descents in the window. |

The **Track** tab is the one that only works because of Phase 3: the
DynamoDB table keys on `icao24` + `snapshot_time`, so one aircraft's history
is a single Query. Phase 2 overwrote by `icao24` and structurally could not
do this.

## Run locally

```powershell
cd skywatch-streamlit
pip install -r requirements.txt
streamlit run app.py
```

Then paste your API URL into the sidebar:

```powershell
cd ..\skywatch-phase3
terraform output -raw api_base_url
```

Or set it once so you don't have to paste it each time:

```powershell
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
# edit it and put your API URL in
```

`secrets.toml` is gitignored — the URL never gets committed.

## Demo mode

Toggle **Use demo data** in the sidebar to render the board from a fixed
sample. This exists for a practical reason: the Learner Lab gets torn down
between sessions, and a portfolio link that shows a connection error is
worse than one that shows the design working. Demo mode is on by default
when no API URL is set.

## Deploy (Streamlit Community Cloud)

1. Push this folder to GitHub.
2. streamlit.io/cloud → **New app** → pick the repo → main file `app.py`.
3. In **Advanced settings → Secrets**, add:
   ```toml
   API_BASE_URL = "https://xxxx.execute-api.us-east-1.amazonaws.com"
   ```
4. Deploy.

Two things to know before you point a public dashboard at the lab:

- **The lab expires.** When the stack is destroyed the app falls back to a
  clear error; switch demo mode on for a link that always looks right.
- **The API is public and unauthenticated.** It is throttled at the gateway
  (10 req/s), but a public dashboard means public traffic against your lab
  account. For a portfolio link, demo mode is the safer default.

Hugging Face Spaces works too — create a Space with the Streamlit SDK, push
these files, and set `API_BASE_URL` as a Space secret.

## Files

```
app.py                          the dashboard
requirements.txt                streamlit, requests, pandas
.streamlit/config.toml          theme
.streamlit/secrets.toml.example copy to secrets.toml and fill in
```

## Note on the API

The dashboard calls `/aircraft?limit=N`. That `limit` parameter was added to
`lambda/query.py` in Phase 3 for this dashboard — the endpoint previously
returned a fixed sample of 10, which is too few to plot. Re-apply Phase 3 if
your deployed API predates that change:

```powershell
cd skywatch-phase3
terraform apply
```
