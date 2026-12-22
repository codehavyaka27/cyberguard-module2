# FraudShield — Cyber-fraud Investigation and Money-flow Analysis

FraudShield is a local-first academic investigation platform built around two workflows: **victim complaint intake** and **investigator case analysis**. It combines user-submitted complaint information with an imported IBM AMLSim transaction network while keeping source-data labels, investigator decisions and FraudShield risk assessments separate.

## Included capabilities

### Victim services
- Public complaint submission without requiring an account or login endpoint.
- Multiple reported transactions per complaint; each transaction records amount, currency, approximate time and payment method, with optional reference, provider, sender and recipient details.
- A private, high-entropy case access code is generated once at submission. Only its SHA-256 hash is stored by the backend.
- Victims can reopen a case using its case reference and access code, review status/history, and upload additional JPG, PNG, PDF, TXT or CSV evidence (10 MB per file).
- Evidence metadata and case activity are retained with the investigation case.

### Investigator workspace
- One case register combining victim-submitted complaints and four curated IBM AMLSim alert-backed cases.
- Search and filtering by source and workflow status; readable case titles are primary, with case references retained as secondary identifiers.
- Case detail workspace with complaint/alert provenance, reported and matched transactions, dataset transactions, connected accounts, evidence, notes and activity timeline.
- Review actions: **APPROVE**, **REJECT** and **REQUEST_INFO**; investigation statuses: OPEN, INVESTIGATING, REVIEWED and CLOSED.
- Account intelligence with incoming/outgoing totals, counterparty transactions, related alert groups and risk indicators.
- Case-centric directed money-flow graph with forward, backward or bidirectional exploration, hop limits, highlighted alert-linked transfers, account selection and cycle detection.
- Local evidence-grounded case assistant. Keyword retrieval works without a model; optional Ollama integration can generate a grounded answer locally.

### Explainable risk assessment

FraudShield calculates a separate prioritisation score from six indicators:

| Indicator | Weight | Trigger used by this implementation |
|---|---:|---|
| Multiple complaints | 25 | Two or more distinct victim complaints matched to transactions involving the account |
| Fan-in | 20 | Account is part of an AMLSim fan-in alert group |
| Fan-out | 15 | Four or more outgoing transfers in the imported data |
| Rapid onward transfer | 15 | At least one incoming transfer is followed by an outgoing transfer within two simulator steps |
| Prior network involvement | 15 | Account appears in two or more distinct AMLSim alert groups |
| Repeated transaction pattern | 10 | Same directed account pair appears at least twice |

Scores are capped at 100. Levels are LOW (0–19), MEDIUM (20–44), HIGH (45–69) and CRITICAL (70–100). A score is an explainable prioritisation aid, **not proof of fraud or criminal intent**. Dataset-provided fraud labels are displayed separately and do not directly determine the FraudShield score.

## Dataset included

The bundled extract is the inspected IBM AMLSim `100vertices-10Kedges` dataset folder. The actual supplied CSV contains:

- `accounts.csv`: 100 account records.
- `transactions.csv`: 17,144 directed transfer records.
- `alerts.csv`: 18 alert-linked transaction rows across four alert groups (two fan-in and two cycle patterns).

Four investigation cases are created from the four imported alert groups. The original transaction rows are not duplicated to create those cases; a case points to its alert, which points to the original transactions. The importer is idempotent for the dataset/account/transaction identifiers and may be rerun.

**Data interpretation:** AMLSim is a synthetic research simulator, not a record of real Indian bank or UPI transfers. `TIMESTAMP` is stored as a simulation step, not a calendar date. The graph is ordered by simulator steps; this implementation does not apply a real-world 48-hour window. The importer preserves source alert/fraud labels as provenance metadata, not as investigator findings.

## Project structure

```text
FraudShield_New/
├── backend/
│   ├── app/                 # FastAPI routes, SQLAlchemy models, schemas and services
│   ├── data/amlsim_source/  # Bundled AMLSim CSVs
│   ├── scripts/             # Dataset importer
│   └── tests/               # API and investigation workflow tests
├── frontend/
│   └── src/                 # React + TypeScript portals and investigation UI
└── docs/                    # Data model and dataset mapping notes
```

## Run locally on Windows

Use **Python 3.12** (recommended for this environment) and Node.js 20 or newer.

### 1. Backend

Open PowerShell in the project root:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

On first launch, FraudShield creates the SQLite schema, imports the included AMLSim records, creates the four dataset-backed cases and calculates initial account risk scores. API documentation is available at `http://127.0.0.1:8000/docs`.

To rerun the idempotent dataset importer manually:

```powershell
python scripts/import_amlsim.py
```

The default database is `backend/data/fraudshield.db`. Uploaded evidence is stored in `backend/storage/evidence/`. Both are local runtime data and are not included in the source archive.

### 2. Frontend

Open a second PowerShell terminal in the project root:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The frontend expects the API at `http://localhost:8000` by default. To change it, copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_BASE_URL`.

If Windows Application Control blocks the native Rollup binary on your machine, use the WebAssembly Rollup alias that was previously verified in this development environment:

```powershell
npm install --save-dev rollup@npm:@rollup/wasm-node@4.71.1
npm run dev
```

### 3. Optional local AI generation

The case assistant always has a local retrieval-only mode. For locally generated answer synthesis, install and run Ollama separately, pull a compatible model (the default is `qwen2.5:3b`), then create `backend/.env` from `backend/.env.example` and set:

```env
OLLAMA_ENABLED=true
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b
```

Restart the backend after changing the environment. If Ollama is unreachable, the assistant falls back to retrieval-only results and identifies its mode in the response.

## Tests

From `backend` with the virtual environment active:

```powershell
pip install -r requirements-dev.txt
pytest -q
```

The tests cover initial AMLSim import/case creation, victim complaint ownership through private access credentials, unified queue visibility, exact transaction matching, review decisions, notes/activity history, graph bounds and core edges, account risk/assistant responses, and evidence upload/download.

## Authentication and deployment boundary — important

The login endpoint and account authentication have **intentionally not been implemented yet**, as agreed for the current project stage. There are no seeded victim identities or role-switcher that pretends to be authentication. A victim's private case access code is the temporary way to reopen only that complaint.

The investigator API and investigator workspace are currently **unprotected development routes**. Run the application on `127.0.0.1` for local development only. Do not expose it to a LAN, public server or the internet, and do not use real victim/banking data until the team implements authenticated investigator access, server-enforced role-based authorization, secure victim identity management, production evidence storage, audit controls and database migrations. The access code is a transitional case-retrieval mechanism, not a substitute for full victim accounts.

## Known implementation boundaries

- The included transaction data and four alert cases are synthetic AMLSim scenarios. They should be described as research/test data in any project demonstration.
- Matching supports exact transaction-ID matches and possible account-identifier plus amount matches. A possible match is not proof that the victim's real-world payment is in the dataset.
- When no transaction identifier or supported account identifier is supplied, no dataset match is claimed; the complaint remains available for manual review.
- Graph expansion is capped at 60 accounts and 160 transfers for readability while preserving the alert-linked core transactions. It can be limited to forward, backward or both directions and up to five hops (the UI defaults to three).
- The current risk scoring is deterministic and explainable; weights and thresholds are project heuristics, not calibrated financial-institution models.
- The assistant indexes case metadata, transaction records, account indicators, investigator notes, activity and evidence metadata. It does not OCR or parse the contents of uploaded documents.
- SQLite is used for easy local setup. A production deployment still needs PostgreSQL migrations, authentication/RBAC, hardened file handling, retention controls, immutable audit logging, and operational monitoring.
