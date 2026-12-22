from __future__ import annotations
import csv, hashlib, json, re
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session, selectinload, aliased

from .config import settings, BACKEND_DIR
from .models import (
    Complaint, ReportedTransaction, ComplaintStatusHistory, DatasetImportBatch,
    FinancialAccount, FinancialTransaction, DatasetAlert, DatasetAlertTransaction,
    InvestigationCase, ComplaintTransactionMatch, CaseNote, CaseActivity, CaseEvidence,
    AccountRiskAssessment, AccountRiskIndicator, AccountRiskCurrent,
)

DATASET_NAME = "IBM_AMLSIM_100V_17144T"


def utc(value: datetime | None) -> str | None:
    if value is None: return None
    return value.isoformat() + ("Z" if value.tzinfo is None else "")


def safe_float(value) -> float:
    return float(value or 0)


def new_id() -> str:
    return str(uuid4())


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def make_case_reference(prefix: str = "FS") -> str:
    return f"{prefix}-{datetime.now(timezone.utc).year}-{uuid4().hex[:7].upper()}"


def title_for_complaint(category: str, txs: list[dict] | list[ReportedTransaction]) -> str:
    raw = category.replace("_", " ").strip().split()
    acronyms = {"upi": "UPI", "neft": "NEFT", "rtgs": "RTGS", "imps": "IMPS", "atm": "ATM"}
    small_words = {"and", "or", "for", "of", "to", "via"}
    clean_words = []
    for index, word in enumerate(raw):
        lower = word.lower()
        clean_words.append(acronyms.get(lower, lower if index and lower in small_words else lower.capitalize()))
    clean = " ".join(clean_words) or "Payment fraud complaint"
    amounts = [safe_float(x.get("amount") if isinstance(x, dict) else x.amount) for x in txs]
    if amounts:
        amount = sum(amounts)
        formatted_amount = f"{amount:,.2f}".rstrip("0").rstrip(".")
        return f"{clean} – ₹{formatted_amount}" if amount else clean
    return clean or "Payment fraud complaint"


def case_activity(db: Session, case: InvestigationCase, event_type: str, description: str, actor: str = "System"):
    db.add(CaseActivity(id=new_id(), case_id=case.id, event_type=event_type, description=description, actor_label=actor))


def ensure_dataset_cases(db: Session) -> int:
    alerts = db.scalars(select(DatasetAlert).where(DatasetAlert.dataset_name == DATASET_NAME).order_by(DatasetAlert.external_alert_id)).all()
    created = 0
    for alert in alerts:
        existing = db.scalar(select(InvestigationCase).where(InvestigationCase.dataset_alert_id == alert.id))
        if existing: continue
        pattern = alert.alert_type.lower().replace("_", " ").replace("-", " ")
        title = ("Suspicious Fund Collection – Fan-in Pattern" if "fan" in pattern else
                 "Circular Fund Movement – Cycle Pattern" if "cycle" in pattern else
                 f"AMLSim Alert Pattern – {pattern.title()}") + f" (Alert {alert.external_alert_id})"
        case = InvestigationCase(
            id=new_id(), case_reference=make_case_reference("DATA"), source_type="DATASET", title=title,
            summary=(f"Investigation case generated from IBM AMLSim alert {alert.external_alert_id}. "
                     f"The simulator classified this group as a {pattern} pattern and linked {alert.transaction_count} transactions. "
                     "This is a synthetic research scenario; its simulator label is not a real-world fraud determination."),
            dataset_alert_id=alert.id, review_status="NOT_REVIEWED", investigation_status="OPEN",
            priority="HIGH" if alert.transaction_count >= 5 else "NORMAL",
        )
        db.add(case); db.flush()
        case_activity(db, case, "CASE_CREATED", "Dataset investigation case created from an AMLSim alert group.")
        created += 1
    db.commit()
    return created


def import_amlsim(db: Session, data_dir: Path | None = None) -> dict:
    data_dir = data_dir or (BACKEND_DIR / "data" / "amlsim_source")
    def read(name):
        path = data_dir / name
        if not path.exists(): raise FileNotFoundError(f"Required AMLSim CSV is missing: {path}")
        with path.open("r", encoding="utf-8-sig", newline="") as f: return list(csv.DictReader(f))
    accounts = read("accounts.csv"); transactions = read("transactions.csv"); alerts = read("alerts.csv")
    expected = {
        "accounts": {"ACCOUNT_ID", "CUSTOMER_ID", "INIT_BALANCE", "COUNTRY", "ACCOUNT_TYPE", "IS_FRAUD", "TX_BEHAVIOR_ID"},
        "transactions": {"TX_ID", "SENDER_ACCOUNT_ID", "RECEIVER_ACCOUNT_ID", "TX_TYPE", "TX_AMOUNT", "TIMESTAMP", "IS_FRAUD", "ALERT_ID"},
        "alerts": {"ALERT_ID", "ALERT_TYPE", "IS_FRAUD", "TX_ID"},
    }
    for label, rows in (("accounts", accounts), ("transactions", transactions), ("alerts", alerts)):
        if not rows or not expected[label].issubset(rows[0].keys()):
            raise ValueError(f"AMLSim {label}.csv does not match the inspected schema.")
    batch = DatasetImportBatch(id=new_id(), dataset_name=DATASET_NAME, dataset_version="100vertices-10Kedges extract (17,144 rows)", source_files=json.dumps(["accounts.csv", "transactions.csv", "alerts.csv"]), status="IMPORTING")
    db.add(batch); db.flush()
    account_map = {}
    for row in accounts:
        external = row["ACCOUNT_ID"].strip()
        obj = db.scalar(select(FinancialAccount).where(FinancialAccount.dataset_name == DATASET_NAME, FinancialAccount.external_account_id == external))
        if obj is None:
            obj = FinancialAccount(id=new_id(), dataset_name=DATASET_NAME, external_account_id=external,
                customer_reference=row.get("CUSTOMER_ID") or None,
                initial_balance=Decimal(row["INIT_BALANCE"]) if row.get("INIT_BALANCE") else None,
                country=row.get("COUNTRY") or None, account_type=row.get("ACCOUNT_TYPE") or None,
                dataset_is_fraud=row.get("IS_FRAUD", "").lower() in {"true", "1", "yes"},
                transaction_behavior_id=row.get("TX_BEHAVIOR_ID") or None)
            db.add(obj); db.flush()
        account_map[external] = obj.id
    tx_map = {}; inserted_transactions = 0
    for row in transactions:
        external = row["TX_ID"].strip()
        obj = db.scalar(select(FinancialTransaction).where(FinancialTransaction.dataset_name == DATASET_NAME, FinancialTransaction.external_transaction_id == external))
        if obj is None:
            sender, receiver = row["SENDER_ACCOUNT_ID"].strip(), row["RECEIVER_ACCOUNT_ID"].strip()
            if sender not in account_map or receiver not in account_map: raise ValueError(f"Transaction {external} references an unknown account.")
            alert_id = row.get("ALERT_ID", "-1").strip()
            obj = FinancialTransaction(id=new_id(), dataset_name=DATASET_NAME, import_batch_id=batch.id,
                external_transaction_id=external, sender_account_id=account_map[sender], receiver_account_id=account_map[receiver],
                transaction_type=row["TX_TYPE"].strip(), amount=Decimal(row["TX_AMOUNT"]),
                simulation_step=int(row["TIMESTAMP"]), dataset_is_fraud=row.get("IS_FRAUD", "").lower() in {"true", "1", "yes"},
                dataset_alert_id=None if alert_id in {"", "-1"} else alert_id)
            db.add(obj); db.flush(); inserted_transactions += 1
        tx_map[external] = obj.id
    alert_map = {}
    for row in alerts:
        external_alert = row["ALERT_ID"].strip()
        if external_alert not in alert_map:
            alert_obj = db.scalar(select(DatasetAlert).where(DatasetAlert.dataset_name == DATASET_NAME, DatasetAlert.external_alert_id == external_alert))
            if alert_obj is None:
                alert_obj = DatasetAlert(id=new_id(), dataset_name=DATASET_NAME, import_batch_id=batch.id,
                    external_alert_id=external_alert, alert_type=row["ALERT_TYPE"].strip(),
                    dataset_is_fraud=row.get("IS_FRAUD", "").lower() in {"true", "1", "yes"}, transaction_count=0)
                db.add(alert_obj); db.flush()
            alert_map[external_alert] = alert_obj
        tx_id = tx_map.get(row["TX_ID"].strip())
        if not tx_id: raise ValueError(f"Alert references missing transaction {row['TX_ID']}.")
        existing = db.scalar(select(DatasetAlertTransaction).where(DatasetAlertTransaction.alert_id == alert_map[external_alert].id, DatasetAlertTransaction.transaction_id == tx_id))
        if not existing: db.add(DatasetAlertTransaction(id=new_id(), alert_id=alert_map[external_alert].id, transaction_id=tx_id))
    db.flush()
    for alert in alert_map.values():
        alert.transaction_count = db.scalar(select(func.count(DatasetAlertTransaction.id)).where(DatasetAlertTransaction.alert_id == alert.id)) or 0
    batch.account_count = len(accounts); batch.transaction_count = inserted_transactions; batch.alert_count = len(alert_map); batch.status = "COMPLETED"
    db.commit()
    created_cases = ensure_dataset_cases(db)
    return {"accounts": len(accounts), "transactions": len(transactions), "new_transactions": inserted_transactions, "alerts": len(alert_map), "new_cases": created_cases}


def load_case(db: Session, case_id: str) -> InvestigationCase | None:
    stmt = select(InvestigationCase).where(InvestigationCase.id == case_id).options(
        selectinload(InvestigationCase.complaint).selectinload(Complaint.transactions),
        selectinload(InvestigationCase.notes), selectinload(InvestigationCase.activities), selectinload(InvestigationCase.evidence),
    )
    return db.scalar(stmt.execution_options(populate_existing=True))


def run_complaint_matching(db: Session, complaint: Complaint, case: InvestigationCase) -> str:
    db.query(ComplaintTransactionMatch).filter(ComplaintTransactionMatch.reported_transaction_id.in_(
        select(ReportedTransaction.id).where(ReportedTransaction.complaint_id == complaint.id)
    )).delete(synchronize_session=False)
    exact_found = False; possible_found = False
    for reported in complaint.transactions:
        reference = (reported.transaction_reference or "").strip()
        if reference:
            found = db.scalar(select(FinancialTransaction).where(FinancialTransaction.dataset_name == DATASET_NAME,
                FinancialTransaction.external_transaction_id == reference))
            if found:
                db.add(ComplaintTransactionMatch(id=new_id(), reported_transaction_id=reported.id, financial_transaction_id=found.id,
                    match_type="EXACT", confidence=100, reason="The submitted transaction reference exactly matches the AMLSim transaction identifier."))
                exact_found = True; continue
        identifiers = {x.strip() for x in [reported.sender_identifier, reported.recipient_identifier] if x and x.strip()}
        if not identifiers: continue
        accounts = db.scalars(select(FinancialAccount).where(FinancialAccount.dataset_name == DATASET_NAME,
            FinancialAccount.external_account_id.in_(identifiers))).all()
        account_ids = {a.id for a in accounts}
        if not account_ids: continue
        candidates = db.scalars(select(FinancialTransaction).where(FinancialTransaction.dataset_name == DATASET_NAME,
            or_(FinancialTransaction.sender_account_id.in_(account_ids), FinancialTransaction.receiver_account_id.in_(account_ids)))).all()
        for tx in candidates:
            amt = safe_float(tx.amount); reported_amt = safe_float(reported.amount)
            if amt and abs(amt - reported_amt) / amt <= 0.01:
                db.add(ComplaintTransactionMatch(id=new_id(), reported_transaction_id=reported.id, financial_transaction_id=tx.id,
                    match_type="POSSIBLE", confidence=65, reason="A supplied account identifier matches an AMLSim account and the reported amount is within 1%. The dataset timestamp is a simulation step, so time-based confirmation is unavailable."))
                possible_found = True
    status = "EXACT" if exact_found else "POSSIBLE" if possible_found else "NONE"
    complaint.match_status = status
    case.review_status = "MATCH_FOUND" if status in {"EXACT", "POSSIBLE"} else "NOT_REVIEWED"
    db.flush()
    case_activity(db, case, "MATCH_COMPLETED", f"Dataset matching completed: {status}.")
    db.commit()
    return status


def _account_details_map(db: Session, account_ids: set[str]) -> dict[str, FinancialAccount]:
    if not account_ids: return {}
    rows = db.scalars(select(FinancialAccount).where(FinancialAccount.id.in_(account_ids))).all()
    return {x.id: x for x in rows}


def graph_for_case(db: Session, case: InvestigationCase, max_hops: int = 3, direction: str = "both") -> dict:
    max_hops = max(1, min(int(max_hops), 5))
    alert_id = case.dataset_alert_id
    if not alert_id and case.complaint_id:
        matches = db.scalars(select(ComplaintTransactionMatch).join(ReportedTransaction).where(ReportedTransaction.complaint_id == case.complaint_id)).all()
        core_tx_ids = {m.financial_transaction_id for m in matches}
    else:
        core_tx_ids = {x for x in db.scalars(select(DatasetAlertTransaction.transaction_id).where(DatasetAlertTransaction.alert_id == alert_id)).all()}
    core = db.scalars(select(FinancialTransaction).where(FinancialTransaction.id.in_(core_tx_ids))).all() if core_tx_ids else []
    visited = set()
    for tx in core: visited.update([tx.sender_account_id, tx.receiver_account_id])
    if not visited: return {"nodes": [], "edges": [], "core_account_ids": [], "max_hops": max_hops, "note": "No matched or alert-linked transaction records are available for this case."}
    # A dense AMLSim component can reach nearly every account within three hops.
    # Keep the alert's own transactions intact and bound the exploratory expansion.
    max_graph_nodes, max_graph_edges = 60, 160
    frontier = set(visited); included_tx = {tx.id: tx for tx in core}; node_hops = {n: 0 for n in visited}
    for hop in range(1, max_hops + 1):
        if len(visited) >= max_graph_nodes or len(included_tx) >= max_graph_edges: break
        clauses = []
        if direction in {"both", "forward"}: clauses.append(FinancialTransaction.sender_account_id.in_(frontier))
        if direction in {"both", "backward"}: clauses.append(FinancialTransaction.receiver_account_id.in_(frontier))
        if not clauses: break
        rows = db.scalars(select(FinancialTransaction).where(FinancialTransaction.dataset_name == DATASET_NAME, or_(*clauses))
                          .order_by(FinancialTransaction.simulation_step, FinancialTransaction.external_transaction_id).limit(500)).all()
        next_frontier = set()
        for tx in rows:
            if tx.id in included_tx: continue
            new_nodes = [n for n in (tx.sender_account_id, tx.receiver_account_id) if n not in visited]
            available = max_graph_nodes - len(visited)
            if len(new_nodes) > available: new_nodes = new_nodes[:available]
            allowed = set(visited) | set(new_nodes)
            if tx.sender_account_id not in allowed or tx.receiver_account_id not in allowed: continue
            included_tx[tx.id] = tx
            for node in new_nodes:
                visited.add(node); next_frontier.add(node); node_hops[node] = hop
            if len(included_tx) >= max_graph_edges or len(visited) >= max_graph_nodes: break
        frontier = next_frontier
        if not frontier: break
    account_map = _account_details_map(db, visited)
    risk_map = {x.account_id: x for x in db.scalars(select(AccountRiskCurrent).where(AccountRiskCurrent.account_id.in_(visited))).all()}
    case_alerts = defaultdict(set)
    if visited:
        alert_rows = db.execute(select(DatasetAlertTransaction.transaction_id, DatasetAlert.external_alert_id)
            .join(DatasetAlert, DatasetAlert.id == DatasetAlertTransaction.alert_id)
            .where(DatasetAlertTransaction.transaction_id.in_(included_tx.keys()))).all()
        for tx_id, alert_code in alert_rows: case_alerts[tx_id].add(alert_code)
    nodes = []
    for aid in sorted(visited, key=lambda x: account_map[x].external_account_id if x in account_map else x):
        a = account_map.get(aid); r = risk_map.get(aid)
        nodes.append({"id": aid, "account_id": a.external_account_id if a else aid,
            "label": f"Account {a.external_account_id}" if a else "Unknown account",
            "dataset_is_fraud": a.dataset_is_fraud if a else None, "account_type": a.account_type if a else None,
            "country": a.country if a else None, "risk_score": safe_float(r.current_score) if r else 0,
            "risk_level": r.current_level if r else "NOT_ASSESSED", "hop": node_hops.get(aid, 0), "is_core": aid in {n for tx in core for n in [tx.sender_account_id, tx.receiver_account_id]}})
    edges = []
    for tx in sorted(included_tx.values(), key=lambda x: (x.simulation_step, x.external_transaction_id)):
        edges.append({"id": tx.id, "transaction_id": tx.external_transaction_id, "source": tx.sender_account_id, "target": tx.receiver_account_id,
            "amount": safe_float(tx.amount), "currency": "AMLSim units", "transaction_type": tx.transaction_type,
            "simulation_step": tx.simulation_step, "dataset_is_fraud": tx.dataset_is_fraud,
            "is_core": tx.id in core_tx_ids})
    # Detect whether the returned directed subgraph contains a cycle.
    adjacency = defaultdict(list)
    for e in edges: adjacency[e["source"]].append(e["target"])
    visiting, visited_nodes, has_cycle = set(), set(), False
    def visit(node):
        nonlocal has_cycle
        if node in visiting: has_cycle = True; return
        if node in visited_nodes or has_cycle: return
        visiting.add(node)
        for nxt in adjacency[node]: visit(nxt)
        visiting.remove(node); visited_nodes.add(node)
    for n in visited: visit(n)
    return {"nodes": nodes, "edges": edges, "core_account_ids": [n for n in visited if node_hops.get(n, 0) == 0],
        "max_hops": max_hops, "direction": direction, "contains_cycle": has_cycle,
        "note": "AMLSim TIMESTAMP values are simulation steps, not calendar timestamps. Graph ordering follows simulator steps; no real-world 48-hour window is applied. Expansion is bounded to 60 accounts and 160 transfers for readability; alert-linked transfers are retained."}


def recalculate_account_risk(db: Session) -> dict:
    accounts = db.scalars(select(FinancialAccount).where(FinancialAccount.dataset_name == DATASET_NAME)).all()
    txs = db.scalars(select(FinancialTransaction).where(FinancialTransaction.dataset_name == DATASET_NAME)).all()
    alert_links = db.execute(select(DatasetAlertTransaction.transaction_id, DatasetAlert.id, DatasetAlert.alert_type)
        .join(DatasetAlert, DatasetAlert.id == DatasetAlertTransaction.alert_id)).all()
    alert_by_tx = defaultdict(list); alert_ids_by_account = defaultdict(set)
    tx_by_id = {t.id: t for t in txs}
    for txid, alertid, typ in alert_links:
        alert_by_tx[txid].append(typ.lower())
        tx = tx_by_id.get(txid)
        if tx:
            alert_ids_by_account[tx.sender_account_id].add(alertid); alert_ids_by_account[tx.receiver_account_id].add(alertid)
    incoming = defaultdict(list); outgoing = defaultdict(list); neighbor_pairs = Counter()
    for t in txs:
        incoming[t.receiver_account_id].append(t); outgoing[t.sender_account_id].append(t)
        neighbor_pairs[(t.sender_account_id, t.receiver_account_id)] += 1
    matched_complaints = defaultdict(set)
    matches = db.execute(select(ComplaintTransactionMatch.financial_transaction_id, Complaint.id)
        .join(ReportedTransaction, ReportedTransaction.id == ComplaintTransactionMatch.reported_transaction_id)
        .join(Complaint, Complaint.id == ReportedTransaction.complaint_id)).all()
    for txid, cid in matches:
        t = tx_by_id.get(txid)
        if t:
            matched_complaints[t.sender_account_id].add(cid); matched_complaints[t.receiver_account_id].add(cid)
    assessments = 0
    for a in accounts:
        indicators = []
        linked_alert_types = [typ for tx in txs if tx.sender_account_id == a.id or tx.receiver_account_id == a.id for typ in alert_by_tx.get(tx.id, [])]
        fan_in_alert = any("fan_in" in x or "fan in" in x for x in linked_alert_types)
        if fan_in_alert:
            indicators.append(("FAN_IN", str(len(incoming[a.id])), 20, "Account participates in an AMLSim fan-in alert group with multiple incoming transfers."))
        if len(outgoing[a.id]) >= 4:
            indicators.append(("FAN_OUT", str(len(outgoing[a.id])), 15, "Account has four or more outgoing transfers in the imported transaction set."))
        rapid = False; rapid_pairs = 0
        for inc in incoming[a.id]:
            for out in outgoing[a.id]:
                if 0 <= out.simulation_step - inc.simulation_step <= 2:
                    rapid = True; rapid_pairs += 1
        if rapid:
            indicators.append(("RAPID_ONWARD", str(rapid_pairs), 15, "At least one incoming transfer is followed by an outgoing transfer within two simulator steps."))
        if len(alert_ids_by_account[a.id]) >= 2:
            indicators.append(("PRIOR_NETWORK", str(len(alert_ids_by_account[a.id])), 15, "Account appears in more than one distinct AMLSim alert group."))
        repeated = max([v for (s, r), v in neighbor_pairs.items() if s == a.id or r == a.id] or [0])
        if repeated >= 2:
            indicators.append(("REPEATED_PATTERN", str(repeated), 10, "The same directed account pair has repeated transfers in the source data."))
        complaint_count = len(matched_complaints[a.id])
        if complaint_count >= 2:
            indicators.append(("MULTIPLE_COMPLAINTS", str(complaint_count), 25, "Two or more victim complaints are matched to transactions involving this account."))
        score = min(100, sum(x[2] for x in indicators))
        level = "CRITICAL" if score >= 70 else "HIGH" if score >= 45 else "MEDIUM" if score >= 20 else "LOW"
        assessment_id = new_id()
        assessment = AccountRiskAssessment(id=assessment_id, account_id=a.id, risk_score=score, risk_level=level,
            calculation_version="fraudshield-risk-v1", calculation_reason="Score is the sum of explainable indicator weights; it is a prioritisation aid, not a finding of fraud.")
        db.add(assessment); db.flush()
        for typ, observed, contribution, explanation in indicators:
            db.add(AccountRiskIndicator(id=new_id(), assessment_id=assessment_id, indicator_type=typ,
                observed_value=observed, contribution=contribution, explanation=explanation))
        current = db.get(AccountRiskCurrent, a.id)
        if current is None:
            db.add(AccountRiskCurrent(account_id=a.id, latest_assessment_id=assessment_id, current_score=score, current_level=level))
        else:
            current.latest_assessment_id = assessment_id; current.current_score = score; current.current_level = level
        assessments += 1
    db.flush()
    # Update case-level score to the highest current score among connected accounts.
    cases = db.scalars(select(InvestigationCase).where(InvestigationCase.source_type == "DATASET")).all()
    for case in cases:
        graph = graph_for_case(db, case, max_hops=1, direction="both")
        scores = [n["risk_score"] for n in graph["nodes"] if n.get("risk_score") is not None]
        case.risk_score = max(scores) if scores else 0
    db.commit()
    return {"accounts_assessed": assessments, "calculation_version": "fraudshield-risk-v1"}


def serialize_transaction(t: ReportedTransaction) -> dict:
    return {"id": t.id, "amount": safe_float(t.amount), "currency": t.currency, "occurred_at": utc(t.occurred_at),
        "payment_method": t.payment_method, "payment_provider": t.payment_provider, "reference_type": t.reference_type,
        "transaction_reference": t.transaction_reference, "sender_identifier": t.sender_identifier,
        "recipient_identifier": t.recipient_identifier, "recipient_name": t.recipient_name, "notes": t.notes}


def serialize_case_list(case: InvestigationCase) -> dict:
    complaint = case.complaint
    return {"id": case.id, "case_reference": case.case_reference, "source_type": case.source_type,
        "title": case.title, "summary": case.summary, "review_status": case.review_status,
        "investigation_status": case.investigation_status, "priority": case.priority,
        "risk_score": safe_float(case.risk_score) if case.risk_score is not None else None,
        "created_at": utc(case.created_at), "updated_at": utc(case.updated_at),
        "category": complaint.category if complaint else None,
        "match_status": complaint.match_status if complaint else None,
        "reported_amount": sum(safe_float(t.amount) for t in complaint.transactions) if complaint else None,
        "transaction_count": len(complaint.transactions) if complaint else None,
        "contact_name": complaint.contact_name if complaint else None}


def serialize_case_detail(db: Session, case: InvestigationCase) -> dict:
    complaint = case.complaint
    alert = db.get(DatasetAlert, case.dataset_alert_id) if case.dataset_alert_id else None
    report_txs = [serialize_transaction(t) for t in complaint.transactions] if complaint else []
    matched = []
    if complaint:
        rows = db.execute(select(ComplaintTransactionMatch, FinancialTransaction)
            .join(FinancialTransaction, FinancialTransaction.id == ComplaintTransactionMatch.financial_transaction_id)
            .join(ReportedTransaction, ReportedTransaction.id == ComplaintTransactionMatch.reported_transaction_id)
            .where(ReportedTransaction.complaint_id == complaint.id)).all()
        for m, t in rows:
            matched.append({"match_type": m.match_type, "confidence": safe_float(m.confidence), "reason": m.reason,
                "transaction_id": t.external_transaction_id, "sender_account_id": t.sender_account_id,
                "receiver_account_id": t.receiver_account_id, "amount": safe_float(t.amount), "simulation_step": t.simulation_step})
    linked = []
    if alert:
        sender_account = aliased(FinancialAccount)
        receiver_account = aliased(FinancialAccount)
        rows = db.execute(select(FinancialTransaction, sender_account, receiver_account)
            .join(sender_account, sender_account.id == FinancialTransaction.sender_account_id)
            .join(receiver_account, receiver_account.id == FinancialTransaction.receiver_account_id)
            .join(DatasetAlertTransaction, DatasetAlertTransaction.transaction_id == FinancialTransaction.id)
            .where(DatasetAlertTransaction.alert_id == alert.id)).all()
        for tx, sender, receiver in rows:
            linked.append({"id": tx.id, "transaction_id": tx.external_transaction_id, "sender_account_id": sender.external_account_id,
                "receiver_account_id": receiver.external_account_id, "amount": safe_float(tx.amount), "currency": "AMLSim units",
                "transaction_type": tx.transaction_type, "simulation_step": tx.simulation_step, "dataset_is_fraud": tx.dataset_is_fraud})
    return {**serialize_case_list(case), "complaint": ({"contact_name": complaint.contact_name, "contact_email": complaint.contact_email,
        "contact_phone": complaint.contact_phone, "category": complaint.category, "description": complaint.incident_description,
        "incident_at": utc(complaint.incident_at), "transactions": report_txs} if complaint else None),
        "alert": ({"external_alert_id": alert.external_alert_id, "alert_type": alert.alert_type,
            "dataset_is_fraud": alert.dataset_is_fraud, "transaction_count": alert.transaction_count,
            "source": "IBM AMLSim simulator-generated alert"} if alert else None),
        "reported_transactions": report_txs, "matched_transactions": matched, "dataset_transactions": linked,
        "notes": [{"id": n.id, "body": n.body, "note_type": n.note_type, "author_label": n.author_label, "created_at": utc(n.created_at)} for n in case.notes],
        "activities": [{"id": a.id, "event_type": a.event_type, "description": a.description, "actor_label": a.actor_label, "created_at": utc(a.created_at)} for a in case.activities],
        "evidence": [{"id": e.id, "original_filename": e.original_filename, "content_type": e.content_type,
            "size_bytes": e.size_bytes, "uploaded_by": e.uploaded_by, "created_at": utc(e.created_at)} for e in case.evidence]}


def account_intelligence(db: Session, account: FinancialAccount, include_history: bool = False) -> dict:
    incoming_rows = db.scalars(select(FinancialTransaction).where(FinancialTransaction.receiver_account_id == account.id)).all()
    outgoing_rows = db.scalars(select(FinancialTransaction).where(FinancialTransaction.sender_account_id == account.id)).all()
    current = db.get(AccountRiskCurrent, account.id)
    indicators = []
    if current:
        rows = db.scalars(select(AccountRiskIndicator).where(AccountRiskIndicator.assessment_id == current.latest_assessment_id)).all()
        indicators = [{"type": x.indicator_type, "observed_value": x.observed_value, "contribution": safe_float(x.contribution), "explanation": x.explanation} for x in rows]
    alert_ids = db.scalars(select(DatasetAlert.external_alert_id).join(DatasetAlertTransaction, DatasetAlertTransaction.alert_id == DatasetAlert.id)
        .join(FinancialTransaction, FinancialTransaction.id == DatasetAlertTransaction.transaction_id)
        .where(or_(FinancialTransaction.sender_account_id == account.id, FinancialTransaction.receiver_account_id == account.id)).distinct()).all()
    risk_history = []
    if include_history:
        history = db.scalars(select(AccountRiskAssessment).where(AccountRiskAssessment.account_id == account.id)
            .order_by(AccountRiskAssessment.calculated_at.desc()).limit(12)).all()
        risk_history = [{"risk_score": safe_float(item.risk_score), "risk_level": item.risk_level,
            "calculation_version": item.calculation_version, "calculation_reason": item.calculation_reason,
            "calculated_at": utc(item.calculated_at)} for item in history]
    return {"id": account.id, "account_id": account.external_account_id, "customer_reference": account.customer_reference,
        "country": account.country, "account_type": account.account_type, "initial_balance": safe_float(account.initial_balance),
        "dataset_is_fraud": account.dataset_is_fraud, "incoming_count": len(incoming_rows), "outgoing_count": len(outgoing_rows),
        "total_received": sum(safe_float(x.amount) for x in incoming_rows), "total_sent": sum(safe_float(x.amount) for x in outgoing_rows),
        "risk_score": safe_float(current.current_score) if current else 0, "risk_level": current.current_level if current else "NOT_ASSESSED",
        "risk_indicators": indicators, "risk_history": risk_history, "related_alert_ids": alert_ids,
        "data_notice": "Account attributes and fraud labels are source-dataset fields. FraudShield risk scores are independently calculated prioritisation signals."}


def rag_documents(db: Session, case: InvestigationCase) -> list[dict]:
    docs = [{"source": "case", "text": f"Case title: {case.title}. Summary: {case.summary}. Review status: {case.review_status}. Investigation status: {case.investigation_status}. Priority: {case.priority}."}]
    if case.complaint:
        c = case.complaint
        docs.append({"source": "complaint", "text": f"Victim complaint category: {c.category}. Incident description: {c.incident_description}. Incident time: {utc(c.incident_at)}. Match status: {c.match_status}."})
        for t in c.transactions:
            docs.append({"source": f"reported transaction {t.transaction_reference or t.id}", "text": f"Reported amount {t.amount} {t.currency}; method {t.payment_method}; provider {t.payment_provider}; reference {t.transaction_reference}; sender {t.sender_identifier}; recipient {t.recipient_identifier}; occurred {utc(t.occurred_at)}."})
    if case.dataset_alert_id:
        alert = db.get(DatasetAlert, case.dataset_alert_id)
        if alert:
            docs.append({"source": f"AMLSim alert {alert.external_alert_id}", "text": f"Alert pattern {alert.alert_type}; linked transactions {alert.transaction_count}; simulator fraud label {alert.dataset_is_fraud}. This is synthetic simulator metadata, not a real-world conclusion."})
            graph = graph_for_case(db, case, max_hops=3)
            for e in graph["edges"]:
                docs.append({"source": f"transaction {e['transaction_id']}", "text": f"Transfer from account {next((n['account_id'] for n in graph['nodes'] if n['id']==e['source']), e['source'])} to account {next((n['account_id'] for n in graph['nodes'] if n['id']==e['target']), e['target'])}; amount {e['amount']} AMLSim units; simulation step {e['simulation_step']}; source fraud label {e['dataset_is_fraud']}."})
            for n in graph["nodes"]:
                docs.append({"source": f"account {n['account_id']}", "text": f"Account {n['account_id']}; risk score {n['risk_score']}; risk level {n['risk_level']}; source fraud label {n['dataset_is_fraud']}; hop {n['hop']}."})
    for n in case.notes: docs.append({"source": f"investigation note {n.id}", "text": n.body})
    for a in case.activities: docs.append({"source": f"case activity {a.event_type}", "text": a.description})
    for e in case.evidence: docs.append({"source": f"evidence file {e.original_filename}", "text": f"Evidence filename {e.original_filename}, uploaded by {e.uploaded_by}, size {e.size_bytes} bytes."})
    return docs


def retrieve_case_context(docs: list[dict], question: str, limit: int = 8) -> list[dict]:
    tokens = [x.lower() for x in re.findall(r"[a-zA-Z0-9_-]+", question) if len(x) > 2]
    if not tokens: return []
    scored = []
    for doc in docs:
        text = doc["text"]; lower = text.lower()
        score = sum(lower.count(t) for t in set(tokens))
        if score: scored.append((score, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [{**doc, "relevance": score} for score, doc in scored[:limit]]


def serialise_activity(a: CaseActivity) -> dict:
    return {"id": a.id, "event_type": a.event_type, "description": a.description, "actor_label": a.actor_label, "created_at": utc(a.created_at)}
