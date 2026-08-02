# SkyWatch — Phase 3: the full async pipeline

Completes the architecture from the approved proposal. Phase 2 was one
synchronous Lambda behind an API. Phase 3 is the decoupled pipeline:

```
EventBridge (every 5 min)
      ↓
  Poller Lambda ──► adsb.lol → airplanes.live → adsb.fi   (failover)
      ├──► S3            raw snapshot archive
      └──► SQS           pointer message  ──► [DLQ after 3 failures]
                              ↓
                        Detector Lambda    enrich · classify
                              ├──► DynamoDB   time series (icao24 + snapshot_time)
                              └──► SNS        event alerts
                                     
  API Gateway ──► Query Lambda ──► DynamoDB   analytics read API
  CloudWatch: custom metrics · 3 alarms · dashboard
```

Everything runs under **LabRole** in **us-east-1**. No IAM role is created.

## What changed from Phase 2, and why

**Multi-source failover.** OpenSky blocks AWS IP ranges; adsb.lol then began
timing out from Lambda too. A single hard-coded source makes the pipeline
hostage to one provider's firewall. The poller now tries three sources in
order with a short per-source timeout, so a blocked source costs throughput,
not availability. It also emits a `SourceFailure` metric per source, so you
can see which ones are refusing AWS traffic.

**Claim-check via S3.** A snapshot of 1,000+ aircraft is far larger than the
256 KB SQS message limit. The poller writes the snapshot to S3 and the queue
carries only `{bucket, key, count}`. This is why S3 sits in the pipeline
rather than being a bolt-on archive.

**Real time-series storage.** Phase 2 keyed DynamoDB on `icao24` alone, so
every poll overwrote the last position and no history survived — a finding
from the Session 6 review. The table now uses `icao24` + `snapshot_time`, so
a Query on one aircraft returns its whole track. `TimeIndex`
(`snapshot_day` + `snapshot_time`) answers the other direction — everything
recent, across all aircraft — without a Scan. TTL expires rows after
`ttl_days` so the table cannot grow without bound.

**Failures are no longer swallowed.** The detector lets exceptions propagate,
so SQS retries and, after 3 attempts, parks the message in the DLQ where an
alarm fires. Phase 2's best-effort write hid failures.

## Deploy

```powershell
cd skywatch-phase3
terraform init
terraform fmt -recursive
terraform validate
terraform apply
```

Optional: get the SNS alerts by email (AWS sends a confirmation link you
must click):

```powershell
terraform apply -var="alert_email=you@example.com"
```

## Set the secret (out of band — never in the repo)

```powershell
'{"lat":50.11,"lon":8.68,"radius_nm":250,"api_key":""}' | Out-File -Encoding ascii cfg.json
aws secretsmanager put-secret-value --secret-id skywatch/adsb/config --secret-string file://cfg.json --region us-east-1
del cfg.json
```

To pin a specific source order, add a `sources` list to that JSON:

```json
{"lat":50.11,"lon":8.68,"radius_nm":250,"api_key":"",
 "sources":["https://api.airplanes.live/v2/point/{lat}/{lon}/{radius}",
            "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}"]}
```

## Verify the pipeline

**1. Fire a poll immediately** instead of waiting for the schedule:

```powershell
aws lambda invoke --function-name skywatch-poller --region us-east-1 out.json ; type out.json
```

Expect `{"ok": true, "aircraft_fetched": N, "source": "...", "s3_key": "..."}`.
The `source` field tells you which provider actually answered.

**2. Confirm the detector consumed it** (wait ~15 seconds):

```powershell
aws logs tail /aws/lambda/skywatch-detector --region us-east-1 --since 5m
```

**3. Query the API:**

```powershell
$api = terraform output -raw api_base_url
curl.exe "$api/health"
curl.exe "$api/aircraft"
curl.exe "$api/stats?minutes=60"
curl.exe "$api/emergencies?minutes=120"
```

**4. The time-series payoff** — take any `icao24` from `/aircraft` and pull
its track. After several polls this returns multiple points:

```powershell
curl.exe "$api/aircraft/3c6abc"
```

**5. Dashboard:** `terraform output dashboard_url`

## If all three sources are blocked

The poller raises, the `skywatch-poller-errors` alarm fires, and
`skywatch-no-data-ingested` fires too. That is the system working as
designed — it tells you loudly instead of silently storing nothing. Check
which sources failed:

```powershell
aws logs tail /aws/lambda/skywatch-poller --region us-east-1 --since 15m
```

Every attempt is logged as `source OK:` or `source FAILED:` with the reason.
If all three refuse AWS traffic, that is an external-dependency problem, not
a config one — raise it rather than working around it.

## Cost and teardown

Everything here scales to zero except S3 storage (pennies, and snapshots
expire after 7 days) and DynamoDB storage (bounded by TTL). A 5-minute
schedule is ~8,600 invocations/month, comfortably inside the free tier.

**The schedule keeps running until you destroy it**, so tear down at the end
of a session:

```powershell
terraform destroy
```

## Files

```
versions.tf       providers, us-east-1
variables.tf      schedule, alert_email, ttl_days
data.tf           LabRole + account id (read-only)
locals.tf         names and tags
storage.tf        Secrets Manager, DynamoDB time series, S3 archive + lifecycle
messaging.tf      SQS + DLQ + redrive, SNS topic + optional subscription
lambdas.tf        poller / detector / query, packaging, SQS event source mapping
eventbridge.tf    the schedule and its invoke permission
apigw.tf          HTTP API, 5 routes, throttled stage
observability.tf  log groups, 3 alarms, dashboard
outputs.tf        URLs, names, ARNs
lambda/poller.py    fetch with failover → S3 → SQS
lambda/detector.py  SQS → enrich/classify → DynamoDB + SNS
lambda/query.py     analytics read API
```
