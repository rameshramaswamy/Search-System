

##  High-Level Architecture

The platform operates on two decoupled asynchronous pipelines:

### 1. The Write Path (Ingestion & Indexing)
*   **Ingestion:** S3 event triggers $\rightarrow$ SQS Buffer $\rightarrow$ Step Functions.
*   **Extraction:** **Amazon Bedrock (Claude 3.5 Sonnet)** extracts strict JSON schemas from PDFs.
*   **The "Moat" (Enrichment):** Deterministic resolution of Companies/Titles against a **DynamoDB Canonical Registry** (e.g., "Amzn" $\rightarrow$ `CMP-1002`).
*   **Vectorization:** Roles are split into atomic bullet points and embedded using **Titan Text v2**.
*   **Storage:** Indexed into **Amazon OpenSearch Service** (Nested + k-NN Indices).

### 2. The Read Path (Search & Intelligence)
*   **Voice Interface:** **Amazon Transcribe (Streaming)** + Bedrock Haiku for jargon correction ("series bee" $\rightarrow$ "Series B").
*   **Query Planning:** An Agentic LLM converts natural language into validated **OpenSearch DSL** (Nested/Boolean logic).
*   **Reranking:** Top-K candidates are semantically reranked by an LLM Analyst to ensure precision.

---

##  Key Features

*   **Audit-Ready Extraction:** Uses `toolConfig` to force LLMs to output strict, validated JSON. No hallucinations.
*   **Hybrid Search:** Combines Keyword Filtering (e.g., "Must have worked at Uber") with Semantic Vector Search (e.g., "Experience scaling teams").
*   **Voice-First:** Real-time streaming transcription with confidence gating and domain-specific vocabulary injection.
*   **Self-Healing Queries:** If the LLM generates invalid OpenSearch DSL, the system catches the error and auto-corrects the query.
*   **Enterprise Security:** WAF-protected APIs, Cognito Auth, KMS Encryption, and VPC Endpoints.

---

##  Repository Structure

```text
expert_knowledge_graph/
├── backend/
│   ├── src/
│   │   ├── extraction/      # LLM extraction logic (Bedrock)
│   │   ├── enrichment/      # Registry resolution & date normalization
│   │   ├── indexing/        # OpenSearch & Vector Chunking
│   │   ├── planning/        # DSL Generation Agent
│   │   ├── search/          # Main Search API & Reranking
│   │   ├── voice/           # Streaming Transcribe & Jargon Cleaner
│   │   ├── registry/        # DynamoDB Access Patterns
│   │   └── shared/          # Utils, Loggers, Prompts
├── infrastructure/
│   └── terraform/           # IaC for VPC, OS, Bedrock, WAF
├── scripts/
│   └── ci_cd/               # Regression testing runners
├── tests/
│   ├── golden_set_data/     # Ground Truth resumes for Eval
│   ├── integration/         # API Tests
│   └── voice_samples/       # Test Audio
└── requirements.txt         # Python Dependencies
```

---

## 🛠 Deployment Guide

### Prerequisites
*   AWS CLI (configured with Admin permissions)
*   Terraform >= 1.5
*   Python 3.11+
*   Docker (for Lambda Layer building)

### Phase 1: Infrastructure
Initialize the AWS environment.

```bash
cd infrastructure/terraform/environments/prod
terraform init
terraform apply
```
*Note: This will provision the VPC, OpenSearch Cluster, Bedrock Agents, and DynamoDB Tables.*

### Phase 2: Seed the Registry ("The Moat")
Populate the canonical entities (Companies, Titles) to enable normalization.

```bash
# From root
export REGISTRY_TABLE_NAME=$(terraform output -raw registry_table_name)
python backend/src/registry/seeder.py
```

### Phase 3: Deploy Backend Services
Package and update the Lambda functions.

```bash
# Install dependencies to a layer
pip install -r requirements.txt -t package/
cd package && zip -r ../layer.zip .
# Deploy via Terraform or AWS CLI update-function-code...
```

---

##  Quality Assurance (CI/CD)

We do not deploy prompts blindly. This platform uses a **Golden Set Regression** pipeline.

### 1. Define the Golden Set
Place raw resume text files and their manually verified "Truth" JSONs in `tests/golden_set_data/`.

### 2. Run Regression
This script calculates Precision/Recall. If F1-Score drops below **95%**, the build fails.

```bash
python scripts/ci_cd/run_regression.py
```

---

##  Observability & Operations

### CloudWatch Dashboards
*   **Ingestion Health:** Track PDF extraction failures and DLQ depth.
*   **Voice Accuracy:** Monitor "Vocabulary Gap" (Difference between Raw ASR and Cleaned Query).
*   **Registry Misses:** View top unknown companies to add to the registry.

### X-Ray Tracing
End-to-end tracing is enabled.
`Client (Voice) -> API Gateway -> Lambda -> Transcribe -> Bedrock -> OpenSearch`

---

##  API Usage Examples

### 1. Text Search
**Endpoint:** `POST /search`
```json
{
  "query": "Find me a VP of Engineering who worked at Uber and knows Kubernetes"
}
```

### 2. Voice Search (Streaming)
**Endpoint:** `POST /voice-search`
**Headers:** `Content-Type: application/json`
```json
{
  "audio_base64": "<base64_encoded_ogg_opus_bytes>",
  "context": "Finance"
}
```

---

##  Security

*   **Auth:** All endpoints require an `Authorization` header with a Cognito JWT.
*   **WAF:** Rate limited to 1000 requests / 5 mins per IP.
*   **Encryption:** All Data at Rest (S3, DynamoDB, OpenSearch) is encrypted via AWS KMS.

---
