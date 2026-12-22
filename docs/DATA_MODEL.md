# FraudShield data model

The current implementation uses one shared database. Victim-submitted information and imported AMLSim data are kept in separate source tables and meet through an investigation-case abstraction.

```mermaid
erDiagram
    COMPLAINTS ||--|{ REPORTED_TRANSACTIONS : reports
    COMPLAINTS ||--o{ COMPLAINT_STATUS_HISTORY : records
    COMPLAINTS ||--o| INVESTIGATION_CASES : opens
    INVESTIGATION_CASES ||--o{ CASE_NOTES : has
    INVESTIGATION_CASES ||--o{ CASE_ACTIVITIES : records
    INVESTIGATION_CASES ||--o{ CASE_EVIDENCE : stores
    DATASET_ALERTS ||--o{ DATASET_ALERT_TRANSACTIONS : links
    FINANCIAL_TRANSACTIONS ||--o{ DATASET_ALERT_TRANSACTIONS : included_in
    FINANCIAL_ACCOUNTS ||--o{ FINANCIAL_TRANSACTIONS : sends
    FINANCIAL_ACCOUNTS ||--o{ FINANCIAL_TRANSACTIONS : receives
    DATASET_ALERTS ||--o| INVESTIGATION_CASES : creates
    REPORTED_TRANSACTIONS ||--o{ COMPLAINT_TRANSACTION_MATCHES : candidate
    FINANCIAL_TRANSACTIONS ||--o{ COMPLAINT_TRANSACTION_MATCHES : matched_to
    FINANCIAL_ACCOUNTS ||--o{ ACCOUNT_RISK_ASSESSMENTS : assessed
    ACCOUNT_RISK_ASSESSMENTS ||--o{ ACCOUNT_RISK_INDICATORS : explains
    FINANCIAL_ACCOUNTS ||--o| ACCOUNT_RISK_CURRENT : current_score
```

## Design choices

- A complaint is one reported incident and can contain multiple reported transactions.
- Transaction reference, payment provider, sender and recipient identifiers are optional. The victim may not know all details. Amount, approximate occurrence time and payment method are required for each reported transaction.
- Each complaint has a high-entropy case access credential. Only its SHA-256 hash is stored; the plaintext credential is returned once when the complaint is created.
- `investigation_cases` is the unified investigator queue. `source_type` distinguishes `VICTIM` from `DATASET`; a case points to one complaint or one AMLSim alert group.
- Imported accounts, transfers, alerts and alert-to-transfer links preserve dataset provenance. Alert-backed cases refer to the imported data; they do not duplicate transactions.
- `complaint_transaction_matches` records EXACT or POSSIBLE candidate matches with confidence and rationale. It never overwrites source records.
- `case_notes`, `case_activities` and `case_evidence` retain the investigation working record.
- `account_risk_assessments` and `account_risk_indicators` preserve explainable calculation history; `account_risk_current` stores the latest assessment.
- Login and full role-based access control are intentionally deferred. Investigator APIs are local-only until those controls are implemented.
