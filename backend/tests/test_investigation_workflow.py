from io import BytesIO


def test_health_and_automatic_dataset_cases(client):
    empty_lookup = client.post("/api/v1/victim/complaints/lookup", json={"credentials": []})
    assert empty_lookup.status_code == 200 and empty_lookup.json() == []

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["authentication"] == "not_implemented_yet"

    summary = client.get("/api/v1/investigator/dataset/summary").json()
    assert summary["accounts"] == 100
    assert summary["transactions"] == 17144
    assert summary["alerts"] == 4

    cases = client.get("/api/v1/investigator/cases?source_type=DATASET").json()
    assert len(cases) == 4
    assert all("Alert " in item["title"] for item in cases)
    assert all(item["source_type"] == "DATASET" for item in cases)


def test_victim_complaint_is_unified_and_private(client, complaint_payload):
    created_response = client.post("/api/v1/complaints", json=complaint_payload)
    assert created_response.status_code == 201
    created = created_response.json()
    assert created["match_status"] == "EXACT"
    assert created["title"].startswith("UPI Payment Fraud")
    assert created["access_token"]

    queue = client.get("/api/v1/investigator/cases").json()
    assert len(queue) == 5
    victim_case = next(item for item in queue if item["source_type"] == "VICTIM")
    assert victim_case["title"] == created["title"]

    no_token = client.get(f"/api/v1/victim/complaints/{created['id']}")
    assert no_token.status_code == 404
    headers = {"X-Complaint-Access-Token": created["access_token"]}
    detail = client.get(f"/api/v1/victim/complaints/{created['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["case_reference"] == created["case_reference"]

    lookup = client.post("/api/v1/victim/complaints/lookup", json={"credentials": [
        {"case_reference": created["case_reference"], "access_token": created["access_token"]}
    ]})
    assert lookup.status_code == 200
    assert len(lookup.json()) == 1


def test_case_review_notes_and_timeline(client):
    case = client.get("/api/v1/investigator/cases?source_type=DATASET").json()[0]
    case_id = case["id"]

    detail = client.get(f"/api/v1/investigator/cases/{case_id}")
    assert detail.status_code == 200
    assert detail.json()["alert"] is not None
    assert len(detail.json()["dataset_transactions"]) >= 4

    note = client.post(f"/api/v1/investigator/cases/{case_id}/notes", json={"body": "Reviewed the alert-linked transfer sequence."})
    assert note.status_code == 201

    decision = client.patch(f"/api/v1/investigator/cases/{case_id}/review", json={"action": "APPROVE", "note": "Proceed with detailed tracing."})
    assert decision.status_code == 200
    assert decision.json()["review_status"] == "APPROVED"
    assert decision.json()["investigation_status"] == "INVESTIGATING"
    assert any(a["event_type"] == "REVIEW_DECISION" for a in decision.json()["activities"])
    assert any(n["body"] == "Reviewed the alert-linked transfer sequence." for n in decision.json()["notes"])


def test_graph_account_risk_and_case_assistant(client):
    cases = client.get("/api/v1/investigator/cases?source_type=DATASET").json()
    cycle_case = next(item for item in cases if "Cycle" in item["title"])
    graph = client.get(f"/api/v1/investigator/cases/{cycle_case['id']}/graph?max_hops=3&direction=both").json()
    assert graph["nodes"]
    assert graph["edges"]
    assert len(graph["nodes"]) <= 60
    assert len(graph["edges"]) <= 160
    assert any(edge["is_core"] for edge in graph["edges"])
    assert "simulation steps" in graph["note"]

    accounts = client.get("/api/v1/investigator/accounts").json()
    assert len(accounts) == 100
    assert all("risk_indicators" in account for account in accounts)
    account = client.get(f"/api/v1/investigator/accounts/{accounts[0]['account_id']}")
    assert account.status_code == 200
    assert "incoming_transactions" in account.json()

    answer = client.post(f"/api/v1/investigator/cases/{cycle_case['id']}/assistant", json={"question": "Which alert pattern is this case linked to?"})
    assert answer.status_code == 200
    assert answer.json()["mode"] in {"LOCAL_RETRIEVAL", "LOCAL_OLLAMA_RAG"}
    assert answer.json()["grounded"] is True


def test_evidence_upload_and_retrieval(client):
    case = client.get("/api/v1/investigator/cases?source_type=DATASET").json()[0]
    upload = client.post(
        f"/api/v1/investigator/cases/{case['id']}/evidence",
        files={"file": ("statement.txt", BytesIO(b"Investigation evidence"), "text/plain")},
    )
    assert upload.status_code == 201
    evidence = upload.json()
    download = client.get(f"/api/v1/investigator/cases/{case['id']}/evidence/{evidence['id']}")
    assert download.status_code == 200
    assert download.content == b"Investigation evidence"
