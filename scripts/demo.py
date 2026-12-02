"""
Демонстрація роботи системи RobotGuard і знімки екранів для пояснювальної записки.

1) запускає сервер (uvicorn) з файловою БД;
2) імітує телеметрію двох роботів: на роботі №1 — дві спроби атаки;
3) виконує запити на зміну критичних ресурсів (дозволені та відхилені);
4) знімає екрани всіх розділів панелі оператора (Playwright + Chrome).
"""
import os
import subprocess
import sys
import time

import httpx
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from robotguard.model import SIG_3D, DRIFT_3D, P_ADV  # noqa: E402

PORT = 8765
URL = f"http://127.0.0.1:{PORT}"
SHOTS = os.path.join(ROOT, "results", "screens")
os.makedirs(SHOTS, exist_ok=True)


def feed(client, rid, key, steps, attacks, rng, noise=0.10, ops_at=None):
    s = 0
    log = []
    for t in range(steps):
        if t in attacks and s == 0:
            s = 1
        elif 0 < s < 5 and rng.random() < P_ADV[s] * 1.8:   # прискорена атака для демонстрації
            s += 1
        b = 0.08 * min(max((t - 200) / 400, 0), 1) * DRIFT_3D
        y = b + SIG_3D[s] + rng.normal(0, noise, 3)
        r = client.post(f"/api/robots/{rid}/telemetry", headers={"X-API-Key": key},
                        json=dict(net=float(y[0]), tel=float(y[1]), log=float(y[2]))).json()
        if r["alarm"] and s >= 1:
            log.append((t, s, r["stage"]))
            s = 0
        if ops_at and t in ops_at:
            for subj, res in ops_at[t]:
                client.post("/api/operations", json=dict(subject_id=subj, resource_id=res,
                                                         op_type="Завантаження нової версії"))
    return log


def main():
    db = os.path.join(ROOT, "results", "demo.sqlite")
    if os.path.exists(db):
        os.remove(db)
    env = dict(os.environ, ROBOTGUARD_DB=db, PYTHONPATH=ROOT)
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT),
                            "--log-level", "warning"], cwd=ROOT, env=env)
    try:
        for _ in range(50):
            try:
                httpx.get(URL + "/api/robots", timeout=0.5); break
            except Exception:
                time.sleep(0.2)
        c = httpx.Client(base_url=URL, timeout=5)
        rng = np.random.default_rng(7)
        key = "demo-key-kr16"

        def post(y, rid=1, k=key):
            return c.post(f"/api/robots/{rid}/telemetry", headers={"X-API-Key": k},
                          json=dict(net=float(y[0]), tel=float(y[1]), log=float(y[2]))).json()

        def normal(t):
            return 0.08 * min(max((t - 200) / 400, 0), 1) * DRIFT_3D + rng.normal(0, 0.10, 3)

        # робот №2 — нормальна робота
        feed(c, 2, "demo-key-m20", 400, attacks=set(), rng=rng)
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        chrome = "/usr/bin/google-chrome"
        br = (pw.chromium.launch(executable_path=chrome, args=["--no-sandbox"]) if os.path.exists(chrome)
              else pw.chromium.launch())  # потрібно один раз: python -m playwright install chromium
        pg = br.new_page(viewport=dict(width=1440, height=900), device_scale_factor=1.5)
        shot = lambda n: pg.screenshot(path=os.path.join(SHOTS, n), full_page=True)
        t = 0
        # 1) нормальна робота і легітимні запити на зміну
        for t in range(0, 250):
            post(normal(t))
            if t == 150:
                for subj, res in ((2, 2), (3, 6), (3, 2)):
                    c.post("/api/operations", json=dict(subject_id=subj, resource_id=res,
                                                        op_type="Завантаження нової версії"))
        # 2) перша атака: розвивається від S1 до тривоги
        s = 1; first_alarm = None
        while first_alarm is None and t < 600:
            t += 1
            if s < 4 and rng.random() < P_ADV[s] * 2:
                s += 1
            r = post(normal(t) + SIG_3D[s])
            if r["alarm"]:
                first_alarm = (t, s)
        for t in range(t + 1, t + 12):
            post(normal(t))
        # запит інженера під час відкритого інциденту — має бути відхилено
        c.post("/api/operations", json=dict(subject_id=2, resource_id=2,
                                            op_type="Завантаження нової версії"))
        inc1 = c.get("/api/incidents").json()[0]["id"]
        for t in range(t + 1, t + 40):
            post(normal(t))
        c.post(f"/api/incidents/{inc1}/decision",
               json=dict(decision="confirm", comment="Підтверджено інженером з безпеки"))
        pending = None
        for t in range(t + 1, 560):
            r = post(normal(t))
            if r["alarm"]:
                pending = (t + 6, r["incident_id"])
            if pending and t == pending[0]:              # оператор розглядає тривогу
                c.post(f"/api/incidents/{pending[1]}/decision",
                       json=dict(decision="dismiss",
                                 comment="Хибна тривога: зміна технологічного завдання"))
                pending = None
        c.post("/api/operations", json=dict(subject_id=2, resource_id=2,
                                            op_type="Завантаження нової версії"))
        c.post("/api/operations", json=dict(subject_id=4, resource_id=3,
                                            op_type="Редагування"))
        # 3) друга атака: знімок під час розвитку (до тривоги) і після виявлення
        pg.goto(URL + "/"); pg.wait_for_timeout(800)
        s = 1; snap = False; second = None
        while t < 900:
            t += 1
            if s < 4 and rng.random() < P_ADV[s] * 3:
                s += 1
            r = post(normal(t) + SIG_3D[s] * 0.8)
            if not snap and r["p_attack"] > 0.6 and not r["alarm"]:
                pg.evaluate("refresh()"); pg.wait_for_timeout(900)
                shot("s1a_monitor_attack.png"); snap = True
            if r["alarm"]:
                second = (t, s); break
        for t in range(t + 1, t + 25):
            post(normal(t))
        pg.evaluate("refresh()"); pg.wait_for_timeout(900)
        shot("s1b_monitor_alarm.png")
        print("тривоги:", first_alarm, second, "знімок до тривоги:", snap)

        pg.evaluate("show('incidents')"); pg.wait_for_timeout(600)
        pg.evaluate(f"openInc({c.get('/api/incidents').json()[0]['id']})"); pg.wait_for_timeout(600)
        shot("s2_incidents.png")
        pg.evaluate("show('operations')"); pg.wait_for_timeout(600)
        pg.select_option("#opSubj", "2"); pg.select_option("#opRes", "2")
        pg.click("#opForm button"); pg.wait_for_timeout(700)
        shot("s3_operations.png")
        pg.evaluate("show('resources')"); pg.wait_for_timeout(600); shot("s4_resources.png")
        pg.evaluate("show('settings')"); pg.wait_for_timeout(600); shot("s5_settings.png")
        pg.evaluate("show('audit')"); pg.wait_for_timeout(500)
        pg.click("#btnVerify"); pg.wait_for_timeout(800); shot("s6_audit.png")
        pg.goto(URL + "/docs"); pg.wait_for_timeout(2500)
        pg.screenshot(path=os.path.join(SHOTS, "s7_openapi.png"), full_page=False)
        # демонстрація виявлення підробки журналу
        import sqlite3
        con = sqlite3.connect(db)
        con.execute("UPDATE event SET y_net = y_net - 0.2 WHERE robot_id=1 AND step=300")
        con.commit(); con.close()
        print("перевірка після підробки:", c.get("/api/audit/verify?robot_id=1").json())
        pg.goto(URL + "/"); pg.wait_for_timeout(600)
        pg.evaluate("show('audit')"); pg.wait_for_timeout(500)
        pg.click("#btnVerify"); pg.wait_for_timeout(800); shot("s6b_audit_tampered.png")
        # кнопка «Запустити демо-атаку» (робот №2)
        pg.evaluate("show('monitor')")
        pg.select_option("#robotSel", "2"); pg.wait_for_timeout(800)
        c.post("/api/demo/attack", params=dict(robot_id=2, delay=0.05, seed=3))
        pg.evaluate("pollDemo()")
        while c.get("/api/demo/status").json()["running"]:
            time.sleep(0.3)
        pg.wait_for_timeout(2500)
        pg.screenshot(path=os.path.join(SHOTS, "s8_demo_attack.png"), full_page=False)
        br.close(); pw.stop()
    finally:
        srv.terminate(); srv.wait(5)


if __name__ == "__main__":
    main()
