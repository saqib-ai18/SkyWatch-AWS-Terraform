Capstone Project Handover · SkyWatch

**Capstone Project --- Full Handover**

SkyWatch --- Serverless Airspace Monitoring Pipeline

Everything you need to understand, run, and defend the project ·
Sacharith & Farhan · us-east-1

# **1 What this project is**

SkyWatch is a serverless airspace monitoring and analytics pipeline,
built entirely as Terraform code in the AWS Academy Learner Lab. Every
five minutes it polls live ADS-B aircraft positions for a region of sky,
enriches every aircraft, classifies notable events, accumulates the
results as a time series, publishes alerts, and serves the whole thing
through a public analytics API with a dashboard on top.

It is a serverless design --- there are no servers we manage. Everything
runs on managed AWS services, provisioned from code, in us-east-1, well
under the \$100 budget. The one exception is the dashboard, which is a
container, and that is a deliberate choice explained in section 5.

**In one sentence:** EventBridge fires a poller Lambda; the poller
fetches aircraft and puts a pointer on SQS; a detector Lambda enriches
and classifies them, writes a time series to DynamoDB and alerts to SNS;
API Gateway and a query Lambda serve it back out.

# **2 The essentials (memorise these)**

  -----------------------------------------------------------------------
  **Item**             **Value**
  -------------------- --------------------------------------------------
  **Project name**     SkyWatch --- regional airspace monitoring pipeline

  **Team**             Sacharith & Farhan

  **Region**           us-east-1 (only)

  **Environment**      AWS Academy Learner Lab

  **IaC tool**         Terraform

  **Compute choice**   AWS Lambda (serverless) --- 3 functions

  **External API**     adsb.lol, with failover to airplanes.live and
                       adsb.fi --- free, keyless

  **Region monitored** 250 nm radius around Frankfurt (50.11, 8.68) ---
                       set in Secrets Manager, not in code

  **Poll cadence**     rate(5 minutes) via EventBridge

  **Language           Python 3.12, standard library + boto3 only
  (handlers)**         

  **Dashboard**        Streamlit --- local, Streamlit Cloud, or ECS
                       Fargate

  **Execution role**   LabRole (referenced, never created)
  -----------------------------------------------------------------------

# **3 The AWS services (each does real work)**

  -----------------------------------------------------------------------
  **Service**          **What it does here**
  -------------------- --------------------------------------------------
  **AWS Lambda**       Three functions. Poller: fetches aircraft with
                       source failover. Detector: enriches, classifies,
                       stores. Query: serves the read API. Serverless ---
                       scales to zero, no idle cost.

  **Amazon             The schedule. Fires the poller every five minutes,
  EventBridge**        which is what turns a request-driven service into
                       a pipeline that accumulates history on its own.

  **Amazon SQS (+      Decouples the poller from the detector. A poll
  DLQ)**               always completes even if processing is slow;
                       failed messages retry three times, then park in
                       the dead letter queue instead of vanishing.

  **Amazon DynamoDB**  The time series. Partition key icao24, sort key
                       snapshot_time --- one row per aircraft per poll. A
                       TimeIndex GSI answers \'everything recent\'. TTL
                       expires rows after 7 days. On-demand billing = no
                       idle cost.

  **Amazon S3**        Raw snapshot archive, and the claim-check store: a
                       snapshot is far larger than the 256 KB SQS limit,
                       so the queue carries only the S3 key. Lifecycle
                       rule expires objects after 7 days.

  **AWS Secrets        Holds the runtime query config (lat/lon/radius)
  Manager**            plus a slot for an API key. Read on every
                       invocation, never in code or in the repo.

  **Amazon SNS**       Event alert fan-out. The detector publishes
                       emergency squawks and rapid descents; alarms
                       publish here too.

  **Amazon API         The public HTTPS front door (HTTP API). Five
  Gateway**            routes map to the query Lambda. Throttled at 10
                       req/s because the endpoint is unauthenticated.

  **Amazon             Logs with 7-day retention, custom metrics, three
  CloudWatch**         alarms, and a dashboard covering ingestion,
                       events, source health, and queue depth.
  -----------------------------------------------------------------------

# **4 How the data flows (end to end)**

## **Ingestion path --- runs itself, every five minutes**

> EventBridge \--rate(5 minutes)\--\> Poller Lambda (LabRole)
>
> Poller \--get_secret_value\--\> Secrets Manager (lat/lon/radius)
>
> Poller \--HTTPS\--\> adsb.lol \| airplanes.live \| adsb.fi (first to
> answer wins)
>
> Poller \--put_object\--\> S3 (raw snapshot archived)
>
> Poller \--send_message\--\> SQS (POINTER only: bucket + key)
>
> SQS \--event source mapping\--\> Detector Lambda
>
> Detector \--get_object\--\> S3 (reads the snapshot back)
>
> Detector \--enrich\--\> flight phase, unit conversion
>
> Detector \--classify\--\> emergency squawks, rapid descents
>
> Detector \--batch_write\--\> DynamoDB (one row per aircraft per poll)
>
> Detector \--publish\--\> SNS (only if events were found)

## **Read path --- on demand**

> Browser / dashboard \--GET /aircraft?minutes=60&limit=50\--\> API
> Gateway
>
> API Gateway \--AWS_PROXY\--\> Query Lambda (LabRole)
>
> Query \--query\--\> DynamoDB (Query, never Scan)
>
> Query \--returns JSON\--\> caller

The service does considerably more than relay an API call. It transforms
the data, applies classification, accumulates it over time, fans out to
more than one consumer, and runs on a schedule --- four of the five
\'does something\' criteria.

# **5 The important design decisions (and why)**

## **Lambda over a container (cost)**

The workload is bursty --- a few seconds of work every five minutes.
Lambda scales to zero, so there is no idle cost and no OS or image to
manage. Fargate or EC2 would bill continuously. Trade-off accepted:
cold-start latency on the first invocation after idle.

## **Three data sources with failover (reliability)**

Originally we used the OpenSky Network. Every call from Lambda timed
out, and we proved the cause by running the identical request from a
laptop, where it worked immediately --- OpenSky blocks AWS IP ranges. We
switched to adsb.lol, and later that began timing out too. One
hard-coded provider makes the whole pipeline hostage to one company\'s
firewall policy, so the poller now tries three in order with an 8-second
timeout each. A blocked source costs throughput, not availability. A
per-source CloudWatch metric shows which providers are refusing AWS
traffic.

## **SQS between the stages over a direct invoke (reliability + performance)**

Chaining the detector directly onto the poller would tie poll rate to
processing speed, and a failing detector would fail the poll itself.
With a queue, a poll always completes, bursts are absorbed, retries are
free, and after three failures a message lands in the DLQ where an alarm
reports it.

## **The claim-check pattern over sending the payload (performance)**

A snapshot of several hundred aircraft is far larger than the 256 KB SQS
message limit. The poller writes the snapshot to S3 and the queue
carries only the key. This is also why S3 sits inside the pipeline
rather than being a bolt-on archive.

## **DynamoDB keyed on icao24 + snapshot_time over icao24 alone (correctness)**

Our first version keyed on the aircraft ID alone. Every poll overwrote
the previous position, so no history survived --- we were silently
discarding the thing the project exists to collect. We found this in our
own architecture review. Adding the timestamp as a sort key makes it a
real time series: one row per aircraft per poll, and one aircraft\'s
whole track is a single Query. A TimeIndex GSI answers the opposite
question without a Scan, and TTL keeps the table bounded.

## **DynamoDB over a relational database (cost + fit)**

RDS genuinely wins on ad-hoc SQL, and we would choose it if we needed
joins. But it bills per hour whether or not you query it, and our access
pattern is simple key lookups --- exactly what DynamoDB on-demand is
for.

## **Secrets Manager over a hard-coded value (security)**

The query config is read at runtime and set out of band with the CLI, so
it never enters code, the .tf files, or version control --- and the
monitored region can be moved by updating one secret, with no redeploy.
adsb.lol is currently keyless, so the secret holds config rather than a
credential today; the api_key slot is already wired for when that
changes.

## **LabRole via a data source over creating a role (security + lab rule)**

The Learner Lab denies iam:CreateRole. We reference the existing LabRole
through a Terraform data source and pass its ARN to all three Lambdas.
There is no aws_iam_role resource anywhere in the project.

## **API Gateway over a Lambda Function URL (operational)**

A Function URL with IAM auth cannot be opened in a browser (requests
must be SigV4-signed), and the anonymous variant is blocked by a lab
SCP. API Gateway is the clean public front door. We throttle the stage
at 10 req/s because the endpoint is unauthenticated --- a finding from
our own review.

## **A container for the dashboard, when the pipeline is serverless (deliberate contrast)**

Streamlit is a long-running stateful websocket server; it cannot run on
Lambda at all. The pipeline is bursty so Lambda is right; the dashboard
is persistent so a container is right. Different workload shape,
different compute --- the exception proves the rule rather than
contradicting it.

# **6 Lab constraints that shaped the build**

-   iam:CreateRole is denied --- we never create IAM roles; we reference
    LabRole through a data source.

-   Lambda Function URLs with authorization_type = NONE are blocked by
    an SCP (403). Allowed front doors: API Gateway, or a Function URL
    with AWS_IAM.

-   Learner Lab credentials expire every session and must be recopied
    into the AWS credentials file, session token included.

-   Secrets are created as empty containers in Terraform; the value is
    set out of band via CLI and never committed.

-   Region is locked to us-east-1.

-   Terraform state is local, so it lives and dies with the project
    folder. Working from a copied folder creates a second, amnesiac
    state that tries to recreate everything --- a real problem we hit
    and resolved with terraform import.

-   The API Gateway URL is regenerated whenever the API is recreated, so
    nothing hard-codes it; the dashboard takes it as a runtime input.

# **7 How to deploy it (from scratch)**

Prerequisites: Terraform and the AWS CLI installed, the Learner Lab
started, and fresh credentials copied in.

> cd skywatch-phase3
>
> terraform init
>
> terraform plan
>
> terraform apply \# type yes

Set the query config out of band (PowerShell --- the file method avoids
quoting problems):

> \'{\"lat\":50.11,\"lon\":8.68,\"radius_nm\":250,\"api_key\":\"\"}\' \|
>
> Out-File -Encoding ascii cfg.json
>
> aws secretsmanager put-secret-value \--secret-id skywatch/adsb/config
> \`
>
> \--secret-string file://cfg.json \--region us-east-1
>
> del cfg.json

Force a poll immediately rather than waiting for the schedule:

> aws lambda invoke \--function-name skywatch-poller \`
>
> \--region us-east-1 out.json ; type out.json
>
> \# expect: {\"ok\": true, \"aircraft_fetched\": 330, \"source\":
> \"\...\", \"s3_key\": \"\...\"}

Test the API:

> terraform output -raw api_base_url
>
> curl.exe \"\$(terraform output -raw api_base_url)/health\"
>
> curl.exe \"\$(terraform output -raw
> api_base_url)/aircraft?minutes=60&limit=50\"
>
> curl.exe \"\$(terraform output -raw api_base_url)/stats?minutes=60\"
>
> curl.exe \"\$(terraform output -raw
> api_base_url)/aircraft/\<icao24\>\" \# a track

Run the dashboard, pasting the API URL into the sidebar:

> cd ..\\skywatch-streamlit
>
> pip install -r requirements.txt
>
> streamlit run app.py

Tear down when done:

> terraform destroy \# type yes

*If apply reports resources already exist (from an earlier deploy, or a
state file that went missing), import them rather than deleting --- for
example:*

> terraform import \"aws_secretsmanager_secret.config\"
> skywatch/adsb/config
>
> terraform import \"aws_dynamodb_table.aircraft\"
> skywatch-aircraft-timeseries
>
> terraform import \"aws_lambda_function.query\" skywatch-query

*Quote the target --- PowerShell mangles unquoted dots.*

# **8 The files in the project**

  ----------------------------------------------------------------------------------
  **File**                      **What it contains**
  ----------------------------- ----------------------------------------------------
  **versions.tf**               Provider, pinned to AWS 5.x, region us-east-1.

  **variables.tf**              Schedule expression, optional alert email, TTL days.

  **data.tf**                   LabRole data source and account ID --- read only,
                                creates nothing.

  **storage.tf**                Secrets Manager container, DynamoDB time-series
                                table with GSI and TTL, S3 archive with lifecycle
                                rule.

  **messaging.tf**              SQS queue, dead letter queue, redrive policy, SNS
                                topic and optional email subscription.

  **lambdas.tf**                Packaging for all three handlers, the three
                                functions, and the SQS event source mapping.

  **eventbridge.tf**            The five-minute schedule rule, its target, and the
                                invoke permission.

  **apigw.tf**                  HTTP API, integration, five routes, throttled stage,
                                invoke permission.

  **observability.tf**          Log groups with retention, three alarms, CloudWatch
                                dashboard.

  **outputs.tf**                API URL and routes, function names, table, bucket,
                                queues, topic, dashboard link.

  **lambda/poller.py**          Fetch with multi-source failover, archive to S3,
                                enqueue the pointer.

  **lambda/detector.py**        Read from S3, enrich, classify, write the time
                                series, publish alerts.

  **lambda/query.py**           The read API: aircraft, track, stats, emergencies,
                                health.

  **skywatch-streamlit/**       The dashboard: app.py, requirements.txt, theme
                                config.

  **skywatch-dashboard-ecs/**   Optional: Dockerfile and Terraform to run the
                                dashboard on ECS Fargate behind an ALB.
  ----------------------------------------------------------------------------------

# **9 Status: done, and what\'s left**

**Built and running (the defended core):**

-   EventBridge schedule driving the poller every five minutes

-   Multi-source fetch with failover across three ADS-B providers

-   S3 raw archive and the claim-check handoff through SQS + DLQ

-   Detector enrichment: flight phase, unit conversion, emergency and
    rapid-descent classification

-   DynamoDB time series with a GSI and TTL, one row per aircraft per
    poll

-   SNS alert fan-out and three CloudWatch alarms, plus a dashboard

-   Public analytics API with five routes, throttled, and a Streamlit
    board on top

**Known gaps and honest next steps:**

-   The public API is unauthenticated. It is throttled, but an API key
    or Cognito would be the right fix.

-   Terraform state is local. An S3 backend with DynamoDB locking is the
    correct answer the moment two people share an account --- and we
    felt the absence of it during this project.

-   No distributed tracing. X-Ray across the async hops would make
    failures easier to follow.

-   Region aggregates are computed on read. Pre-aggregating hourly would
    scale better than querying raw rows.

**The one risk we watch:** external ADS-B providers increasingly
firewall cloud IP ranges --- OpenSky blocks AWS outright, and adsb.lol
has intermittently timed out from Lambda. Failover mitigates it and a
no-data-ingested alarm catches it within fifteen minutes, but it is a
dependency risk, not something we control.

# **10 Coursework completed (for reference)**

-   Terraform tasks: LabRole data source; fmt / validate / plan with an
    S3 state bucket; a DynamoDB table (PAY_PER_REQUEST).

-   Phase 1: Lambda under LabRole returning a fixed response, plus a
    secret container.

-   Phase 2: public API Gateway front door, first real external API
    call, transform and persist.

-   Phase 3: EventBridge schedule, SQS + DLQ split, detector, S3
    archive, SNS, analytics API, CloudWatch alarms and dashboard.

-   S06E01 architecture review (self-review, findings, one fix pushed:
    stage throttling).

-   S06B01 architecture deep-dive deck; S06E02 status stand-up.

-   S08E01 Pulumi load-balancer spawn showcase (N Lambda targets behind
    an ALB, hard-capped); S08B01 Pulumi-fit reflection.

-   Streamlit dashboard, plus an optional ECS Fargate deployment of it.

-   Final: ADR / handover, code walkthrough, and the project
    presentation.

SkyWatch · Sacharith & Farhan · 2026S1 Cloud Solutions
