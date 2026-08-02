# SkyWatch

A serverless airspace monitoring pipeline on AWS, defined entirely in Terraform.

Every five minutes it polls live ADS-B aircraft positions for a region of sky,
enriches each aircraft (flight phase, unit conversion), classifies notable
events (emergency squawks, rapid descents), accumulates the results as a time
series in DynamoDB, publishes alerts to SNS, and serves it all through a public
analytics API with a Streamlit dashboard on top.

```
EventBridge → Poller Lambda → S3 (snapshot) + SQS (pointer)
                                        ↓
                              Detector Lambda → DynamoDB + SNS
                                        
        API Gateway → Query Lambda → DynamoDB → dashboard
```

Nine AWS services: Lambda ×3, EventBridge, SQS + DLQ, DynamoDB, S3,
Secrets Manager, SNS, API Gateway, CloudWatch.

## Apply it

Start the AWS Academy Learner Lab and copy in fresh credentials, then:

```bash
cd skywatch-phase3
terraform init
terraform apply          # type yes
```

Set the query config out of band — it is never stored in code or state:

```powershell
'{"lat":50.11,"lon":8.68,"radius_nm":250,"api_key":""}' | Out-File -Encoding ascii cfg.json
aws secretsmanager put-secret-value --secret-id skywatch/adsb/config `
    --secret-string file://cfg.json --region us-east-1
del cfg.json
```

Force a poll instead of waiting for the schedule:

```bash
aws lambda invoke --function-name skywatch-poller --region us-east-1 out.json
```

Then hit the API:

```bash
curl "$(terraform output -raw api_base_url)/aircraft?minutes=60&limit=50"
curl "$(terraform output -raw api_base_url)/aircraft/<icao24>"   # one aircraft's track
```

## Dashboard (deployed website)

The dashboard runs as a container on **ECS Fargate behind an Application Load
Balancer**. Streamlit is a long-running websocket server, so it cannot run on
Lambda — the pipeline is bursty and serverless, the dashboard is persistent and
containerised.

Copy `app.py`, `requirements.txt` and `.streamlit/` from `skywatch-streamlit/`
into `skywatch-dashboard-ecs/` first, then:

```powershell
cd skywatch-dashboard-ecs
terraform init
terraform apply -target="aws_ecr_repository.dashboard"   # registry first
```

Build and push the image:

```powershell
$acct = (aws sts get-caller-identity --query Account --output text)
$reg  = "$acct.dkr.ecr.us-east-1.amazonaws.com"

aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin $reg
docker build -t skywatch-dashboard .
docker tag skywatch-dashboard:latest "$reg/skywatch-dashboard:latest"
docker push "$reg/skywatch-dashboard:latest"
```

Then create the cluster, service and load balancer:

```powershell
terraform apply
terraform output -raw dashboard_url
```

Give it ~2 minutes — the ALB returns 503 until the target passes its health
check (`/_stcore/health`). Paste the API URL into the sidebar, or bake it in:

```powershell
terraform apply -var="api_base_url=https://xxxx.execute-api.us-east-1.amazonaws.com"
aws ecs update-service --cluster skywatch-dashboard-cluster `
    --service skywatch-dashboard --force-new-deployment --region us-east-1
```

**Cost warning:** the ALB bills ~$0.0225/hour whether or not anyone visits —
the only component here that does not scale to zero. Run `terraform destroy`
as soon as the demo ends.

To run it locally instead: `cd skywatch-streamlit && streamlit run app.py`.

## Tear down

```bash
cd skywatch-phase3        && terraform destroy
cd skywatch-dashboard-ecs && terraform destroy
```

The schedule keeps polling and the ALB keeps billing until you do.

## Notes

- Runs under the lab's existing **LabRole** — no IAM role is created
  (`iam:CreateRole` is denied in the Learner Lab).
- Region locked to **us-east-1**.
- The poller tries **adsb.lol → airplanes.live → adsb.fi** in order. OpenSky
  blocks AWS IP ranges, which is why there is failover.
- The API Gateway URL is regenerated whenever the API is recreated, so nothing
  hard-codes it.

## Layout

```
skywatch-phase3/          the pipeline (Terraform + 3 Lambda handlers)
skywatch-dashboard-ecs/   the deployed dashboard (Dockerfile + ECS Fargate + ALB)
skywatch-streamlit/       the dashboard source (app.py, requirements, theme)
```
