"""
app.db — шар доступу до даних (DAO) інформаційної системи RobotGuard.

Схема відповідає логічній моделі бази даних (9 сутностей). Для прототипу
використано SQLite; DDL сумісний з PostgreSQL за винятком типу AUTOINCREMENT.
Журнал подій ведеться в режимі «лише додавання» з ланцюжком хешів SHA-256:
кожен запис містить хеш попереднього, тому будь-яка зміна історії виявляється.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS robot (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    model         TEXT NOT NULL,
    serial_no     TEXT NOT NULL UNIQUE,
    location      TEXT NOT NULL,
    controller_ip TEXT NOT NULL,
    api_key       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resource (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    robot_id   INTEGER NOT NULL REFERENCES robot(id),
    name       TEXT NOT NULL,
    integrity  INTEGER NOT NULL CHECK (integrity BETWEEN 0 AND 4),
    u_star     REAL NOT NULL CHECK (u_star > 0 AND u_star <= 1),
    value_kuah REAL NOT NULL CHECK (value_kuah >= 0),
    checksum   TEXT,
    UNIQUE (robot_id, name)
);
CREATE TABLE IF NOT EXISTS subject (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    role      TEXT NOT NULL,
    integrity INTEGER NOT NULL CHECK (integrity BETWEEN 0 AND 4)
);
CREATE TABLE IF NOT EXISTS operation (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id  INTEGER NOT NULL REFERENCES subject(id),
    resource_id INTEGER NOT NULL REFERENCES resource(id),
    op_type     TEXT NOT NULL,
    ts          TEXT NOT NULL,
    u_level     REAL NOT NULL,
    allowed     INTEGER NOT NULL,
    reason      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    robot_id  INTEGER NOT NULL REFERENCES robot(id),
    step      INTEGER NOT NULL,
    ts        TEXT NOT NULL,
    y_net     REAL NOT NULL,
    y_tel     REAL NOT NULL,
    y_log     REAL NOT NULL,
    score     REAL NOT NULL,
    u_level   REAL NOT NULL,
    p_attack  REAL NOT NULL,
    stage_est INTEGER NOT NULL,
    alarm     INTEGER NOT NULL,
    prev_hash TEXT NOT NULL,
    hash      TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS ix_event_robot_step ON event(robot_id, step);
CREATE TABLE IF NOT EXISTS incident (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    robot_id    INTEGER NOT NULL REFERENCES robot(id),
    opened_at   TEXT NOT NULL,
    step        INTEGER NOT NULL,
    stage_est   INTEGER NOT NULL,
    p_attack    REAL NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('open','confirmed','dismissed')),
    description TEXT NOT NULL,
    comment     TEXT
);
CREATE TABLE IF NOT EXISTS risk_assessment (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resource(id),
    step        INTEGER NOT NULL,
    ts          TEXT NOT NULL,
    risk_kuah   REAL NOT NULL,
    level       TEXT NOT NULL CHECK (level IN ('низький','середній','високий'))
);
CREATE TABLE IF NOT EXISTS defense_action (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incident(id),
    action      TEXT NOT NULL,
    u_level     REAL NOT NULL,
    ts          TEXT NOT NULL,
    result      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_params (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    kappa      REAL NOT NULL, h REAL NOT NULL, alpha REAL NOT NULL,
    eta        REAL NOT NULL, gamma REAL NOT NULL, theta REAL NOT NULL,
    updated_at TEXT NOT NULL
);
"""

GENESIS = "0" * 64


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def event_hash(prev: str, payload: dict) -> str:
    raw = prev + json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Database:
    def __init__(self, path: str = ":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.lock = threading.Lock()

    # ------------------------------------------------------------- загальне
    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def x(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    # ------------------------------------------------------------- довідники
    def seed(self, params: dict):
        if self.q("SELECT id FROM robot"):
            return
        rid = self.x("INSERT INTO robot(model, serial_no, location, controller_ip, api_key) "
                     "VALUES (?,?,?,?,?)", ("KUKA KR 16 R1610", "KR16-0423-1187",
                                           "Цех №2, дільниця зварювання", "10.20.4.11",
                                           "demo-key-kr16"))
        rid2 = self.x("INSERT INTO robot(model, serial_no, location, controller_ip, api_key) "
                      "VALUES (?,?,?,?,?)", ("FANUC M-20iD/25", "M20-2207-0331",
                                            "Цех №2, дільниця пакування", "10.20.4.12",
                                            "demo-key-m20"))
        for r in (rid, rid2):
            for name, lvl, us, val in (("Безпекові обмеження", 4, 0.15, 3000.0),
                                       ("Керуюча програма", 3, 0.30, 500.0),
                                       ("Параметри калібрування", 3, 0.30, 300.0),
                                       ("Облікові записи", 4, 0.30, 100.0),
                                       ("Журнали подій", 4, 0.30, 50.0),
                                       ("Режим роботи", 2, 0.60, 20.0)):
                self.x("INSERT INTO resource(robot_id,name,integrity,u_star,value_kuah,checksum) "
                       "VALUES (?,?,?,?,?,?)",
                       (r, name, lvl, us, val, hashlib.sha256(f"{r}{name}".encode()).hexdigest()[:16]))
        for fn, role, lvl in (("Ткаченко Олег Петрович", "Інженер з безпеки", 4),
                              ("Бондар Ірина Сергіївна", "Інженер-програміст", 3),
                              ("Савчук Андрій Ігорович", "Оператор", 2),
                              ("Сервісна служба постачальника", "Сервісний інженер", 1)):
            self.x("INSERT INTO subject(full_name, role, integrity) VALUES (?,?,?)", (fn, role, lvl))
        self.x("INSERT INTO model_params(id,kappa,h,alpha,eta,gamma,theta,updated_at) "
               "VALUES (1,?,?,?,?,?,?,?)", (params["kappa"], params["h"], params["alpha"],
                                            params["eta"], params["gamma"], params["theta"], now()))

    # ------------------------------------------------------------- журнал
    def last_hash(self, robot_id: int) -> str:
        r = self.q("SELECT hash FROM event WHERE robot_id=? ORDER BY id DESC LIMIT 1", (robot_id,))
        return r[0]["hash"] if r else GENESIS

    def append_event(self, robot_id: int, step: int, y, score, u, p_attack, stage, alarm) -> str:
        payload = dict(robot_id=robot_id, step=step, y=[round(float(v), 6) for v in y],
                       score=round(float(score), 6), u=round(float(u), 6),
                       p_attack=round(float(p_attack), 6), stage=int(stage), alarm=int(alarm))
        prev = self.last_hash(robot_id)
        h = event_hash(prev, payload)
        self.x("INSERT INTO event(robot_id,step,ts,y_net,y_tel,y_log,score,u_level,p_attack,"
               "stage_est,alarm,prev_hash,hash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (robot_id, step, now(), *payload["y"], payload["score"], payload["u"],
                payload["p_attack"], payload["stage"], payload["alarm"], prev, h))
        return h

    def verify_chain(self, robot_id: int) -> dict:
        rows = self.q("SELECT * FROM event WHERE robot_id=? ORDER BY id", (robot_id,))
        prev = GENESIS
        for r in rows:
            payload = dict(robot_id=r["robot_id"], step=r["step"],
                           y=[r["y_net"], r["y_tel"], r["y_log"]], score=r["score"],
                           u=r["u_level"], p_attack=r["p_attack"], stage=r["stage_est"],
                           alarm=r["alarm"])
            if r["prev_hash"] != prev or event_hash(prev, payload) != r["hash"]:
                return dict(ok=False, checked=len(rows), broken_at_step=r["step"])
            prev = r["hash"]
        return dict(ok=True, checked=len(rows), broken_at_step=None)
