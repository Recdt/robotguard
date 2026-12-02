"""Інтеграційні тести серверної частини (FastAPI TestClient) і шару даних."""
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.db import Database, GENESIS, event_hash
from app.main import create_app

KEY = "demo-key-kr16"


@pytest.fixture()
def client():
    return TestClient(create_app(":memory:"))


def send(c, net=0.0, tel=0.0, log=0.0, rid=1, key=KEY):
    return c.post(f"/api/robots/{rid}/telemetry", headers={"X-API-Key": key},
                  json=dict(net=net, tel=tel, log=log))


def warm(c, n=300, seed=0):
    rng = np.random.default_rng(seed)
    for _ in range(n):
        y = rng.normal(0, 0.1, 3)
        send(c, *map(float, y))


# ------------------------------------------------------------------ FR1
def test_tc15_telemetry_requires_api_key(client):
    """TC-15 (FR1): дані з невірним ключем відхиляються (401)."""
    assert send(client, key="wrong").status_code == 401


def test_tc16_unknown_robot(client):
    """TC-16 (FR1): телеметрія для неіснуючого робота — 404."""
    assert send(client, rid=99).status_code == 404


def test_tc17_telemetry_validation(client):
    """TC-17 (FR1): неповний пакет телеметрії відхиляється (422)."""
    r = client.post("/api/robots/1/telemetry", headers={"X-API-Key": KEY}, json=dict(net=0.1))
    assert r.status_code == 422


def test_tc18_normal_telemetry_no_incident(client):
    """TC-18 (FR1, FR2): нормальна телеметрія обробляється без інцидентів."""
    r = send(client).json()
    assert r["alarm"] is False and r["incident_id"] is None and r["step"] == 0
    assert set(r["risk"]) >= {"Керуюча програма", "Безпекові обмеження"}


# ------------------------------------------------------------------ FR2–FR5
def test_tc19_attack_creates_incident_and_actions(client):
    """TC-19 (FR2, FR5): атака приводить до тривоги, інциденту і захисних дій."""
    warm(client)
    inc = None
    for _ in range(30):
        r = send(client, 0.12, 0.05, 0.28).json()     # слід стадії S3
        if r["alarm"]:
            inc = r["incident_id"]; break
    assert inc is not None
    d = client.get(f"/api/incidents/{inc}").json()
    assert d["status"] == "open" and len(d["actions"]) == 3


def test_tc20_risk_grows_during_attack(client):
    """TC-20 (FR3, FR4): під час атаки зростає P(атака) і ризик керуючої програми."""
    warm(client)
    before = client.get("/api/robots/1/status").json()
    for _ in range(5):
        send(client, 0.12, 0.05, 0.28)
    after = client.get("/api/robots/1/status").json()
    r0 = {x["name"]: x["risk"] for x in before["resources"]}
    r1 = {x["name"]: x["risk"] for x in after["resources"]}
    assert 1 - after["stage_probs"][0] > 1 - before["stage_probs"][0]
    assert r1["Керуюча програма"] > r0["Керуюча програма"]


def test_tc21_u_rises_while_incident_open(client):
    """TC-21 (FR5): поки інцидент відкритий, рівень захисту u(t) зростає."""
    warm(client)
    for _ in range(30):
        if send(client, 0.12, 0.05, 0.28).json()["alarm"]:
            break
    for _ in range(20):
        send(client)
    assert client.get("/api/robots/1/status").json()["u"] > 0.6


# ------------------------------------------------------------------ FR6
def test_tc22_operation_allowed_for_engineer(client):
    """TC-22 (FR6): інженер-програміст (3) змінює керуючу програму (3) — дозволено."""
    r = client.post("/api/operations", json=dict(subject_id=2, resource_id=2)).json()
    assert r["allowed"] is True


def test_tc23_operation_denied_low_level(client):
    """TC-23 (FR6): оператор (2) не може змінити керуючу програму (3)."""
    r = client.post("/api/operations", json=dict(subject_id=3, resource_id=2)).json()
    assert r["allowed"] is False and "рівень цілісності" in r["reason"]


def test_tc24_operation_denied_under_threat(client):
    """TC-24 (FR6): під час інциденту зміна програми інженером блокується (u ≥ u*)."""
    warm(client)
    for _ in range(30):
        if send(client, 0.12, 0.05, 0.28).json()["alarm"]:
            break
    for _ in range(10):
        send(client)
    r = client.post("/api/operations", json=dict(subject_id=2, resource_id=2)).json()
    assert r["allowed"] is False and "загрози" in r["reason"]
    assert client.get("/api/operations").json()[0]["allowed"] == 0


def test_tc25_operation_unknown_subject(client):
    """TC-25 (FR6): запит від неіснуючого суб'єкта — 404."""
    assert client.post("/api/operations", json=dict(subject_id=99, resource_id=2)).status_code == 404


# ------------------------------------------------------------------ FR7
def test_tc26_incident_decision(client):
    """TC-26 (FR7): оператор закриває інцидент; повторне рішення — 409; u спадає."""
    warm(client)
    inc = None
    for _ in range(30):
        r = send(client, 0.12, 0.05, 0.28).json()
        if r["alarm"]:
            inc = r["incident_id"]; break
    assert client.post(f"/api/incidents/{inc}/decision",
                       json=dict(decision="dismiss")).json()["status"] == "dismissed"
    assert client.post(f"/api/incidents/{inc}/decision",
                       json=dict(decision="confirm")).status_code == 409
    u0 = client.get("/api/robots/1/status").json()["u"]
    for _ in range(30):
        send(client)
    assert client.get("/api/robots/1/status").json()["u"] < u0
    assert client.post("/api/incidents/999/decision", json=dict(decision="confirm")).status_code == 404
    assert client.post(f"/api/incidents/{inc}/decision", json=dict(decision="x")).status_code == 422


# ------------------------------------------------------------------ FR8, FR9
def test_tc27_registry(client):
    """TC-27 (FR8): реєстр містить 2 роботи, 12 ресурсів, 4 суб'єкти."""
    assert len(client.get("/api/robots").json()) == 2
    assert len(client.get("/api/resources").json()) == 12
    assert len(client.get("/api/resources?robot_id=1").json()) == 6
    assert len(client.get("/api/subjects").json()) == 4


def test_tc28_params_update_and_validation(client):
    """TC-28 (FR9): параметри зберігаються; некоректні значення відхиляються (422)."""
    r = client.put("/api/params", json=dict(kappa=1.0, h=8, alpha=0.002, eta=0.1)).json()
    assert r["kappa"] == 1.0 and r["h"] == 8
    assert client.put("/api/params", json=dict(kappa=-1, h=8, alpha=0.002, eta=0.1)).status_code == 422
    send(client)
    assert client.get("/api/params").json()["eta"] == 0.1


# ------------------------------------------------------------------ FR10, FR11
def test_tc29_audit_chain_and_tamper_detection(client):
    """TC-29 (FR10, NFR5): ланцюжок хешів цілісний; підробка запису виявляється."""
    for _ in range(20):
        send(client)
    assert client.get("/api/audit/verify?robot_id=1").json() == dict(ok=True, checked=20,
                                                                     broken_at_step=None)
    db = client.app.state.db
    db.x("UPDATE event SET y_tel = 0.5 WHERE robot_id=1 AND step=7")
    r = client.get("/api/audit/verify?robot_id=1").json()
    assert r["ok"] is False and r["broken_at_step"] == 7


def test_tc30_summary_report(client):
    """TC-30 (FR10): зведений звіт рахує події та запити."""
    for _ in range(5):
        send(client)
    client.post("/api/operations", json=dict(subject_id=3, resource_id=2))
    s = client.get("/api/reports/summary").json()
    assert s["events"] == 5 and s["operations"] == 1 and s["operations_denied"] == 1


def test_tc31_dashboard_served(client):
    """TC-31 (FR11): панель оператора і статичні ресурси доступні."""
    r = client.get("/")
    assert r.status_code == 200 and "RobotGuard" in r.text
    assert client.get("/static/app.js").status_code == 200
    st = client.get("/api/robots/1/status?window=50").json()
    assert len(st["stage_probs"]) == 6 and len(st["resources"]) == 6
    assert client.get("/api/incidents?status=open").status_code == 200


def test_tc32_hash_function_deterministic():
    """TC-32 (FR10): хеш запису залежить від попереднього хешу та вмісту."""
    p = dict(a=1)
    assert event_hash(GENESIS, p) == event_hash(GENESIS, dict(a=1))
    assert event_hash(GENESIS, p) != event_hash("1" * 64, p)
    db = Database(); db.seed(dict(kappa=1, h=1, alpha=0.1, eta=0.1, gamma=0.7, theta=0.9))
    db.seed(dict(kappa=1, h=1, alpha=0.1, eta=0.1, gamma=0.7, theta=0.9))   # ідемпотентність
    assert len(db.q("SELECT * FROM robot")) == 2


# ------------------------------------------------------------------ NFR1
def test_tc33_latency(client):
    """TC-33 (NFR1): 95-й процентиль часу обробки пакета телеметрії ≤ 50 мс."""
    rng = np.random.default_rng(5)
    times = []
    for _ in range(400):
        y = rng.normal(0, 0.1, 3)
        t0 = time.perf_counter(); send(client, *map(float, y))
        times.append((time.perf_counter() - t0) * 1000)
    assert np.percentile(times, 95) <= 50


def test_demo_attack(tmp_path):
    """TC-39 (FR1, FR3, FR6): демонстраційна атака виявляється, а зміна програми блокується."""
    import time as _t
    from fastapi.testclient import TestClient
    from app.main import create_app
    app = create_app(str(tmp_path / "demo.sqlite"))
    c = TestClient(app)
    r = c.post("/api/demo/attack", params=dict(robot_id=1, delay=0.005, seed=7))
    assert r.status_code == 200 and r.json()["running"]
    assert c.post("/api/demo/attack", params=dict(robot_id=1, delay=0)).status_code == 409
    for _ in range(600):
        d = c.get("/api/demo/status").json()
        if not d["running"]:
            break
        _t.sleep(0.05)
    assert not d["running"]
    assert d["detected_stage"] is not None and d["detected_stage"] < 4
    assert any("ЗАБЛОКОВАНО" in e["text"] for e in d["events"])
    assert c.get("/api/incidents").json()
    ops = c.get("/api/operations").json()
    assert ops and ops[0]["allowed"] == 0
