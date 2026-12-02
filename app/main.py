"""
app.main — серверна частина інформаційної системи RobotGuard (FastAPI).

Запуск:  uvicorn app.main:app --port 8000
Панель оператора: http://localhost:8000/
Документація API (OpenAPI): http://localhost:8000/docs
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import asdict

import numpy as np
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from robotguard.model import Params, STAGES, SIG_3D, P_ADV
from .db import Database, now
from .engine import RobotGuard, check_modify, risk_level

STATIC = os.path.join(os.path.dirname(__file__), "static")


class Telemetry(BaseModel):
    net: float = Field(..., description="Індикатор мережевої активності")
    tel: float = Field(..., description="Індикатор відхилень телеметрії")
    log: float = Field(..., description="Індикатор аномалій журналів")


class OperationRequest(BaseModel):
    subject_id: int
    resource_id: int
    op_type: str = "Зміна"


class Decision(BaseModel):
    decision: str = Field(..., pattern="^(confirm|dismiss)$")
    comment: str = ""


class ParamsIn(BaseModel):
    kappa: float = Field(..., gt=0, le=3)
    h: float = Field(..., gt=0, le=50)
    alpha: float = Field(..., gt=0, le=0.1)
    eta: float = Field(..., gt=0, le=1)


def create_app(db_path: str = ":memory:") -> FastAPI:
    app = FastAPI(title="RobotGuard — захист критичних ресурсів промислового робота",
                  version="1.0", docs_url=None)
    app.openapi_version = "3.0.2"  # сумісність із локальною збіркою Swagger UI 4.x
    db = Database(db_path)
    base = Params(theta=0.999)
    db.seed(asdict(base))
    guards: dict[int, RobotGuard] = {}

    def params() -> Params:
        r = db.q("SELECT * FROM model_params WHERE id=1")[0]
        return Params(kappa=r["kappa"], h=r["h"], alpha=r["alpha"], eta=r["eta"],
                      gamma=r["gamma"], theta=r["theta"])

    def guard(rid: int) -> RobotGuard:
        if not db.q("SELECT id FROM robot WHERE id=?", (rid,)):
            raise HTTPException(404, "Робот не знайдено")
        if rid not in guards:
            guards[rid] = RobotGuard(params())
        return guards[rid]

    app.state.db = db
    app.state.guards = guards

    # ------------------------------------------------------------ телеметрія
    @app.post("/api/robots/{rid}/telemetry")
    def telemetry(rid: int, t: Telemetry, x_api_key: str = Header(...)):
        rob = db.q("SELECT api_key FROM robot WHERE id=?", (rid,))
        if not rob:
            raise HTTPException(404, "Робот не знайдено")
        if rob[0]["api_key"] != x_api_key:
            raise HTTPException(401, "Невірний ключ доступу джерела даних")
        return ingest(rid, np.array([t.net, t.tel, t.log]))

    lock = threading.Lock()

    def ingest(rid: int, y: np.ndarray) -> dict:
        """Обробка одного пакета даних: детектори, ризик, інцидент, журнал."""
        with lock:
            return _ingest(rid, y)

    def _ingest(rid: int, y: np.ndarray) -> dict:
        g = guard(rid)
        has_open = bool(db.q("SELECT id FROM incident WHERE robot_id=? AND status='open'", (rid,)))
        r = g.process(y, incident_open=has_open)
        db.append_event(rid, r["step"], y, r["score"], r["u"], r["p_attack"],
                        r["stage"], r["alarm"])
        risks = {}
        for res in db.q("SELECT id, name, value_kuah FROM resource WHERE robot_id=?", (rid,)):
            val = g.resource_risk(r["post"], res["name"], res["value_kuah"])
            risks[res["name"]] = val
            if r["step"] % 10 == 0 or r["alarm"]:
                db.x("INSERT INTO risk_assessment(resource_id,step,ts,risk_kuah,level) "
                     "VALUES (?,?,?,?,?)", (res["id"], r["step"], now(), val,
                                            risk_level(val, res["value_kuah"])))
        incident = None
        if r["alarm"]:
            open_inc = db.q("SELECT id FROM incident WHERE robot_id=? AND status='open'", (rid,))
            if open_inc:
                incident = open_inc[0]["id"]
            else:
                incident = db.x(
                    "INSERT INTO incident(robot_id,opened_at,step,stage_est,p_attack,status,"
                    "description) VALUES (?,?,?,?,?, 'open', ?)",
                    (rid, now(), r["step"], r["stage"], r["p_attack"],
                     f"Виявлено ознаки атаки (спрацював {r['source']}): оцінена стадія "
                     f"{STAGES[r['stage']]}, P(атака) = {r['p_attack']:.3f}, "
                     f"статистика CUSUM S/σ = {r['score']:.1f}"))
            for act in ("Ізоляція мережевого сегмента контролера",
                        "Розрив активних сеансів віддаленого доступу",
                        "Блокування змін критичних ресурсів"):
                db.x("INSERT INTO defense_action(incident_id,action,u_level,ts,result) "
                     "VALUES (?,?,?,?,?)", (incident, act, r["u"], now(), "виконано"))
        return dict(step=r["step"], alarm=r["alarm"], score=r["score"], u=r["u"],
                    p_attack=r["p_attack"], stage=r["stage"], stage_name=STAGES[r["stage"]],
                    risk=risks, incident_id=incident)

    # ------------------------------------------------------------ стан
    @app.get("/api/robots")
    def robots():
        out = []
        for rb in db.q("SELECT id, model, serial_no, location, controller_ip FROM robot"):
            g = guards.get(rb["id"])
            rb["u"] = g.u if g else 0.0
            rb["open_incidents"] = db.q("SELECT COUNT(*) c FROM incident WHERE robot_id=? "
                                        "AND status='open'", (rb["id"],))[0]["c"]
            out.append(rb)
        return out

    @app.get("/api/robots/{rid}/status")
    def status(rid: int, window: int = 600):
        g = guard(rid)
        ev = db.q("SELECT step, y_net, y_tel, y_log, score, u_level, p_attack, stage_est, alarm "
                  "FROM event WHERE robot_id=? ORDER BY id DESC LIMIT ?", (rid, window))[::-1]
        post = g.flt.post
        res = []
        for r in db.q("SELECT * FROM resource WHERE robot_id=? ORDER BY integrity DESC, value_kuah DESC",
                      (rid,)):
            val = g.resource_risk(post, r["name"], r["value_kuah"])
            res.append(dict(id=r["id"], name=r["name"], integrity=r["integrity"],
                            u_star=r["u_star"], value=r["value_kuah"], risk=val,
                            level=risk_level(val, r["value_kuah"]),
                            locked=g.u >= r["u_star"]))
        return dict(robot=db.q("SELECT id, model, serial_no, location, controller_ip FROM robot "
                               "WHERE id=?", (rid,))[0],
                    u=g.u, step=g.step_no, stage_probs=post.tolist(), stages=STAGES,
                    events=ev, resources=res,
                    open_incidents=db.q("SELECT COUNT(*) c FROM incident WHERE robot_id=? "
                                        "AND status='open'", (rid,))[0]["c"])

    # ------------------------------------------------------------ інциденти
    @app.get("/api/incidents")
    def incidents(status: str | None = None, limit: int = 50):
        sql = ("SELECT i.*, r.model, r.serial_no, (SELECT COUNT(*) FROM defense_action d "
               "WHERE d.incident_id=i.id) n_actions FROM incident i JOIN robot r ON r.id=i.robot_id")
        args = ()
        if status:
            sql += " WHERE i.status=?"; args = (status,)
        return db.q(sql + " ORDER BY i.id DESC LIMIT ?", args + (limit,))

    @app.get("/api/incidents/{iid}")
    def incident(iid: int):
        inc = db.q("SELECT * FROM incident WHERE id=?", (iid,))
        if not inc:
            raise HTTPException(404, "Інцидент не знайдено")
        return dict(**inc[0], actions=db.q("SELECT * FROM defense_action WHERE incident_id=?",
                                           (iid,)))

    @app.post("/api/incidents/{iid}/decision")
    def decide(iid: int, d: Decision):
        inc = db.q("SELECT status FROM incident WHERE id=?", (iid,))
        if not inc:
            raise HTTPException(404, "Інцидент не знайдено")
        if inc[0]["status"] != "open":
            raise HTTPException(409, "Рішення щодо інциденту вже прийнято")
        st = "confirmed" if d.decision == "confirm" else "dismissed"
        db.x("UPDATE incident SET status=?, comment=? WHERE id=?", (st, d.comment, iid))
        return dict(id=iid, status=st)

    # ------------------------------------------------------------ зміни ресурсів
    @app.post("/api/operations")
    def operation(req: OperationRequest):
        s = db.q("SELECT * FROM subject WHERE id=?", (req.subject_id,))
        r = db.q("SELECT * FROM resource WHERE id=?", (req.resource_id,))
        if not s or not r:
            raise HTTPException(404, "Суб'єкт або ресурс не знайдено")
        s, r = s[0], r[0]
        g = guard(r["robot_id"])
        ok, reason = check_modify(s["integrity"], r["integrity"], r["u_star"], g.u)
        oid = db.x("INSERT INTO operation(subject_id,resource_id,op_type,ts,u_level,allowed,reason) "
                   "VALUES (?,?,?,?,?,?,?)", (s["id"], r["id"], req.op_type, now(), g.u,
                                              int(ok), reason))
        return dict(id=oid, allowed=ok, reason=reason, u=g.u)

    @app.get("/api/operations")
    def operations(limit: int = 50):
        return db.q("SELECT o.*, s.full_name, s.role, s.integrity s_level, r.name resource, "
                    "r.integrity r_level, r.u_star FROM operation o "
                    "JOIN subject s ON s.id=o.subject_id JOIN resource r ON r.id=o.resource_id "
                    "ORDER BY o.id DESC LIMIT ?", (limit,))

    @app.get("/api/subjects")
    def subjects():
        return db.q("SELECT * FROM subject")

    @app.get("/api/resources")
    def resources(robot_id: int | None = None):
        if robot_id:
            return db.q("SELECT * FROM resource WHERE robot_id=?", (robot_id,))
        return db.q("SELECT * FROM resource")

    # ------------------------------------------------------------ параметри
    @app.get("/api/params")
    def get_params():
        return db.q("SELECT * FROM model_params WHERE id=1")[0]

    @app.put("/api/params")
    def put_params(pin: ParamsIn):
        db.x("UPDATE model_params SET kappa=?, h=?, alpha=?, eta=?, updated_at=? WHERE id=1",
             (pin.kappa, pin.h, pin.alpha, pin.eta, now()))
        p = params()
        for g in guards.values():           # нові параметри діють одразу
            g.p = p; g.det.p = p; g.flt.p = p
        return get_params()

    # ------------------------------------------------------------ аудит і звіти
    @app.get("/api/audit/verify")
    def verify(robot_id: int = 1):
        return db.verify_chain(robot_id)

    @app.get("/api/reports/summary")
    def summary():
        q = lambda s, a=(): db.q(s, a)[0]["c"]
        return dict(
            events=q("SELECT COUNT(*) c FROM event"),
            alarms=q("SELECT COUNT(*) c FROM event WHERE alarm=1"),
            incidents=q("SELECT COUNT(*) c FROM incident"),
            incidents_open=q("SELECT COUNT(*) c FROM incident WHERE status='open'"),
            incidents_confirmed=q("SELECT COUNT(*) c FROM incident WHERE status='confirmed'"),
            incidents_dismissed=q("SELECT COUNT(*) c FROM incident WHERE status='dismissed'"),
            operations=q("SELECT COUNT(*) c FROM operation"),
            operations_denied=q("SELECT COUNT(*) c FROM operation WHERE allowed=0"),
            defense_actions=q("SELECT COUNT(*) c FROM defense_action"))

    # ------------------------------------------------------------ інтерфейс
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # Swagger UI з локальних файлів (без звернення до CDN — працює в ізольованій мережі)
    from fastapi.openapi.docs import get_swagger_ui_html
    try:
        import swagger_ui_bundle
        app.mount("/swagger", StaticFiles(directory=swagger_ui_bundle.swagger_ui_path), name="swagger")
        js, css = "/swagger/swagger-ui-bundle.js", "/swagger/swagger-ui.css"
    except ImportError:  # pragma: no cover
        js = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"
        css = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css"

    @app.get("/docs", include_in_schema=False)
    def docs():
        return get_swagger_ui_html(openapi_url="/openapi.json", title="RobotGuard API",
                                   swagger_js_url=js, swagger_css_url=css)

    # ------------------------------------------------------------ демонстраційна атака
    demo = dict(running=False, stop=False, robot_id=None, phase="Очікування", step=0,
                true_stage=0, true_stage_name=STAGES[0], detected_stage=None, events=[])

    def demo_event(msg: str):
        demo["events"].append(dict(step=demo["step"], text=msg))

    def demo_run(rid: int, delay: float, seed: int | None):
        rng = np.random.default_rng(seed)
        g = guard(rid)
        try:
            if g.step_no < 300:  # профіль норми ще не сформовано — коротке «навчання»
                demo["phase"] = "Формування профілю нормальної роботи"
                for _ in range(300 - g.step_no):
                    ingest(rid, rng.normal(0, 0.10, 3))
                    if demo["stop"]:
                        return
            demo["phase"] = "Нормальна робота"
            demo_event("Робот працює в штатному режимі")
            for k in range(30):
                if demo["stop"]:
                    return
                ingest(rid, rng.normal(0, 0.10, 3)); demo["step"] = k
                time.sleep(delay)
            s, detected, blocked_at = 1, False, None
            demo["phase"] = "Атака триває"
            demo_event("Нападник почав розвідку мережі цеху (S1)")
            for k in range(30, 630):
                if demo["stop"]:
                    return
                demo["step"] = k
                if 0 < s < 5 and rng.random() < P_ADV[s] * 3:  # прискорена атака для показу
                    s += 1
                    demo_event(f"Нападник перейшов на стадію {STAGES[s]} (S{s})")
                demo["true_stage"], demo["true_stage_name"] = s, STAGES[s]
                r = ingest(rid, SIG_3D[s] + rng.normal(0, 0.10, 3))
                if r["alarm"] and not detected:
                    detected = True
                    demo["detected_stage"] = s
                    early = "до отримання доступу до контролера" if s < 4 else "після доступу до контролера"
                    demo_event(f"СИСТЕМА ВИЯВИЛА АТАКУ на стадії S{s} ({early}); "
                               f"оцінена стадія S{r['stage']}, P(атака) = {r['p_attack']:.2f}")
                    demo["phase"] = "Атаку виявлено, реагування"
                    s = 0  # мережевий сегмент ізольовано — сеанс нападника розірвано
                    demo["true_stage"], demo["true_stage_name"] = 0, STAGES[0]
                    demo_event("Сегмент контролера ізольовано, сеанси віддаленого доступу розірвано")
                    blocked_at = k + 15
                if blocked_at == k:
                    subj = db.q("SELECT id, full_name FROM subject WHERE role='Інженер-програміст'")[0]
                    res = db.q("SELECT id FROM resource WHERE robot_id=? AND name='Керуюча програма'", (rid,))[0]
                    with lock:
                        op = operation(OperationRequest(subject_id=subj["id"], resource_id=res["id"],
                                                        op_type="Завантаження нової версії (вкрадені облікові дані)"))
                    demo_event(("Спробу змінити керуючу програму з вкраденими обліковими даними ("
                                + subj["full_name"] + ") ") + ("ЗАБЛОКОВАНО" if not op["allowed"] else "дозволено")
                               + f": u = {op['u']:.2f}")
                    demo["phase"] = "Атаку відбито" if not op["allowed"] else "Атаку виявлено"
                if s == 5 and not detected:
                    demo_event("Нападник змінив керуючу програму — атаку не виявлено вчасно")
                    demo["phase"] = "Компрометація"
                    break
                if blocked_at is not None and k > blocked_at + 20:
                    break
                time.sleep(delay)
            demo_event("Демонстрацію завершено. Рішення щодо інциденту — у розділі «Інциденти»")
        except Exception as exc:  # pragma: no cover
            demo_event(f"Помилка демонстрації: {exc}")
            demo["phase"] = "Помилка"
        finally:
            demo["running"] = False
            if demo["stop"]:
                demo["phase"] = "Зупинено"

    @app.post("/api/demo/attack", tags=["demo"])
    def demo_start(robot_id: int = 1, delay: float = 0.3, seed: int | None = None):
        """Запуск демонстраційної атаки на робота (імітація джерела даних у реальному часі)."""
        guard(robot_id)
        if demo["running"]:
            raise HTTPException(409, "Демонстрація вже виконується")
        demo.update(running=True, stop=False, robot_id=robot_id, phase="Підготовка", step=0,
                    true_stage=0, true_stage_name=STAGES[0], detected_stage=None, events=[])
        th = threading.Thread(target=demo_run, args=(robot_id, max(0.0, min(delay, 1.0)), seed), daemon=True)
        demo["_thread"] = th
        th.start()
        return demo_status()

    @app.get("/api/demo/status", tags=["demo"])
    def demo_status():
        return {k: v for k, v in demo.items() if not k.startswith("_")}

    @app.post("/api/demo/stop", tags=["demo"])
    def demo_stop():
        demo["stop"] = True
        return demo_status()

    app.state.demo = demo

    @app.get("/")
    def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    return app


app = create_app(os.environ.get("ROBOTGUARD_DB", ":memory:"))
