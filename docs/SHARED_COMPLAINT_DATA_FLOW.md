# FraudShield case data flow

```mermaid
flowchart TD
    V[Victim services] -->|Submit incident and payments| API[FastAPI]
    API --> C[(Complaints and reported transactions)]
    API --> I[Unified investigation case]
    CSV[Bundled IBM AMLSim CSVs] --> IMP[Idempotent importer]
    IMP --> A[(Accounts, transactions, alerts)]
    A --> DS[Four alert-backed investigation cases]
    DS --> I
    I --> W[Investigator workspace]
    W -->|Review decisions, notes, evidence| API
    API --> FS[(Local evidence storage)]
    API -->|Exact / possible matching records| M[(Complaint-to-dataset matches)]
    M --> R[Account risk recalculation]
    A --> R
    R --> AC[(Explainable risk assessments)]
```

## Victim access

- A victim may submit a complaint without creating an account.
- The API generates a private access credential, stores only its hash, and returns the credential once.
- `POST /api/v1/victim/complaints/lookup` accepts a case reference and access credential. The victim can use the same pair from another browser/device to recover the complaint.
- Victim detail and evidence endpoints verify the access credential for that complaint.
- This is a transitional case-access mechanism. It is not a user login system or identity verification.

## Investigator access

- The queue combines victim complaints and dataset-backed cases using the same `investigation_cases` model.
- Review actions and status changes are retained in case activity; victim complaint status history is also updated where applicable.
- The current investigator API is deliberately not authenticated. Bind the backend to localhost only until login and server-side role authorization are introduced.

## Matching and provenance

- Exact matching uses an exact AMLSim transaction identifier.
- Possible matching requires a supplied account identifier that maps to an AMLSim account and a reported amount within 1% of a candidate transfer. The explanation states that the dataset uses simulation steps, so a real-world time-window comparison is unavailable.
- Amount-only similarity is not used to claim a match.
- AMLSim simulator labels remain distinct from FraudShield risk scores and investigator decisions.
