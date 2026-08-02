# SkyWatch dashboard on ECS Fargate

Runs the Streamlit dashboard as a container behind an Application Load
Balancer, in the Learner Lab.

## Why containers here, when the pipeline is serverless

This is a deliberate contrast, not an inconsistency. The SkyWatch pipeline
is **bursty** — it wakes every five minutes, works for a few seconds, and
idles — so Lambda, which scales to zero, is right. The dashboard is
**persistent**: Streamlit is a long-running stateful websocket server that
cannot run on Lambda at all. Different workload shape, different compute.

That is the sentence worth saying out loud in a review: *the pipeline is
serverless because it's bursty; the dashboard is containerised because it's
persistent.*

## Cost warning — read this first

An ALB bills **~$0.0225/hour whether or not anyone visits** — roughly $16 a
month. Fargate adds ~$0.02/hour on top. This is the single most expensive
component in the whole SkyWatch project, and the only one that does **not**
scale to zero.

**Run `terraform destroy` the moment the demo ends.** This is a demo you
stand up and tear down, not a hosted link. If you want a permanent URL, use
Streamlit Community Cloud instead — it is free and survives the lab.

## Prerequisites

- Docker Desktop installed **and running**
- Learner Lab started, credentials loaded (`aws sts get-caller-identity` works)
- ECR, ECS and ELB available in the lab (all three confirmed present)

## Deploy

Copy `app.py`, `requirements.txt` and `.streamlit/` from `skywatch-streamlit`
into this folder first — the Dockerfile expects them alongside it.

**1. Create the registry only.** The ECS service cannot start until an image
exists, so create ECR on its own first:

```powershell
terraform init
terraform apply -target=aws_ecr_repository.dashboard
```

**2. Build and push the image:**

```powershell
$acct = (aws sts get-caller-identity --query Account --output text)
$reg  = "$acct.dkr.ecr.us-east-1.amazonaws.com"
$repo = "$reg/skywatch-dashboard"

aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin $reg
docker build -t skywatch-dashboard .
docker tag skywatch-dashboard:latest "${repo}:latest"
docker push "${repo}:latest"
```

**3. Create everything else:**

```powershell
terraform apply
```

Point it at the live API in the same command if you want it non-demo:

```powershell
terraform apply -var="api_base_url=https://xxxx.execute-api.us-east-1.amazonaws.com"
```

**4. Wait ~2 minutes, then open it:**

```powershell
terraform output -raw dashboard_url
```

The ALB returns **503 until the target passes its health check** — that is
the container still booting, not a fault. Watch it come up:

```powershell
aws ecs describe-services --cluster skywatch-dashboard-cluster --services skywatch-dashboard --region us-east-1 --query "services[0].deployments"
aws logs tail /ecs/skywatch-dashboard --region us-east-1 --since 5m
```

## Redeploying after a code change

```powershell
docker build -t skywatch-dashboard .
docker tag skywatch-dashboard:latest "${repo}:latest"
docker push "${repo}:latest"
aws ecs update-service --cluster skywatch-dashboard-cluster --service skywatch-dashboard --force-new-deployment --region us-east-1
```

## Tear down

```powershell
terraform destroy
```

## Details that matter (and are easy to get wrong)

- **`target_type = "ip"`** — mandatory for Fargate. The default,
  `"instance"`, silently never registers an `awsvpc` task, and you get a
  target group that stays permanently empty.
- **Health check path `/_stcore/health`** — Streamlit's own endpoint,
  verified to return `200 ok`. Point it at `/` and the check is unreliable.
- **`assign_public_ip = true`** — default-VPC subnets have an internet
  gateway but no NAT. Without a public IP the task cannot reach ECR to pull
  its own image, and it fails to start with an opaque error.
- **`--server.address=0.0.0.0`** in the Dockerfile — Streamlit binds
  localhost by default, which the ALB cannot reach.
- **Stickiness is on.** Streamlit runs over a websocket, so a client has to
  keep hitting the same task. Without it, more than one task breaks sessions.
- **LabRole is used for both** the execution role and the task role, and no
  IAM role is created — `iam:CreateRole` is denied in the lab.

## Files

```
Dockerfile      python:3.12-slim, Streamlit on 8501, health check
.dockerignore   keeps secrets.toml and venvs out of the image
versions.tf     provider, us-east-1
variables.tf    api_base_url, image_tag, desired_count
data.tf         LabRole, account id, default VPC + subnets
locals.tf       names, port, tags
ecr.tf          registry + lifecycle policy (keep last 3 images)
network.tf      two security groups, ALB, target group, listener
ecs.tf          log group, cluster, task definition, service
outputs.tf      dashboard_url, ECR url, cluster/service names
```
