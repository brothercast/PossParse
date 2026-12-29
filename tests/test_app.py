import json

import pytest

import app as app_module
from sanitize import sanitize_html, sanitize_for_pdf
from ai_service import extract_json_text, parse_json_response, AIResponseError


# ---------------------------------------------------------------- phases

def test_sample_cos_land_in_their_own_phases(client, sample):
    ssol_id, cos = sample
    counts = {}
    for c in cos:
        counts[c["phase"]] = counts.get(c["phase"], 0) + 1
    assert counts == {"Discovery": 3, "Engagement": 3, "Action": 2, "Completion": 2, "Legacy": 1}


def test_outcome_page_renders(client, sample):
    ssol_id, _ = sample
    response = client.get(f"/ssol/{ssol_id}")
    assert response.status_code == 200
    assert b"Sustainable Urban Farming Network" in response.data
    # The inline script must be valid: an earlier version rendered "total: ," here,
    # which stopped window.SSOL_ID from ever being set.
    page = response.get_data(as_text=True)
    stats = json.loads(page.split("window.SSOL_STATS = ", 1)[1].split(";", 1)[0])
    assert stats["total"] == 31 and stats["integrity"] == 100
    assert f'window.SSOL_ID = "{ssol_id}"' in page


def test_telemetry_counts_saved_elements(client, sample):
    from routes import calculate_ssol_telemetry
    _, cos = sample
    phases = {}
    for c in cos:
        phases.setdefault(c["phase"], []).append(c)
    telemetry = calculate_ssol_telemetry({}, cos, phases_map=phases)
    assert telemetry["entity_counts"]["ce"] == 31
    assert telemetry["phase_stats"]["Discovery"]["ce_count"] == 8


def test_new_cos_goes_to_the_phase_it_was_added_in(client, sample):
    ssol_id, _ = sample
    r = client.post("/create_cos", json={"ssol_id": ssol_id, "content": "Launch review held", "phase": "Legacy"})
    assert r.status_code == 201
    assert r.get_json()["cos"]["phase"] == "Legacy"


def test_outcome_generation_keeps_engine_phases(client, fake_ai):
    fake_ai.when("SPECULATE ENGINE", {
        "ssolsummary": "<p>A <sys type='BUDGET'>lean</sys> plan.</p>",
        "system_params": {},
        "phase_summaries": {"Discovery": "Found."},
        "phases": {
            "Discovery": ["<ce type='Research'>Site study</ce> has been completed."],
            "Action": ["<ce type='Praxis'>Pilot</ce> has been deployed.", "Second action done."],
            "Legacy": ["Playbook has been published."],
        },
    })
    r = client.post("/outcome", data={
        "selected_goal": "Farms everywhere", "selected_goal_title": "Urban Farms",
        "domain": "Food", "BUDGET": "Bootstrapped",
    })
    assert r.status_code == 302 and "/ssol/" in r.headers["Location"]
    ssol_id = r.headers["Location"].rsplit("/", 1)[1]
    with app_module.app.app_context():
        from speculate import list_cos_for_ssol, get_ssol_by_id
        cos = list_cos_for_ssol(ssol_id)
        ssol = get_ssol_by_id(ssol_id)
    by_phase = {}
    for c in cos:
        by_phase.setdefault(c["phase"], []).append(c)
    assert len(by_phase["Action"]) == 2
    assert len(by_phase["Legacy"]) == 1
    # baseline constraint conditions (BUDGET, GOAL) open Discovery, plus the one generated
    assert len(by_phase["Discovery"]) == 3
    assert "lean" in ssol["system_data"]["raw_summary"]
    assert fake_ai.image_requests == [ssol_id]   # illustration is requested, off the request path
    assert client.get(f"/ssol/{ssol_id}").status_code == 200


def test_failed_generation_saves_nothing(client, fake_ai):
    fake_ai.when("SPECULATE ENGINE", RuntimeError("model down"))
    with app_module.app.app_context():
        from models import SSOL, db
        before = db.session.query(SSOL).count()
    r = client.post("/outcome", data={"selected_goal": "x", "selected_goal_title": "y", "domain": "z"})
    assert r.status_code == 302 and "/ssol/" not in r.headers["Location"]
    with app_module.app.app_context():
        from models import SSOL, db
        assert db.session.query(SSOL).count() == before


# ---------------------------------------------------------------- COS / CE editing

def test_update_delete_cos_and_save_ce(client, sample):
    ssol_id, cos = sample
    target = cos[0]
    r = client.put(f"/update_cos/{target['id']}", json={"status": "Active", "completion_date": "2027-03-01"})
    assert r.status_code == 200
    assert r.get_json()["cos"]["status"] == "Active"
    assert r.get_json()["cos"]["completion_date"] == "2027-03-01"

    ce_id = target["conditional_elements"][0]["id"]
    payload = {"details_data": {"summary": "hello"}, "prerequisites": [{"id": "1"}]}
    assert client.put(f"/update_ce/{ce_id}", json=payload).status_code == 200
    with app_module.app.app_context():
        from speculate import get_ce_by_id
        assert get_ce_by_id(ce_id)["data"]["details_data"]["summary"] == "hello"

    assert client.delete(f"/delete_cos/{target['id']}").status_code == 200
    assert client.delete(f"/delete_cos/{target['id']}").status_code == 404


def test_editing_cos_text_keeps_data_of_surviving_elements(client, sample, fake_ai):
    ssol_id, cos = sample
    target = cos[0]
    kept = target["conditional_elements"][0]["id"]
    client.put(f"/update_ce/{kept}", json={"details_data": {"note": "keep me"}})
    fake_ai.when("Analyze the following Condition of Satisfaction", {
        "analyzed_cos_text": "Did <ce type='Research'>feasibility studies</ce> and a new <ce type='Risk'>flood audit</ce>.",
        "identified_ces": [],
    })
    r = client.put(f"/update_cos/{target['id']}", json={"content": "Did feasibility studies and a new flood audit."})
    assert r.status_code == 200
    elements = r.get_json()["cos"]["conditional_elements"]
    assert len(elements) == 2
    by_id = {e["id"]: e for e in elements}
    assert by_id[kept]["data"]["details_data"] == {"note": "keep me"}


def test_update_cos_cannot_set_arbitrary_fields(client, sample):
    ssol_id, cos = sample
    other = "00000000-0000-0000-0000-000000000001"
    r = client.put(f"/update_cos/{cos[1]['id']}", json={"ssol_id": other, "governance_log": [{"forged": True}]})
    body = r.get_json()["cos"]
    assert body["ssol_id"] == ssol_id and body["governance_log"] == []


def test_govern_and_solidify(client, sample):
    _, cos = sample
    cid = cos[2]["id"]
    r = client.post(f"/api/cos/{cid}/govern", json={"status": "Completed", "accountable": "Ops", "notes": "ok"})
    log = r.get_json()["cos"]["governance_log"]
    assert len(log) == 1 and log[0]["status"] == "Completed" and log[0]["timestamp"].endswith("Z")
    r = client.put(f"/api/cos/{cos[3]['id']}/solidify")
    assert r.get_json()["cos"]["is_holographic"] is False
    confirmed = r.get_json()["cos"]["governance_log"][-1]
    assert (confirmed["previous_status"], confirmed["status"]) == ("Proposed", "Active")


# ---------------------------------------------------------------- endpoints that used to 500

def test_impact_report(client, sample, fake_ai):
    fake_ai.when("PROPOSED CHANGE", {"title": "PROPOSED PHYSICS CHANGE", "message": "m", "severity": "warning"})
    r = client.post("/speculate_impact_report", json={"ssol_id": sample[0], "key": "BUDGET", "value": "Grant"})
    assert r.status_code == 200 and r.get_json()["impact_report"]["severity"] == "warning"


def test_recalibrated_charter_persists(client, sample, fake_ai):
    ssol_id, _ = sample
    fake_ai.when("REWRITE CHARTER", {
        "new_charter_raw": "<p>RECALIBRATED with <sys type='BUDGET'>Grant</sys><script>alert(1)</script></p>",
        "impact_report": {"title": "t", "message": "m", "severity": "info"},
    })
    r = client.post("/recalibrate_charter", json={"ssol_id": ssol_id})
    assert r.status_code == 200
    page = client.get(f"/ssol/{ssol_id}").get_data(as_text=True)
    assert "RECALIBRATED" in page and "alert(1)" not in page
    with app_module.app.app_context():
        from speculate import get_ssol_by_id
        assert get_ssol_by_id(ssol_id)["description"].startswith("Establish a network")


def test_goal_edit_updates_description_and_title(client, sample):
    ssol_id, _ = sample
    r = client.post("/update_ssol_system_node", json={"ssol_id": ssol_id, "key": "GOAL", "value": "The farms are open.", "sys_title": "Open Farms"})
    assert r.get_json()["success"]
    with app_module.app.app_context():
        from speculate import get_ssol_by_id
        ssol = get_ssol_by_id(ssol_id)
    assert ssol["description"] == "The farms are open." and ssol["title"] == "Open Farms"
    assert ssol["system_data"]["GOAL"] == "The farms are open."


def test_diagnose(client, sample, fake_ai):
    _, cos = sample
    fake_ai.when("Assess where this condition is stuck", {
        "relatedness": "clear", "possibility": "Warning", "opportunity": "BLOCKED",
        "action": "nonsense", "completion": "Clear", "advocate_message": "Name <b>owners</b>.",
    })
    r = client.post(f"/api/cos/{cos[0]['id']}/diagnose")
    d = r.get_json()["diagnostics"]
    assert r.status_code == 200
    assert (d["relatedness"], d["opportunity"], d["action"]) == ("Clear", "Blocked", "Warning")
    assert "<b>" not in d["advocate_message"]


def test_diagnose_reports_failure(client, sample, fake_ai):
    fake_ai.when("Assess where this condition is stuck", RuntimeError("model down"))
    r = client.post(f"/api/cos/{sample[1][0]['id']}/diagnose")
    assert r.status_code == 502 and r.get_json()["success"] is False


# ---------------------------------------------------------------- governance

CRITERIA = [{"id": "crit-1", "status": "Fail", "data": {"label": "Cost per site", "target": "20000"}}]


def test_governance_report(client, sample, fake_ai):
    fake_ai.when("CHARTER:", {"status": "Risk", "message": "Budget constraint at risk."})
    fake_ai.when("Node integrity is compromised", {
        "resolution": "Phase the rollout.", "impact_measurement": "Delays Completion.",
        "state_updates": [{"target_id": "crit-1", "updated_data": {"target": "25000"}}],
    })
    r = client.post("/speculate_context", json={
        "ssol_id": sample[0], "context": "governance", "cos_text": "Pilot farm deployed", "failing_criteria": CRITERIA})
    report = r.get_json()["report"]
    assert r.status_code == 200
    assert report["ombud"]["status"] == "Risk"
    assert report["advocate"]["state_updates"][0]["target_id"] == "crit-1"

    ombud_call = next(c for c in fake_ai.calls if "CHARTER:" in c["prompt"])
    # The Ombud sees the project's own constraints, the node, the roadmap and the criteria detail
    for expected in ("BUDGET: Bootstrapped", "Pilot farm deployed", "ROADMAP CONDITIONS", "Cost per site", "DIRECTIVE"):
        assert expected in ombud_call["prompt"]
    assert "Ombud" in ombud_call["system"]


def test_governance_failure_is_not_a_verdict(client, sample, fake_ai):
    fake_ai.when("CHARTER:", RuntimeError("model down"))
    r = client.post("/speculate_context", json={"ssol_id": sample[0], "context": "governance", "failing_criteria": CRITERIA})
    body = r.get_json()
    assert r.status_code == 502 and body["success"] is False and "report" not in body


def test_governance_survives_advocate_failure(client, sample, fake_ai):
    fake_ai.when("CHARTER:", {"status": "Violation", "message": "Breaks the directive."})
    fake_ai.when("Node integrity is compromised", RuntimeError("model down"))
    r = client.post("/speculate_context", json={"ssol_id": sample[0], "context": "governance", "failing_criteria": CRITERIA})
    report = r.get_json()["report"]
    assert report["ombud"]["status"] == "Violation" and report["advocate"]["unavailable"] is True


# ---------------------------------------------------------------- AI plumbing

def test_system_instruction_and_json_mode_are_sent_properly(client, sample, fake_ai):
    client.post("/speculate_context", json={"ssol_id": sample[0], "context": "narrative", "ce_type": "Research", "cos_text": "x", "sub_context": "summary"})
    call = fake_ai.calls[-1]
    assert "SSPEC Speculation Engine" in call["system"]
    assert "SSPEC Speculation Engine" not in call["prompt"]
    assert call["config"].response_mime_type == "application/json"


def test_advocate_chat_keeps_conversation_text(client, sample, fake_ai):
    fake_ai.when("find stakeholders", 'Here are two to start with.\n```json\n{"action": "inject_items", "collection": "stakeholders", "items": [{"name": "A"}]}\n```')
    r = client.post("/advocate_chat", json={"ssol_id": sample[0], "message": "find stakeholders", "ce_type": "Research", "active_tab": "stakeholders"})
    body = r.get_json()
    assert body["message"] == "Here are two to start with."
    assert body["action"]["items"] == [{"name": "A"}]
    assert fake_ai.calls[-1]["config"].response_mime_type is None


def test_future_fulfilled_stops_when_safety_check_fails(client, sample, fake_ai):
    fake_ai.when("safe and ethical to process", RuntimeError("model down"))
    r = client.post("/speculate_context", json={"ssol_id": sample[0], "context": "future_fulfilled", "goal_text": "g"})
    assert r.status_code == 502
    assert not any("completed future" in c["prompt"] for c in fake_ai.calls)


def test_json_extraction():
    assert extract_json_text('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert parse_json_response('Sure: [1, 2] done') == [1, 2]
    with pytest.raises(AIResponseError):
        parse_json_response("no json here")


# ---------------------------------------------------------------- security

@pytest.mark.parametrize("payload", [
    "<img src=x onerror=alert(1)>",
    "<script>alert(1)</script>",
    "<svg onload=alert(1)>",
    "<a href='javascript:alert(1)'>x</a>",
    "<span style='background:url(javascript:alert(1))' onclick='alert(1)'>x</span>",
    "<iframe src='https://evil.example'></iframe>",
    "<ce type='Research' onmouseover='alert(1)'>t</ce>",
    "<img src=x onerror=alert(1)//",
])
def test_sanitizer_strips_active_content(payload):
    out = sanitize_html(payload).lower()
    for bad in ("<script", "<img", "<svg", "<iframe", "<a ", "onerror=", "onclick=", "onload=", "onmouseover=", "javascript:"):
        assert bad not in out


def test_sanitizer_keeps_pills():
    # (attributes in alphabetical order, which is how BeautifulSoup writes them back)
    pill = '<span class="ce-capsule" data-ce-id="abc-123" data-ce-type="Research" style="--node-color: #ff7043;" title="Research Node"><i class="fa-solid fa-flask"></i>study</span>'
    assert sanitize_html(pill) == pill


def test_stored_script_injection_is_neutralized(client, sample):
    ssol_id, _ = sample
    client.post("/create_cos", json={"ssol_id": ssol_id, "content": "hi <img src=x onerror=alert(1)> there", "phase": "Action"})
    page = client.get(f"/ssol/{ssol_id}").get_data(as_text=True)
    assert "onerror" not in page and "hi  there" in page


def test_physics_values_cannot_break_out_of_onclick(client, sample):
    """A value with quotes must stay inside the JS string in every inline handler."""
    import html as html_lib
    import re
    ssol_id, _ = sample
    hostile = "x');alert(1);//\"><script>alert(2)</script>"
    client.post("/update_ssol_system_node", json={"ssol_id": ssol_id, "key": "BUDGET", "value": hostile})
    page = client.get(f"/ssol/{ssol_id}").get_data(as_text=True)
    assert "<script>alert(2)" not in page
    handlers = [html_lib.unescape(h) for h in re.findall(r'onclick="(openSystemEditor\([^"]*)"', page) if "alert" in h]
    assert len(handlers) >= 2          # sidebar pill and charter highlight
    for js in handlers:
        # After the browser decodes the attribute, the value must be one JSON
        # string literal: parse the arguments back and compare.
        args = json.loads("[" + js[len("openSystemEditor("):].rstrip(")").replace("''", '""').replace("'HORIZON'", '"HORIZON"') + "]")
        assert args[-1] == hostile


def test_pdf_html_is_sanitized():
    out = sanitize_for_pdf(
        '<p onclick="x()">ok</p><script>a()</script><iframe src="file:///etc/passwd"></iframe>'
        '<img src="file:///etc/passwd"><img src="http://localhost/static/a.png"><link rel="stylesheet" href="file:///x">',
        allowed_url_prefixes=("http://localhost/static/",))
    assert "file:" not in out and "<script" not in out and "<iframe" not in out and "onclick" not in out
    assert 'src="http://localhost/static/a.png"' in out


def test_cross_site_write_is_refused(client, sample):
    r = client.post("/create_cos", json={"ssol_id": sample[0], "content": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/create_cos", json={"ssol_id": sample[0], "content": "x"}, headers={"Origin": "http://localhost"})
    assert r.status_code == 201


def test_debug_route_is_off_outside_debug_mode(client):
    app_module.app.debug = False
    try:
        r = client.get("/debug")
        assert r.status_code == 302 and "/ssol/" not in r.headers["Location"]
    finally:
        app_module.app.debug = True


def test_bad_ids_do_not_crash(client):
    assert client.post("/speculate_impact_report", json={"ssol_id": "not-a-uuid", "key": "a", "value": "b"}).status_code == 404
    assert client.post("/create_cos", json={"ssol_id": "00000000-0000-0000-0000-000000000000", "content": "x"}).status_code == 404
    assert client.post("/create_cos", data="not json", content_type="application/json").status_code == 400


# ---------------------------------------------------------------- condition workbench

import io


def test_workbench_view_of_a_condition(client, sample):
    _, cos = sample
    r = client.get(f"/api/cos/{cos[0]['id']}")
    body = r.get_json()["cos"]
    assert r.status_code == 200
    labels = [e["label"] for e in body["elements"]]
    assert labels == ["feasibility studies", "site analysis", "food desert zones"]   # in reading order
    assert all(e["mapped"] is False and e["criteria_failing"] == 0 for e in body["elements"])
    assert body["evidence"] == [] and body["governance_log"] == []
    assert client.get("/api/cos/00000000-0000-0000-0000-000000000000").status_code == 404


def test_workbench_reflects_work_done_in_an_element(client, sample):
    _, cos = sample
    ce_id = cos[0]["conditional_elements"][0]["id"]
    client.put(f"/update_ce/{ce_id}", json={
        "details_data": {"summary": "Scope agreed"},
        "prerequisites": [{"id": "1"}, {"id": "2"}],
        "criteria": [{"id": "c1", "status": "Fail", "data": {}}, {"id": "c2", "status": "Compliant", "data": {}}],
    })
    element = client.get(f"/api/cos/{cos[0]['id']}").get_json()["cos"]["elements"][0]
    assert element["mapped"] and element["counts"]["prerequisites"] == 2
    assert element["criteria_total"] == 2 and element["criteria_failing"] == 1


def test_evidence_files_and_links(client, sample):
    _, cos = sample
    cid = cos[0]["id"]
    r = client.post(f"/api/cos/{cid}/evidence", data={
        "files": [(io.BytesIO(b"%PDF-1.4 site study"), "Site Study (final).pdf"), (io.BytesIO(b"a,b\n1,2\n"), "soil.csv")],
    }, content_type="multipart/form-data")
    assert r.status_code == 201
    evidence = r.get_json()["cos"]["evidence"]
    assert [e["name"] for e in evidence] == ["Site_Study_final.pdf", "soil.csv"]
    assert all("stored_name" not in e for e in evidence)          # storage detail stays server-side

    r = client.post(f"/api/cos/{cid}/evidence", json={"url": "https://example.org/permit", "name": "Permit"})
    assert r.status_code == 201 and len(r.get_json()["cos"]["evidence"]) == 3

    download = client.get(f"/api/cos/{cid}/evidence/{evidence[0]['id']}")
    assert download.status_code == 200 and download.data == b"%PDF-1.4 site study"
    assert "attachment" in download.headers["Content-Disposition"]

    r = client.delete(f"/api/cos/{cid}/evidence/{evidence[0]['id']}")
    assert len(r.get_json()["cos"]["evidence"]) == 2
    assert client.get(f"/api/cos/{cid}/evidence/{evidence[0]['id']}").status_code == 404
    assert client.delete(f"/api/cos/{cid}/evidence/{evidence[0]['id']}").status_code == 404


@pytest.mark.parametrize("filename,payload", [
    ("page.html", b"<script>alert(1)</script>"),
    ("run.exe", b"MZ"),
    ("image.svg", b"<svg onload=alert(1)>"),
    ("noextension", b"data"),
    ("empty.pdf", b""),
])
def test_evidence_refuses_unsafe_or_empty_files(client, sample, filename, payload):
    cid = sample[1][0]["id"]
    r = client.post(f"/api/cos/{cid}/evidence", data={"files": [(io.BytesIO(payload), filename)]},
                    content_type="multipart/form-data")
    assert r.status_code == 400 and r.get_json()["error"]
    assert client.get(f"/api/cos/{cid}").get_json()["cos"]["evidence"] == []


def test_evidence_refuses_non_web_links(client, sample):
    cid = sample[1][0]["id"]
    for url in ("javascript:alert(1)", "file:///etc/passwd", "not a link"):
        assert client.post(f"/api/cos/{cid}/evidence", json={"url": url}).status_code == 400


def test_decisions_and_card_changes_reach_the_ledger(client, sample):
    _, cos = sample
    cid = cos[0]["id"]
    client.post(f"/api/cos/{cid}/evidence", json={"url": "https://example.org/report", "name": "Report"})
    r = client.post(f"/api/cos/{cid}/govern", json={"status": "Completed", "accountable": "Ops lead", "notes": "Signed off"})
    body = r.get_json()["cos"]
    entry = body["governance_log"][-1]
    assert (entry["previous_status"], entry["status"], entry["evidence"]) == ("Proposed", "Completed", ["Report"])
    assert "elements" in body                                      # the workbench view comes back

    assert body["is_holographic"] is False                         # moving it forward counts as review

    # A status change made from the card is recorded too
    r = client.put(f"/update_cos/{cid}", json={"status": "Rejected"})
    log = r.get_json()["cos"]["governance_log"]
    assert len(log) == 2 and (log[-1]["previous_status"], log[-1]["status"]) == ("Completed", "Rejected")
    # ...but saving without changing status adds nothing
    r = client.put(f"/update_cos/{cid}", json={"status": "Rejected", "accountable_party": "Someone"})
    assert len(r.get_json()["cos"]["governance_log"]) == 2
    assert client.post(f"/api/cos/{cid}/govern", json={"status": "Whatever"}).status_code == 400


def test_condition_advocate(client, sample, fake_ai):
    _, cos = sample
    cid = cos[0]["id"]
    client.post(f"/api/cos/{cid}/evidence", json={"url": "https://example.org/report", "name": "Soil report"})
    fake_ai.when("next step", "Name an owner first.")
    r = client.post(f"/api/cos/{cid}/advocate", json={"message": "What is the next step?",
                    "history": [{"role": "user", "content": "hello"}, {"role": "advocate", "content": "hi"}]})
    assert r.status_code == 200 and r.get_json()["message"] == "Name an owner first."
    call = fake_ai.calls[-1]
    for expected in ("feasibility studies", "Soil report", "Accountable: nobody yet", "Bootstrapped"):
        assert expected in call["system"]
    assert call["prompt"].count("hello") == 1 and call["config"].response_mime_type is None

    assert client.post(f"/api/cos/{cid}/advocate", json={"message": "  "}).status_code == 400
    fake_ai.rules.insert(0, ("fail please", RuntimeError("model down")))
    assert client.post(f"/api/cos/{cid}/advocate", json={"message": "fail please"}).status_code == 502


def test_element_opens_without_a_model_call_once_it_has_a_conversation(client, sample, fake_ai):
    _, cos = sample
    ce = cos[0]["conditional_elements"][0]
    body = {"ce_id": ce["id"], "ce_text": "feasibility studies", "cos_content": cos[0]["content"], "phase_name": "Discovery", "phase_index": 0}

    fake_ai.when("coaching_message", {"coaching_message": "<p>Welcome</p>"})
    r = client.post("/get_ce_modal/Research", json=body)
    assert r.status_code == 200 and "Welcome" in r.get_json()["modal_html"]
    first_calls = len(fake_ai.calls)
    assert first_calls == 1

    client.put(f"/update_ce/{ce['id']}", json={"details_data": {}, "chatHistory": [{"role": "user", "content": "hi"}]})
    r = client.post("/get_ce_modal/Research", json=body)
    assert r.status_code == 200 and len(fake_ai.calls) == first_calls
