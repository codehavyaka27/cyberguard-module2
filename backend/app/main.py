from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import hashlib, hmac, re, shutil

import httpx
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import select, func, or_, inspect
from sqlalchemy.orm import Session, selectinload

from .config import settings, BACKEND_DIR
from .database import Base, SessionLocal, engine, get_db
from .models import (
    Complaint, ReportedTransaction, ComplaintStatusHistory, DatasetImportBatch,
    FinancialAccount, FinancialTransaction, DatasetAlert, DatasetAlertTransaction,
    InvestigationCase, ComplaintTransactionMatch, CaseNote, CaseActivity, CaseEvidence,
    AccountRiskCurrent, AccountRiskAssessment, AccountRiskIndicator,
)
from .schemas import ComplaintCreate, VictimLookup, CaseStatusUpdate, ReviewDecision, NoteCreate, AssistantQuestion
from .services import (
    DATASET_NAME, new_id, token_hash, make_case_reference, title_for_complaint,
    case_activity, ensure_dataset_cases, import_amlsim, load_case, run_complaint_matching,
    graph_for_case, recalculate_account_risk, serialize_case_list, serialize_case_detail,
    account_intelligence, rag_documents, retrieve_case_context, serialize_transaction,
)


def startup_database():
    # Phase 1 used a seeded-user ownership schema. Back up that local SQLite file
    # before creating the no-login, private-case-access schema used by this build.
    if engine.dialect.name == "sqlite":
        table_names = set(inspect(engine).get_table_names())
        if "complaints" in table_names:
            complaint_columns = {column["name"] for column in inspect(engine).get_columns("complaints")}
            if "access_token_hash" not in complaint_columns:
                database_path = engine.url.database
                if database_path and database_path != ":memory:":
                    source = Path(database_path).expanduser().resolve()
                    if source.exists():
                        backup = source.with_name(f"{source.stem}.phase1-backup-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}{source.suffix}")
                        engine.dispose()
                        shutil.copy2(source, backup)
                        source.unlink()
                        print(f"Previous FraudShield database backed up to: {backup}")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        total = db.scalar(select(func.count(FinancialAccount.id)).where(FinancialAccount.dataset_name == DATASET_NAME)) or 0
        source_dir = BACKEND_DIR / "data" / "amlsim_source"
        if total == 0 and (source_dir / "accounts.csv").exists():
            import_amlsim(db, source_dir)
        ensure_dataset_cases(db)
        total = db.scalar(select(func.count(FinancialAccount.id)).where(FinancialAccount.dataset_name == DATASET_NAME)) or 0
        assessed = db.scalar(select(func.count(AccountRiskCurrent.account_id))) or 0
        if total and assessed == 0:
            recalculate_account_risk(db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    startup_database()
    yield


app = FastAPI(
    title="FraudShield API",
    description="Victim complaint intake, AMLSim money-flow investigations, account intelligence and evidence-grounded case assistance.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "PATCH", "OPTIONS"], allow_headers=["*"])


def get_complaint(db: Session, complaint_id: str) -> Complaint | None:
    return db.scalar(select(Complaint).where(Complaint.id == complaint_id).options(
        selectinload(Complaint.transactions), selectinload(Complaint.status_history),
        selectinload(Complaint.investigation_case).selectinload(InvestigationCase.evidence),
    ))


def require_victim_access(complaint: Complaint | None, supplied_token: str | None) -> Complaint:
    if not complaint or not supplied_token:
        raise HTTPException(status_code=404, detail="Complaint not found or access credential is missing.")
    if not hmac.compare_digest(complaint.access_token_hash, token_hash(supplied_token)):
        raise HTTPException(status_code=404, detail="Complaint not found or access credential is invalid.")
    return complaint


def complaint_public_dict(complaint: Complaint, include_token: str | None = None) -> dict:
    case = complaint.investigation_case
    data = {
        "id": complaint.id, "case_id": case.id if case else None,
        "case_reference": complaint.case_reference, "title": complaint.title,
        "contact_name": complaint.contact_name, "contact_email": complaint.contact_email,
        "contact_phone": complaint.contact_phone, "category": complaint.category,
        "incident_description": complaint.incident_description,
        "incident_at": complaint.incident_at.isoformat() + ("Z" if complaint.incident_at.tzinfo is None else ""),
        "status": complaint.status, "match_status": complaint.match_status,
        "created_at": complaint.created_at.isoformat(), "updated_at": complaint.updated_at.isoformat(),
        "transactions": [serialize_transaction(t) for t in complaint.transactions],
        "status_history": [{"id": h.id, "status": h.status, "note": h.note, "changed_by": h.changed_by,
                            "changed_by_role": h.changed_by_role, "changed_at": h.changed_at.isoformat()} for h in complaint.status_history],
        "evidence": ([{"id": e.id, "original_filename": e.original_filename, "content_type": e.content_type,
                       "size_bytes": e.size_bytes, "uploaded_by": e.uploaded_by, "created_at": e.created_at.isoformat()} for e in case.evidence] if case else []),
    }
    if include_token: data["access_token"] = include_token
    return data


def store_evidence(db: Session, case: InvestigationCase, file: UploadFile, uploaded_by: str) -> dict:
    allowed = {"image/jpeg", "image/png", "application/pdf", "text/plain", "text/csv"}
    if file.content_type not in allowed:
        raise HTTPException(status_code=415, detail="Allowed evidence formats: JPG, PNG, PDF, TXT and CSV.")
    content = file.file.read(settings.max_evidence_bytes + 1)
    if not content: raise HTTPException(status_code=400, detail="The selected file is empty.")
    if len(content) > settings.max_evidence_bytes: raise HTTPException(status_code=413, detail="Each evidence file must be 10 MB or smaller.")
    original = Path(file.filename or "evidence").name
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", original)[:180] or "evidence"
    stored = f"{uuid4().hex}_{safe}"
    (settings.evidence_dir / stored).write_bytes(content)
    row = CaseEvidence(id=new_id(), case_id=case.id, original_filename=safe, stored_filename=stored,
                       content_type=file.content_type or "application/octet-stream", size_bytes=len(content), uploaded_by=uploaded_by)
    db.add(row)
    case_activity(db, case, "EVIDENCE_ADDED", f"Evidence file added: {safe}.", "Victim" if uploaded_by == "VICTIM" else "Investigator")
    db.commit()
    return {"id": row.id, "original_filename": row.original_filename, "content_type": row.content_type,
            "size_bytes": row.size_bytes, "uploaded_by": row.uploaded_by, "created_at": row.created_at.isoformat()}


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "service": "fraudshield-api", "version": "1.0.0", "authentication": "not_implemented_yet",
            "investigator_routes_local_only": True}


@app.post("/api/v1/complaints", status_code=status.HTTP_201_CREATED)
def create_complaint(payload: ComplaintCreate, db: Session = Depends(get_db)):
    access_token = uuid4().hex + uuid4().hex
    complaint = Complaint(
        id=new_id(), case_reference=make_case_reference(), access_token_hash=token_hash(access_token),
        title=title_for_complaint(payload.category, [t.model_dump() for t in payload.transactions]),
        contact_name=payload.contact_name, contact_email=payload.contact_email or None, contact_phone=payload.contact_phone or None,
        category=payload.category, incident_description=payload.incident_description, incident_at=payload.incident_at,
        status="SUBMITTED", match_status="NOT_RUN",
    )
    for item in payload.transactions:
        complaint.transactions.append(ReportedTransaction(id=new_id(), amount=item.amount, currency=item.currency,
            occurred_at=item.occurred_at, payment_method=item.payment_method, payment_provider=item.payment_provider,
            reference_type=item.reference_type, transaction_reference=item.transaction_reference or None,
            sender_identifier=item.sender_identifier or None, recipient_identifier=item.recipient_identifier or None,
            recipient_name=item.recipient_name or None, notes=item.notes or None))
    db.add(complaint); db.flush()
    case = InvestigationCase(id=new_id(), case_reference=complaint.case_reference, source_type="VICTIM", title=complaint.title,
        summary=payload.incident_description, complaint_id=complaint.id, review_status="NOT_REVIEWED",
        investigation_status="OPEN", priority="NORMAL")
    db.add(case); db.flush()
    db.add(ComplaintStatusHistory(id=new_id(), complaint_id=complaint.id, status="SUBMITTED",
        note="Complaint received by FraudShield.", changed_by="FraudShield intake", changed_by_role="SYSTEM"))
    case_activity(db, case, "COMPLAINT_SUBMITTED", "A new victim complaint was received.", "Victim")
    db.commit()
    status_match = run_complaint_matching(db, complaint, case)
    if status_match in {"EXACT", "POSSIBLE"}:
        # Keep account-level complaint indicators current after a newly matched submission.
        recalculate_account_risk(db)
    db.refresh(complaint)
    # reload the child collections after the matching commit
    complaint = get_complaint(db, complaint.id)
    return {**complaint_public_dict(complaint, access_token), "matching_result": status_match,
            "access_notice": "Save this access code now. It is shown only once and is required to reopen this complaint until victim login is introduced."}


@app.post("/api/v1/victim/complaints/lookup")
def lookup_victim_complaints(payload: VictimLookup, db: Session = Depends(get_db)):
    results = []
    for credential in payload.credentials:
        case_reference = credential.get("case_reference", "").strip().upper()
        access = credential.get("access_token", "").strip()
        if not case_reference or not access: continue
        complaint = db.scalar(select(Complaint).where(Complaint.case_reference == case_reference))
        if complaint and hmac.compare_digest(complaint.access_token_hash, token_hash(access)):
            results.append(complaint_public_dict(get_complaint(db, complaint.id)))
    return results


@app.get("/api/v1/victim/complaints/{complaint_id}")
def victim_complaint_detail(complaint_id: str, x_complaint_access_token: str | None = Header(default=None), db: Session = Depends(get_db)):
    complaint = require_victim_access(get_complaint(db, complaint_id), x_complaint_access_token)
    return complaint_public_dict(complaint)


@app.post("/api/v1/victim/complaints/{complaint_id}/evidence", status_code=status.HTTP_201_CREATED)
def victim_upload_evidence(complaint_id: str, file: UploadFile = File(...),
                           x_complaint_access_token: str | None = Header(default=None), db: Session = Depends(get_db)):
    complaint = require_victim_access(get_complaint(db, complaint_id), x_complaint_access_token)
    if not complaint.investigation_case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    return store_evidence(db, complaint.investigation_case, file, "VICTIM")


@app.get("/api/v1/victim/complaints/{complaint_id}/evidence/{evidence_id}")
def victim_download_evidence(complaint_id: str, evidence_id: str,
                             x_complaint_access_token: str | None = Header(default=None), db: Session = Depends(get_db)):
    complaint = require_victim_access(get_complaint(db, complaint_id), x_complaint_access_token)
    case = complaint.investigation_case
    row = next((x for x in case.evidence if x.id == evidence_id), None) if case else None
    if not row: raise HTTPException(status_code=404, detail="Evidence not found.")
    target = settings.evidence_dir / row.stored_filename
    if not target.exists(): raise HTTPException(status_code=404, detail="Evidence file is unavailable in local storage.")
    return FileResponse(target, media_type=row.content_type, filename=row.original_filename)


@app.get("/api/v1/investigator/overview")
def investigator_overview(db: Session = Depends(get_db)):
    cases = db.scalars(select(InvestigationCase)).all()
    accounts = db.scalar(select(func.count(FinancialAccount.id)).where(FinancialAccount.dataset_name == DATASET_NAME)) or 0
    transactions = db.scalar(select(func.count(FinancialTransaction.id)).where(FinancialTransaction.dataset_name == DATASET_NAME)) or 0
    high_risk = db.scalar(select(func.count(AccountRiskCurrent.account_id)).where(AccountRiskCurrent.current_level.in_(["HIGH", "CRITICAL"]))) or 0
    return {"total_cases": len(cases), "victim_complaints": sum(1 for c in cases if c.source_type == "VICTIM"),
        "dataset_cases": sum(1 for c in cases if c.source_type == "DATASET"),
        "open_cases": sum(1 for c in cases if c.investigation_status in {"OPEN", "INVESTIGATING"}),
        "information_required": sum(1 for c in cases if c.review_status == "INFORMATION_REQUIRED"),
        "closed_cases": sum(1 for c in cases if c.investigation_status == "CLOSED"),
        "high_risk_accounts": high_risk, "dataset_accounts": accounts, "dataset_transactions": transactions,
        "source_note": "AMLSim is a synthetic research dataset. Simulator alerts and labels are not real-world fraud findings."}


@app.get("/api/v1/investigator/cases")
def investigator_cases(source_type: str | None = None, status_filter: str | None = None,
                       q: str | None = None, db: Session = Depends(get_db)):
    stmt = select(InvestigationCase).options(selectinload(InvestigationCase.complaint).selectinload(Complaint.transactions)).order_by(InvestigationCase.updated_at.desc())
    if source_type and source_type.upper() in {"VICTIM", "DATASET"}: stmt = stmt.where(InvestigationCase.source_type == source_type.upper())
    if status_filter: stmt = stmt.where(or_(InvestigationCase.review_status == status_filter.upper(), InvestigationCase.investigation_status == status_filter.upper()))
    cases = db.scalars(stmt).all()
    if q:
        term = q.lower().strip()
        filtered = []
        for case in cases:
            matched = term in case.title.lower() or term in case.case_reference.lower() or term in case.summary.lower()
            if case.complaint:
                complaint = case.complaint
                matched = matched or term in complaint.contact_name.lower() or term in complaint.category.lower()
                matched = matched or any(term in (t.transaction_reference or "").lower()
                    or term in (t.sender_identifier or "").lower() or term in (t.recipient_identifier or "").lower()
                    for t in complaint.transactions)
            if case.dataset_alert_id and not matched:
                alert = db.get(DatasetAlert, case.dataset_alert_id)
                matched = bool(alert and term in alert.external_alert_id.lower())
                if not matched:
                    tx_rows = db.execute(select(FinancialTransaction.external_transaction_id,
                        FinancialAccount.external_account_id)
                        .join(DatasetAlertTransaction, DatasetAlertTransaction.transaction_id == FinancialTransaction.id)
                        .join(FinancialAccount, or_(FinancialAccount.id == FinancialTransaction.sender_account_id,
                                                    FinancialAccount.id == FinancialTransaction.receiver_account_id))
                        .where(DatasetAlertTransaction.alert_id == case.dataset_alert_id)).all()
                    matched = any(term in tx_id.lower() or term in account_id.lower() for tx_id, account_id in tx_rows)
            if matched:
                filtered.append(case)
        cases = filtered
    return [serialize_case_list(c) for c in cases]


@app.get("/api/v1/investigator/cases/{case_id}")
def investigator_case_detail(case_id: str, db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    return serialize_case_detail(db, case)


@app.patch("/api/v1/investigator/cases/{case_id}/review")
def update_review(case_id: str, payload: ReviewDecision, db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    action = payload.action.upper()
    mapping = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "REQUEST_INFO": "INFORMATION_REQUIRED"}
    if action not in mapping: raise HTTPException(status_code=422, detail="Action must be APPROVE, REJECT or REQUEST_INFO.")
    case.review_status = mapping[action]
    if action == "APPROVE": case.investigation_status = "INVESTIGATING"
    if action == "REJECT": case.investigation_status = "CLOSED"
    if case.complaint:
        case.complaint.status = "INFORMATION_REQUIRED" if action == "REQUEST_INFO" else "UNDER_INVESTIGATION" if action == "APPROVE" else "CLOSED"
        case.complaint.updated_at = datetime.now(timezone.utc)
        db.add(ComplaintStatusHistory(id=new_id(), complaint_id=case.complaint.id, status=case.complaint.status,
            note=payload.note or mapping[action].replace("_", " ").title(), changed_by="Investigation team", changed_by_role="INVESTIGATOR"))
    case.updated_at = datetime.now(timezone.utc)
    case_activity(db, case, "REVIEW_DECISION", f"Review action: {action}. {payload.note or ''}".strip(), "Investigator")
    db.commit()
    return serialize_case_detail(db, load_case(db, case_id))


@app.patch("/api/v1/investigator/cases/{case_id}/status")
def update_investigation_status(case_id: str, payload: CaseStatusUpdate, db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    allowed = {"OPEN", "INVESTIGATING", "REVIEWED", "CLOSED"}
    new_status = payload.status.upper()
    if new_status not in allowed: raise HTTPException(status_code=422, detail=f"Status must be one of {', '.join(sorted(allowed))}.")
    case.investigation_status = new_status; case.updated_at = datetime.now(timezone.utc)
    if case.complaint:
        case.complaint.status = {"OPEN": "SUBMITTED", "INVESTIGATING": "UNDER_INVESTIGATION", "REVIEWED": "REVIEWED", "CLOSED": "CLOSED"}[new_status]
        case.complaint.updated_at = datetime.now(timezone.utc)
        db.add(ComplaintStatusHistory(id=new_id(), complaint_id=case.complaint.id, status=case.complaint.status,
            note=payload.note, changed_by="Investigation team", changed_by_role="INVESTIGATOR"))
    case_activity(db, case, "STATUS_CHANGED", f"Investigation status changed to {new_status}. {payload.note or ''}".strip(), "Investigator")
    db.commit()
    return serialize_case_detail(db, load_case(db, case_id))


@app.post("/api/v1/investigator/cases/{case_id}/notes", status_code=status.HTTP_201_CREATED)
def add_case_note(case_id: str, payload: NoteCreate, db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    note = CaseNote(id=new_id(), case_id=case.id, body=payload.body, note_type=payload.note_type, author_label="Investigator")
    db.add(note); case_activity(db, case, "NOTE_ADDED", "Investigation note added.", "Investigator"); db.commit()
    return {"id": note.id, "body": note.body, "note_type": note.note_type, "author_label": note.author_label, "created_at": note.created_at.isoformat()}


@app.post("/api/v1/investigator/cases/{case_id}/evidence", status_code=status.HTTP_201_CREATED)
def investigator_upload_evidence(case_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    return store_evidence(db, case, file, "INVESTIGATOR")


@app.get("/api/v1/investigator/cases/{case_id}/evidence/{evidence_id}")
def investigator_download_evidence(case_id: str, evidence_id: str, db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    row = next((x for x in case.evidence if x.id == evidence_id), None)
    if not row: raise HTTPException(status_code=404, detail="Evidence not found.")
    target = settings.evidence_dir / row.stored_filename
    if not target.exists(): raise HTTPException(status_code=404, detail="Evidence file is unavailable in local storage.")
    return FileResponse(target, media_type=row.content_type, filename=row.original_filename)


@app.get("/api/v1/investigator/cases/{case_id}/graph")
def investigator_case_graph(case_id: str, max_hops: int = 3, direction: str = "both", db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    if direction not in {"both", "forward", "backward"}: raise HTTPException(status_code=422, detail="direction must be both, forward or backward.")
    return graph_for_case(db, case, max_hops=max_hops, direction=direction)


@app.get("/api/v1/investigator/accounts")
def investigator_accounts(q: str | None = None, risk_level: str | None = None, limit: int = 100, db: Session = Depends(get_db)):
    stmt = select(FinancialAccount).where(FinancialAccount.dataset_name == DATASET_NAME).order_by(FinancialAccount.external_account_id).limit(max(1, min(limit, 500)))
    accounts = db.scalars(stmt).all()
    results = [account_intelligence(db, a) for a in accounts]
    if q: results = [x for x in results if q.lower() in x["account_id"].lower() or q.lower() in (x["customer_reference"] or "").lower()]
    if risk_level: results = [x for x in results if x["risk_level"] == risk_level.upper()]
    results.sort(key=lambda x: (x["risk_score"], x["account_id"]), reverse=True)
    return results


@app.get("/api/v1/investigator/accounts/{external_account_id}")
def investigator_account_detail(external_account_id: str, db: Session = Depends(get_db)):
    account = db.scalar(select(FinancialAccount).where(FinancialAccount.dataset_name == DATASET_NAME, FinancialAccount.external_account_id == external_account_id))
    if not account: raise HTTPException(status_code=404, detail="Account not found in the imported AMLSim dataset.")
    data = account_intelligence(db, account, include_history=True)
    incoming = db.scalars(select(FinancialTransaction).where(FinancialTransaction.receiver_account_id == account.id).order_by(FinancialTransaction.simulation_step).limit(200)).all()
    outgoing = db.scalars(select(FinancialTransaction).where(FinancialTransaction.sender_account_id == account.id).order_by(FinancialTransaction.simulation_step).limit(200)).all()
    data["incoming_transactions"] = [{"transaction_id": t.external_transaction_id, "counterparty": db.get(FinancialAccount, t.sender_account_id).external_account_id, "amount": float(t.amount), "simulation_step": t.simulation_step} for t in incoming]
    data["outgoing_transactions"] = [{"transaction_id": t.external_transaction_id, "counterparty": db.get(FinancialAccount, t.receiver_account_id).external_account_id, "amount": float(t.amount), "simulation_step": t.simulation_step} for t in outgoing]
    return data


@app.post("/api/v1/investigator/accounts/recalculate-risk")
def recalculate_risk(db: Session = Depends(get_db)):
    return recalculate_account_risk(db)


@app.get("/api/v1/investigator/dataset/summary")
def dataset_summary(db: Session = Depends(get_db)):
    count = lambda model: db.scalar(select(func.count(model.id)).where(model.dataset_name == DATASET_NAME)) or 0
    return {"dataset_name": DATASET_NAME, "accounts": count(FinancialAccount), "transactions": count(FinancialTransaction),
        "alerts": count(DatasetAlert), "alert_linked_transactions": db.scalar(select(func.count(DatasetAlertTransaction.id))) or 0,
        "dataset_labelled_fraud_transactions": db.scalar(select(func.count(FinancialTransaction.id)).where(FinancialTransaction.dataset_name == DATASET_NAME, FinancialTransaction.dataset_is_fraud.is_(True))) or 0,
        "latest_import": (lambda b: b.imported_at.isoformat() if b else None)(db.scalar(select(DatasetImportBatch).where(DatasetImportBatch.dataset_name == DATASET_NAME).order_by(DatasetImportBatch.imported_at.desc()).limit(1))),
        "note": "AMLSim is synthetic. Dataset labels and alert patterns are provenance fields, not investigator conclusions."}


@app.post("/api/v1/investigator/cases/{case_id}/assistant")
def case_assistant(case_id: str, payload: AssistantQuestion, db: Session = Depends(get_db)):
    case = load_case(db, case_id)
    if not case: raise HTTPException(status_code=404, detail="Investigation case not found.")
    documents = rag_documents(db, case)
    context = retrieve_case_context(documents, payload.question)
    if not context:
        return {"answer": "I could not find supporting case records for that question. Try asking about a transaction reference, account, amount, alert pattern, status or recorded note.",
                "mode": "LOCAL_RETRIEVAL", "sources": [], "grounded": True}
    answer = None; mode = "LOCAL_RETRIEVAL"
    if settings.ollama_enabled:
        prompt = ("You are FraudShield's local case investigation assistant. Answer ONLY from the evidence excerpts below. "
                  "Do not infer guilt or treat AMLSim labels as real-world findings. If evidence is insufficient, say so. "
                  "Cite source labels in square brackets.\n\nEVIDENCE:\n" + "\n".join(f"[{x['source']}] {x['text']}" for x in context) +
                  "\n\nQUESTION: " + payload.question + "\nANSWER:")
        try:
            response = httpx.post(f"{settings.ollama_base_url.rstrip('/')}/api/generate", json={"model": settings.ollama_model, "prompt": prompt, "stream": False}, timeout=45)
            response.raise_for_status(); answer = response.json().get("response", "").strip(); mode = "LOCAL_OLLAMA_RAG"
        except Exception:
            answer = None
    if not answer:
        answer = "I found the following relevant records in this case. The assistant is currently in local retrieval mode; configure a local Ollama model to enable generated synthesis.\n\n" + "\n\n".join(f"[{x['source']}] {x['text']}" for x in context[:5])
    return {"answer": answer, "mode": mode, "model": settings.ollama_model if mode == "LOCAL_OLLAMA_RAG" else None,
            "sources": [{"source": x["source"], "excerpt": x["text"]} for x in context], "grounded": True}


@app.get("/api/v1/investigator/alerts")
def investigator_alerts(db: Session = Depends(get_db)):
    rows = db.scalars(select(DatasetAlert).where(DatasetAlert.dataset_name == DATASET_NAME).order_by(DatasetAlert.external_alert_id)).all()
    return [{"id": x.id, "alert_id": x.external_alert_id, "alert_type": x.alert_type, "transaction_count": x.transaction_count,
             "dataset_is_fraud": x.dataset_is_fraud} for x in rows]
