# AutoHeal Gate

AutoHeal Gate is an agent-assisted CI/CD failure investigation, remediation, validation, and release-gating platform.

It helps software teams move from a failed build to a reviewed, evidence-backed release decision. It combines deterministic analysis, local knowledge retrieval, optional local LLM assistance, isolated validation, human approval, and provider-neutral CI/CD integrations.

The AI is not the final authority. It produces evidence and proposes changes. A deterministic policy engine decides **PASS**, **HOLD**, or **BLOCK**.

```text
CI/CD failure
  -> normalized provider event
  -> persistent queue job
  -> context collection
  -> triage
  -> knowledge retrieval
  -> root-cause analysis
  -> candidate fix
  -> change-impact analysis
  -> patch review
  -> isolated validation
  -> deterministic policy
  -> PASS / HOLD / BLOCK
  -> human approval / pull request
```

---

## 1. Why AutoHeal Gate

Traditional CI/CD systems stop at failure reporting. Developers must still:

1. Find the failed job or test.
2. Read large, unstructured logs.
3. Locate the relevant source file.
4. Determine the root cause.
5. Produce a candidate patch.
6. Validate the patch.
7. Request or wait for review.
8. Publish the final CI/release result.

AutoHeal Gate automates the repetitive investigation and validation stages while preserving explicit safety boundaries.

### Main value

| SDLC problem | AutoHeal contribution |
|---|---|
| Slow failure triage | Deterministic classification of logs and structured reports |
| Repeated diagnosis | Local knowledge retrieval and incident context |
| Weak remediation evidence | Source/diff/log correlation before patch generation |
| Unsafe AI patches | Deterministic patch validation, protected-path rules, and test safeguards |
| Unverified fixes | Disposable-workspace patch application and test execution |
| Inconsistent release decisions | Auditable PASS/HOLD/BLOCK policy rules |
| Review bottlenecks | Candidate patch, impact analysis, validation evidence, and approval workflow |
| Provider lock-in | Independent source and CI/CD provider adapters |

---

## 2. Current Implementation Status

The project has a working FastAPI backend, React dashboard, SQLite persistence, in-process durable queue, provider adapters, agent pipeline, policy engine, human approval workflow, and local RAG.

The backend suite is the source of truth for implementation verification:

```bash
cd backend
python -m pytest -q
```

### Verified capabilities

- Triage for common CI, test, import, dependency, timeout, lint, security, and infrastructure patterns
- JUnit/xUnit, pytest JSON, Jest-style JSON, and SARIF normalization
- Deterministic RCA baseline
- Optional Ollama enrichment
- Deterministic fixes for supported arithmetic/assertion scenarios
- LLM-assisted fixes grounded in actual file contents
- Patch diff generation
- Patch applicability and policy checks
- Local checkout validation
- GitHub snapshot download and validation
- Change-impact analysis
- Deterministic patch review
- PASS/HOLD/BLOCK policy evaluation
- Human approval and rejection
- Optional pull-request publication
- GitHub, Azure, GCP, and AWS provider adapters
- OAuth/OIDC authentication
- Durable SQLAlchemy job state
- OpenTelemetry/Phoenix integration
- React/Vite operational dashboard

### Current limitations

- Fix coverage is not universal. Complex multi-service failures require human investigation.
- Container isolation is configurable but host validation remains supported for local development.
- PostgreSQL and distributed brokers are architectural targets, not required local defaults.
- GitLab and Bitbucket require additional provider implementation.
- Real-world Ollama repair quality should be measured against repository-specific benchmark datasets.
- A false upstream CI status must not be trusted for production API decisions; provider/webhook evidence should be authoritative.
- The system should be run with human approval for high-risk branches and policies.

---

## 3. System Architecture

```mermaid
flowchart TD
    CI[GitHub / Azure / GCP / AWS CI] --> WH[Webhook or API]
    SC[Source Repository] --> SRC[Source Provider]
    WH --> ING[Normalize and Idempotency]
    ING --> DB[(Persistent Job State)]
    DB --> Q[Durable Queue]
    Q --> WK[Worker]
    SRC --> CTX[Context Builder]
    WK --> CTX
    CTX --> TR[Triage Agent]
    CTX --> RET[Retrieval Agent]
    TR --> RCA[Root-Cause Agent]
    RET --> RCA
    RCA --> FIX[Fix Agent]
    FIX --> IMP[Change-Impact Agent]
    IMP --> PR[Patch-Review Agent]
    PR --> VAL[Validation Agent]
    VAL --> POL[Deterministic Policy Engine]
    POL --> PASS[PASS]
    POL --> HOLD[HOLD]
    POL --> BLOCK[BLOCK]
    HOLD --> HUMAN[Human Approval]
    HUMAN --> GIT[Status / Comment / Pull Request]
```

The architecture separates:

- **Source evidence**: repository, commit, branch, diff, and files
- **CI/CD evidence**: failed run, logs, test reports, and build artifacts
- **Knowledge evidence**: runbooks and incident records
- **Agent evidence**: triage, root-cause hypotheses, patch, impact, and validation
- **Judgment**: deterministic release policy
- **Publication**: CI status, pull request, comment, and audit event

---

## 4. Agents

### Triage Agent

Classifies the failure from raw logs and structured reports.

Supported categories include:

- assertion failure
- import error
- syntax error
- type error
- dependency version conflict
- lint error
- flaky timeout
- build error
- security finding
- secret detected
- license violation
- infrastructure failure
- unknown failure

It extracts failed test names, signals, exit codes, and structured evidence where available.

### Retrieval Agent

Retrieves relevant runbooks and incident records from the knowledge base.

- Default mode: lexical retrieval
- Optional mode: semantic retrieval
- Retrieved text is supporting context
- Retrieved text cannot approve a fix or bypass the policy engine

### Root-Cause Agent

Combines:

- deterministic log analysis
- source-file correlation
- commit diff evidence
- failed-symbol resolution
- knowledge retrieval
- optional Ollama prose enrichment

It produces:

- summary
- confidence
- evidence
- likely files
- failing symbol
- hypotheses
- evidence source
- remote-evidence provenance

Model output is reconciled against the deterministic baseline. The model cannot raise confidence above the evidence-supported ceiling.

### Fix Agent

Generates candidate repairs in two ways:

- deterministic synthesis for supported arithmetic/assertion failures
- LLM full-file proposals grounded in real source contents

The LLM never receives direct write authority. It proposes corrected file contents; AutoHeal deterministically generates the unified diff.

### Change-Impact Agent

Reviews a candidate patch for:

- changed files
- changed lines
- protected files
- test-file changes
- low/medium/high/critical impact

This evidence helps reviewers assess blast radius.

### Patch-Review Agent

Performs deterministic pre-validation review.

It rejects:

- invalid unified diffs
- secret-like content
- test-file modifications
- protected-path modifications
- excessive changed files
- excessive changed lines

### Validation Agent

Applies a patch to a disposable copy and runs setup/test commands.

It reports:

- attempted
- patch applied
- tests passed
- setup and test exit codes
- output
- timeout reason
- changed files
- validation source

A patch is never applied to the source repository.

### Policy Engine

The policy engine is not an agent. It is the release authority.

It evaluates:

- CI result
- failure category
- confidence
- patch existence
- patch safety
- protected paths
- test-file changes
- validation result
- branch sensitivity
- human approval requirements

The result is PASS, HOLD, or BLOCK.

---

## 5. SDLC Workflow

### 1. Failure ingestion

A CI provider sends a webhook or API event.

The event is normalized into a provider-neutral pipeline event.

### 2. Idempotency

Duplicate deliveries are identified before queue insertion.

### 3. Durable processing

The queue persists work and supports retries, worker recovery, and job inspection.

### 4. Evidence collection

AutoHeal collects:

- source repository and commit
- source diff
- CI failure logs
- test reports
- repository metadata
- knowledge-base context

Caller-supplied evidence should not replace trusted provider evidence in production.

### 5. Automated RCA

Triage and knowledge retrieval support root-cause analysis.

The RCA result identifies the strongest current evidence and candidate source files.

### 6. Candidate repair

The Fix Agent proposes a patch only within configured safety limits.

### 7. Change-impact review

The Change-Impact and Patch-Review agents determine whether the patch is suitable for validation and review.

### 8. Isolated validation

The patch is copied into disposable storage and validated.

For host/local validation:

- setup command
- test command
- bounded timeout
- source repository remains unchanged

For Docker validation:

- disposable container
- network isolation
- memory/CPU limits
- read-only source mount or disposable copy
- container cleanup

### 9. Release decision

- **PASS**: upstream CI passed or policy allowed and the patch was validated
- **HOLD**: a safe-looking candidate requires human approval
- **BLOCK**: a hard rule, security class, protected path, or validation failure prohibits progress

### 10. Human approval

HOLD runs can be approved or rejected by an authorized reviewer.

Approved fixes can create a pull request containing:

- root cause
- candidate diff
- validation evidence
- risk score
- impact summary
- patch-review summary
- approving reviewer

---

## 6. Architecture Components

| Component | Location | Responsibility |
|---|---|---|
| FastAPI API | `backend/app/main.py` | HTTP routes, middleware, lifecycle, health |
| Gate service | `backend/app/gate/` | Gate orchestration and policy decision |
| Agents | `backend/app/agents/` | Triage, retrieval, RCA, fix, impact, review, validation |
| Provider resolvers | `backend/app/providers/` | Provider-neutral source and CI/CD access |
| Context builder | `backend/app/context/builder.py` | Unified evidence assembly |
| RAG | `backend/app/rag/` | Local knowledge retrieval |
| Queue | `backend/app/services/job_queue.py` | In-process workers backed by durable SQL state |
| Remediation | `backend/app/services/remediation.py` | Disposable patch and test execution |
| Authentication | `backend/app/auth/` | OAuth/OIDC, sessions, API keys |
| Database | `backend/app/db/` | SQLite/PostgreSQL-compatible models and migration helpers |
| Observability | `backend/app/observability/` | OpenTelemetry/Phoenix tracing |
| Security | `backend/app/security/` | Redaction, command validation, credential helpers |
| Dashboard | `frontend/src/` | Runs, repositories, jobs, approvals, and system views |
| Knowledge base | `knowledge_base/` | Runbooks and incident records |

---

## 7. Provider Support

### Source and CI/CD providers

| Provider | Source | CI/CD | Webhook |
|---|---:|---:|---:|
| GitHub | Yes | Yes | Yes |
| Azure Repos / Pipelines | Yes | Yes | Yes |
| Google Cloud Build | No | Yes | Yes |
| AWS CodeBuild / CodePipeline | No | Yes | Yes |

GitLab and Bitbucket are future provider adapters.

Provider capabilities are exposed through `/api/system/providers` and should be used before workflows assume status, comment, file, snapshot, or pull-request support.

---

## 8. Authentication and Authorization

### Dashboard sign-in

Supported providers:

- GitHub OAuth
- Google OIDC
- Microsoft Entra ID OIDC
- AWS Cognito Hosted UI

Browser sessions use an opaque HttpOnly cookie. Provider access tokens are encrypted at rest and are not sent to the React frontend.

GitHub-specific operations require a GitHub session or API key carrying a GitHub token.

### CI/API authentication

CI jobs can use:

- `X-API-Key`
- bearer-style `ahg_` API keys

API keys inherit the issuing user's GitHub credential and must be handled as secrets.

### Authorization

Repository updates require the repository owner or administrator.

Run viewing and decisions are limited to authorized principals.

State-changing production browser operations require CSRF protection.

---

## 9. Security Model

AutoHeal treats:

- CI logs
- source code
- diffs
- setup commands
- test commands
- knowledge-base text
- LLM output

as untrusted data.

Implemented controls include:

- secret redaction
- webhook signature and secret validation
- protected-path policy
- test-file modification prevention
- patch secret detection
- invalid-diff rejection
- bounded patch size and file count
- fail-close policy behavior
- no source-repository mutation
- disposable validation workspaces
- allowlisted validation executables
- no shell execution for the current host-validation implementation
- CSRF protection for production cookie mutations
- production startup validation
- audit events

Container isolation is strongly recommended for untrusted repositories.

---

## 10. Local Development

### Prerequisites

- Python 3.10 or newer
- Node.js 20 or newer
- npm
- Git
- Optional: Ollama
- Optional: Docker

### Backend setup

Windows PowerShell:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

Linux/macOS:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

Backend API documentation:

- Swagger UI: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/health>

### Frontend setup

```bash
cd frontend
npm ci
npm run dev
```

Open:

- Dashboard: <http://localhost:5173>

The frontend calls `http://localhost:8000` unless `VITE_API_BASE_URL` is set.

### Optional Ollama

Install Ollama, start it, and install the configured model:

```bash
ollama pull llama3.2
```

The default local settings use:

```dotenv
AGENT_ENGINE=auto
LLM_PROVIDER=ollama
LLM_MODEL=llama3.2
OLLAMA_BASE_URL=http://localhost:11434
```

Set `AGENT_ENGINE=deterministic` to disable LLM use.

### Optional semantic RAG

Install RAG dependencies:

```bash
cd backend
pip install -r requirements-rag.txt
```

Set:

```dotenv
RAG_USE_SEMANTIC=true
RAG_EMBEDDING_MODEL=all-MiniLM-L6-v2
```

If embedding dependencies are unavailable, the system uses lexical fallback.

### Optional Phoenix tracing

Install observability dependencies and run Phoenix:

```bash
cd backend
pip install -r requirements-observability.txt
```

Configure:

```dotenv
PHOENIX_ENABLED=true
PHOENIX_ENDPOINT=http://localhost:6006/v1/traces
OTEL_CONSOLE_EXPORTER=false
```

---

## 11. Docker Run

### Default Docker Compose stack

```bash
cp backend/.env.example backend/.env
docker compose up --build
```

Services:

- Backend: <http://localhost:8000>
- Dashboard: <http://localhost:5173>

Data is stored in the `autoheal-data` Docker volume.

### Optional Ollama profile

```bash
docker compose --profile llm up --build
docker exec autoheal-ollama ollama pull llama3.2
```

The Ollama service name is `ollama`.

Set:

```dotenv
OLLAMA_BASE_URL=http://ollama:11434
```

inside `backend/.env`.

### Optional Phoenix profile

```bash
docker compose --profile observability up --build
```

Open Phoenix at:

- <http://localhost:6006>

Set:

```dotenv
PHOENIX_ENABLED=true
PHOENIX_ENDPOINT=http://phoenix:6006/v1/traces
```

### Run both optional profiles

```bash
docker compose --profile llm --profile observability up --build
```

### Docker container validation

Set:

```dotenv
VALIDATION_MODE=docker
VALIDATION_CONTAINER_IMAGE=python:3.12-slim
VALIDATION_CONTAINER_MEMORY=1g
VALIDATION_CONTAINER_CPUS=1
```

Docker must be available to the backend process.

If Docker is unavailable, do not assume host isolation. Use local validation only for controlled repositories or add a container-execution deployment.

### Stop and clean

```bash
docker compose down
```

Delete volumes:

```bash
docker compose down -v
```

Do not use volume deletion in a shared environment unless the data is explicitly disposable.

### Cloud-oriented Docker Compose

The repository includes `docker-compose.cloud.yml`, `start-cloud.sh`, `start-cloud.bat`, and `start-cloud.ps1`.

Before production:

1. Copy `.env.cloud.example` to `backend/.env.cloud`.
2. Set public HTTPS URLs.
3. Generate a strong `SECRET_KEY`.
4. Configure session cookies.
5. Configure webhook credentials.
6. Configure provider credentials.
7. Configure PostgreSQL for multi-instance deployments.
8. Run the stack behind a TLS reverse proxy.

---

## 12. Configuration

Core configuration is read by Pydantic Settings from `backend/.env`.

### Application

```dotenv
APP_ENV=local
APP_NAME=AutoHeal Gate
LOG_LEVEL=INFO
BACKEND_BASE_URL=http://localhost:8000
FRONTEND_BASE_URL=http://localhost:5173
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
SECRET_KEY=change-me-before-production
```

### Database

```dotenv
DATABASE_URL=sqlite:///./autoheal.db
```

SQLite is suitable for local and single-instance use.

For production-scale concurrent use, use PostgreSQL and configure the required migration and deployment tooling.

### Authentication

```dotenv
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
GITHUB_CALLBACK_URL=http://localhost:8000/api/auth/github/callback

GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
MICROSOFT_CLIENT_ID=
MICROSOFT_CLIENT_SECRET=
COGNITO_DOMAIN=
COGNITO_CLIENT_ID=
COGNITO_CLIENT_SECRET=
```

### CI/CD providers

```dotenv
AZURE_DEVOPS_PAT=
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
google_cloud_project=
google_application_credentials=
```

Prefer workload identity/IAM roles for deployed AWS and GCP environments.

### Webhooks

```dotenv
GITHUB_WEBHOOK_SECRET=
AZURE_WEBHOOK_USERNAME=
AZURE_WEBHOOK_PASSWORD=
AWS_WEBHOOK_SECRET=
gcp_webhook_secret=
```

Do not expose public webhook endpoints without authentication.

### Agent and execution

```dotenv
AGENT_ENGINE=auto
LLM_PROVIDER=ollama
LLM_MODEL=llama3.2
OLLAMA_BASE_URL=http://localhost:11434
LLM_TIMEOUT_SECONDS=120

WORKSPACE_ROOT=./workspaces
DEFAULT_TEST_COMMAND=python -m pytest -q
TEST_TIMEOUT_SECONDS=300
VALIDATION_MODE=host
```

---

## 13. Running a Gate Check

Example API request:

```bash
curl -X POST http://localhost:8000/api/gate/check \
  -H "Content-Type: application/json" \
  -H "X-API-Key: ahg_your_api_key" \
  -d '{
    "repository": "acme/payments-api",
    "commit_sha": "0123456789abcdef",
    "branch": "feature/fix",
    "ci_passed": false,
    "failure_logs": "AssertionError: actual value was 1 instead of 2",
    "source_provider": "github",
    "cicd_provider": "github"
  }'
```

Direct API callers must not use `ci_passed`, `failure_logs`, or policy overrides as proof of trusted upstream CI status. Provider/webhook evidence should establish the authoritative CI result in production.

---

## 14. Policy Examples

Repository policies can use:

- `allow_auto_remediation`
- `require_validated_fix`
- `require_human_approval`
- `max_risk_score`
- `min_root_cause_confidence`
- `protected_paths`
- `forbid_test_modification`
- `max_changed_files`
- `max_changed_lines`
- `protected_branches`
- `protected_branch_requires_approval`
- `auto_healable_categories`
- `never_auto_heal_categories`
- `publish_check_run`
- `open_pull_request`
- `allow_autonomous_patches`
- `autonomous_repositories`

Example:

```yaml
policy:
  name: safe-production
  require_validated_fix: true
  require_human_approval: true
  max_risk_score: 40
  min_root_cause_confidence: 0.6
  forbid_test_modification: true
  max_changed_files: 3
  max_changed_lines: 60
  protected_branches:
    - main
    - master
    - release/*
  never_auto_heal_categories:
    - security_finding
    - secret_detected
    - license_violation
    - unknown
```

Policy evaluation is deterministic and auditable.

---

## 15. Testing

### Backend

```bash
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
```

Focused security and pipeline tests can be run with:

```bash
python -m pytest -q tests/test_agents.py tests/test_gate_api.py tests/test_policy.py tests/test_security_guards.py tests/test_remediation.py
```

The test suite includes:

- agent pipeline behavior
- green-CI short-circuiting
- source-repository isolation
- patch generation
- validation
- policy decisions
- webhook handling
- authentication
- provider behavior
- queue and retry behavior
- GitHub snapshot extraction
- secret redaction
- command execution guards

### Frontend

```bash
cd frontend
npm ci
npm run build
npm audit --omit=dev
```

### Evaluation harness

```bash
cd backend
python -m evaluation.evaluate
```

The evaluation suite covers:

- knowledge retrieval
- RAG with and without
- deterministic/LLM RCA scoring
- groundedness proxy
- per-case results

Evaluation output is written under `backend/evaluation/results/`.

---

## 16. Operational Health

### Health endpoint

```text
GET /api/health
```

The health response includes:

- backend status
- database status
- LLM status
- RAG status
- tracing status
- fail-close setting
- queue status
- worker status

### System endpoints

- provider matrix
- durable jobs
- job detail
- audit events
- RAG refresh
- evaluation run

---

## 17. Documentation and Evidence

The project includes detailed knowledge and implementation documentation under:

- `knowledge_base/docs/`
- `knowledge_base/runbooks/`
- `knowledge_base/incidents/`
- `PHASE*_IMPLEMENTATION.md`
- `PHASE*_VALIDATION_FIX.md`

These files describe implementation history. The executable code and tests remain the authority for current behavior.

---

## 18. Production Readiness Checklist

Before exposing AutoHeal Gate in production:

- [ ] Use HTTPS
- [ ] Set a strong, unique `SECRET_KEY`
- [ ] Set `SESSION_COOKIE_SECURE=true`
- [ ] Configure webhook authentication
- [ ] Restrict CORS origins
- [ ] Configure OAuth/OIDC callback URLs
- [ ] Configure repository ownership and reviewer authorization
- [ ] Use Docker or Kubernetes validation isolation
- [ ] Enforce human approval for protected branches
- [ ] Use provider/webhook CI status as authoritative evidence
- [ ] Configure PostgreSQL for multi-instance deployment
- [ ] Use a distributed queue/broker for horizontal scaling
- [ ] Configure backup and migration procedures
- [ ] Configure centralized logs and metrics
- [ ] Configure trace collection
- [ ] Rotate API keys and OAuth grants
- [ ] Redact secrets from logs and exported artifacts
- [ ] Run security scans and dependency audits

---

## 19. Recommended Next Development

### Near-term priorities

1. Container/Kubernetes-native validation
2. Trusted provider-evidence status separation
3. Structured JUnit, SARIF, Jest, Maven, Gradle, and Go test ingestion
4. PostgreSQL migration support
5. Distributed queue integration
6. Repository-level reviewer and operator roles
7. Evidence graph dashboard visualization
8. Real-model RCA and fix benchmarks

### Platform expansion

- GitLab source and CI
- Bitbucket source and CI
- Jenkins
- CircleCI
- Buildkite
- TeamCity
- Azure Pipelines parity
- GitHub Enterprise

### Advanced SDLC value

- patch replay and recurrence memory
- test-impact prediction
- flaky-test detection
- security remediation
- dependency upgrade plans
- infrastructure and deployment diagnosis
- policy simulation
- evidence-linked pull requests
- remediation success learning
- risk trend dashboards

---

## 20. License

See `LICENSE`.
