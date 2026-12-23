# ✈️ SkyWatch — AWS Serverless Airspace Monitoring

An AWS-powered serverless airspace monitoring and emergency detection platform built using **Python, Terraform, AWS, and Streamlit**.

SkyWatch collects live ADS-B aircraft position data, processes flight information, detects potentially critical events, and makes the results available through an analytics API and interactive dashboard.

---

## 🏗️ Architecture

SkyWatch uses an event-driven serverless architecture for aircraft data collection, processing, storage, and monitoring.

```text
                  Amazon EventBridge
                   (Every 5 Minutes)
                          |
                          v
                    Poller Lambda
                          |
                 +--------+--------+
                 |                 |
                 v                 v
              Amazon S3         Amazon SQS
           (Raw Snapshots)     (Data Pointer)
                                   |
                                   v
                             Detector Lambda
                                   |
                          +--------+--------+
                          |                 |
                          v                 v
                      DynamoDB          Amazon SNS
                   (Time-Series Data)  (Emergency Alerts)


                 Amazon API Gateway
                          |
                          v
                      Query Lambda
                          |
                          v
                       DynamoDB
                          |
                          v
                  Streamlit Dashboard
```

### How It Works

1. **Data Collection:** EventBridge triggers the Poller Lambda every five minutes.
2. **Aircraft Data Retrieval:** The poller retrieves live ADS-B aircraft data from supported providers.
3. **Data Archiving:** Raw aircraft snapshots are stored in Amazon S3.
4. **Message Processing:** SQS passes snapshot references to the Detector Lambda.
5. **Event Detection:** The detector enriches aircraft information and identifies emergency events.
6. **Data Storage:** Processed aircraft records are stored in DynamoDB.
7. **Emergency Notifications:** Amazon SNS publishes alerts for detected emergencies.
8. **Data Access:** API Gateway and Query Lambda expose aircraft information through REST endpoints.
9. **Visualization:** The Streamlit dashboard presents aircraft positions, flight tracks, statistics, and alerts.

---

## 🚀 Key Features

- Automated aircraft data collection every five minutes.
- Multiple ADS-B data providers with automatic fallback.
- Aircraft position and flight information processing.
- Flight phase classification and unit conversion.
- Emergency squawk detection:
  - `7500` — Hijacking
  - `7600` — Radio communication failure
  - `7700` — General emergency
- Rapid descent detection.
- Historical aircraft tracking using DynamoDB.
- Automated emergency notifications through SNS.
- REST API for aircraft data and statistics.
- Interactive Streamlit analytics dashboard.
- Dead-letter queue for failed message processing.
- CloudWatch monitoring and metrics.

---

## 🛠️ Technology Stack

| Category | Technologies |
|---|---|
| Cloud Platform | AWS |
| Infrastructure as Code | Terraform |
| Compute | AWS Lambda |
| Scheduling | Amazon EventBridge |
| Messaging | Amazon SQS |
| Storage | Amazon S3, DynamoDB |
| Notifications | Amazon SNS |
| API | Amazon API Gateway |
| Secrets Management | AWS Secrets Manager |
| Monitoring | Amazon CloudWatch |
| Backend | Python, Boto3 |
| Dashboard | Streamlit |
| Containerization | Docker |
| Deployment | Amazon ECS Fargate, ECR |

---

## 📁 Project Structure

```text
SkyWatch-AWS-Terraform/
│
├── skywatch-phase3/
│   ├── lambda/
│   │   ├── poller.py
│   │   ├── detector.py
│   │   └── query.py
│   │
│   ├── apigw.tf
│   ├── data.tf
│   ├── eventbridge.tf
│   ├── lambdas.tf
│   ├── messaging.tf
│   ├── observability.tf
│   ├── storage.tf
│   ├── variables.tf
│   ├── versions.tf
│   └── README.md
│
├── skywatch-streamlit/
│   ├── app.py
│   ├── requirements.txt
│   └── .streamlit/
│
├── skywatch-dashboard-ecs/
│   ├── Dockerfile
│   ├── app.py
│   ├── requirements.txt
│   └── Terraform configuration files
│
├── docs/
│   └── SkyWatch_Handover_ADR.md
│
└── README.md
```

---

## ⚙️ Prerequisites

Before deploying SkyWatch, ensure you have:

- Python 3.11 or compatible version.
- Terraform 1.5 or later.
- AWS CLI installed and configured.
- Docker installed (for ECS dashboard deployment).
- AWS Academy Learner Lab access.

**AWS Region:** `us-east-1`

The infrastructure uses the existing AWS Academy `LabRole` rather than creating a new IAM role.

---

## ☁️ Backend Deployment

### 1. Configure AWS Credentials

Start your AWS Academy Learner Lab and configure the temporary AWS credentials in PowerShell.

Verify your connection:

```powershell
aws sts get-caller-identity
```

### 2. Initialize Terraform

Navigate to the backend directory:

```powershell
cd skywatch-phase3
terraform init
```

### 3. Deploy Infrastructure

```powershell
terraform apply
```

Review the proposed resources and enter `yes` when prompted.

### 4. Configure ADS-B Settings

The aircraft query configuration is stored in AWS Secrets Manager.

Create a `cfg.json` file:

```json
{
  "lat": 50.11,
  "lon": 8.68,
  "radius_nm": 250,
  "api_key": ""
}
```

Upload the configuration:

```powershell
aws secretsmanager put-secret-value `
  --secret-id skywatch/adsb/config `
  --secret-string file://cfg.json `
  --region us-east-1
```

Remove the local configuration file:

```powershell
Remove-Item cfg.json
```

### 5. Trigger an Immediate Poll

```powershell
aws lambda invoke `
  --function-name skywatch-poller `
  --region us-east-1 `
  out.json
```

### 6. Retrieve Aircraft Data Through the API

Get the API endpoint:

```powershell
$api = terraform output -raw api_base_url
```

Retrieve aircraft information:

```powershell
curl.exe "$api/aircraft?minutes=60&limit=50"
```

Retrieve an individual aircraft track:

```powershell
curl.exe "$api/aircraft/<icao24>"
```

---

## 📊 Dashboard Deployment

SkyWatch supports two dashboard deployment approaches.

### Option 1: Run Locally

Navigate to the dashboard source directory:

```powershell
cd skywatch-streamlit
```

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

Start Streamlit:

```powershell
streamlit run app.py
```

Open:

`http://localhost:8501`

Configure the API endpoint in the dashboard sidebar.

### Option 2: Deploy Using ECS Fargate

The dashboard deployment uses:

- Amazon ECR for Docker image storage.
- Amazon ECS Fargate for container execution.
- Application Load Balancer for external access.

Navigate to:

```powershell
cd skywatch-dashboard-ecs
```

Initialize Terraform:

```powershell
terraform init
```

Create the ECR repository:

```powershell
terraform apply -target="aws_ecr_repository.dashboard"
```

Authenticate Docker with Amazon ECR:

```powershell
$acct = aws sts get-caller-identity --query Account --output text
$reg = "$acct.dkr.ecr.us-east-1.amazonaws.com"

aws ecr get-login-password --region us-east-1 |
docker login --username AWS --password-stdin $reg
```

Build and push the Docker image:

```powershell
docker build -t skywatch-dashboard .

docker tag skywatch-dashboard:latest `
  "$reg/skywatch-dashboard:latest"

docker push "$reg/skywatch-dashboard:latest"
```

Deploy the remaining infrastructure:

```powershell
terraform apply
```

Retrieve the dashboard URL:

```powershell
terraform output -raw dashboard_url
```

Allow approximately two minutes for the load balancer health check to complete.

**Cost consideration:** The Application Load Balancer incurs charges even when the dashboard is not being accessed. Remember to destroy the infrastructure when it is no longer needed.

---

## 🔔 Monitoring and Alerts

SkyWatch uses Amazon SNS to publish notifications when notable aircraft events are detected.

Supported emergency squawks include:

| Squawk | Meaning |
|---|---|
| 7500 | Hijacking |
| 7600 | Radio communication failure |
| 7700 | General emergency |

The system also detects rapid descents based on aircraft vertical-rate and altitude information.

CloudWatch provides monitoring and operational metrics for the processing pipeline.

---

## 🔒 Security and Configuration

- AWS credentials are supplied through the AWS environment.
- ADS-B configuration is stored in AWS Secrets Manager.
- Real credentials and secret configuration files should never be committed to Git.
- Terraform state files are excluded from version control.
- S3 public access is blocked.
- DynamoDB records and archived snapshots have configured retention periods.

---

## 💰 Infrastructure Cost Warning

The backend primarily uses serverless AWS services.

However, the ECS dashboard deployment includes an Application Load Balancer, which continues to incur charges while running.

**Always destroy unused infrastructure.**

To remove backend resources:

```powershell
cd skywatch-phase3
terraform destroy
```

To remove dashboard infrastructure:

```powershell
cd ..\skywatch-dashboard-ecs
terraform destroy
```

Confirm the destruction when Terraform prompts you.

---

## 📝 Project Notes

- AWS Region: `us-east-1`
- Infrastructure is deployed using Terraform.
- Uses the existing AWS Academy `LabRole`.
- ADS-B provider fallback order:
  1. adsb.lol
  2. airplanes.live
  3. adsb.fi
- API endpoints are generated dynamically by Terraform.
- The Streamlit dashboard can run locally or on ECS Fargate.

---

## 👨‍💻 Contributors

### Mohammed Saqib

GitHub: [@saqib-ai18](https://github.com/saqib-ai18)

### Farhan Siddique

GitHub: [@Farhan-Siddique-Git](https://github.com/Farhan-Siddique-Git)

Special thanks to Farhan Siddique for the original project and collaboration.

---

<p align="center">
  <strong>SkyWatch — Turning Live Aircraft Data into Actionable Airspace Insights.</strong>
</p>