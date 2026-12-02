"""
app.engine — підсистема аналізу: виявлення атак, оцінка стадії та ризику,
адаптація рівня захисту і контроль змін критичних ресурсів (формули 3.1–3.9).
Один екземпляр RobotGuard обслуговує один робот.
"""
from __future__ import annotations

import numpy as np

from robotguard.model import (AdaptiveCusum, StageFilter, Params, SIG_3D, IMPACT,
                              RESOURCES)

# відповідність ресурсів БД рядкам матриці наслідків I_jk
IMPACT_ROW = {name: i for i, name in enumerate(RESOURCES)}
IMPACT_ROW["Режим роботи"] = 0          # як для керуючої програми


def risk_level(r: float, value: float) -> str:
    share = r / value if value else 0.0
    return "високий" if share >= 0.3 else "середній" if share >= 0.05 else "низький"


class RobotGuard:
    def __init__(self, p: Params):
        self.p = p
        self.det = AdaptiveCusum(3, p)
        self.flt = StageFilter(SIG_3D, p)
        self.u = 0.0
        self.step_no = 0
        self.open_incident: int | None = None

    def process(self, y: np.ndarray, incident_open: bool = False) -> dict:
        """Один крок контуру «спостереження — виявлення — адаптація».

        incident_open — чи є відкритий інцидент (z(t) = 1, доки оператор
        не прийме рішення щодо нього)."""
        self.flt.u = self.u
        a_cusum, score = self.det.step(y)
        a_bayes, p_attack = self.flt.step(y)
        alarm = bool(a_cusum or a_bayes)            # комбіноване правило
        stage = int(np.argmax(self.flt.post))
        post = self.flt.post.copy()
        self.det.after(y, alarm)
        self.flt.after(y, False)
        out_src = "CUSUM" if a_cusum else ("байєсівський фільтр" if a_bayes else "")
        z = 1.0 if (alarm or incident_open) else 0.0
        self.u += self.p.eta * (z - self.u)
        out = dict(step=self.step_no, alarm=alarm, score=score, u=self.u,
                   p_attack=p_attack, stage=stage, post=post, source=out_src)
        if alarm:                           # реагування: сеанс розірвано,
            self.flt.post = np.eye(6)[0]    # оцінка стадії повертається до S0
        self.step_no += 1
        return out

    def resource_risk(self, post: np.ndarray, name: str, value: float) -> float:
        """Формула (3.8): R_j = Σ_k P(a = k | y) · I_jk · V_j."""
        return float(IMPACT[IMPACT_ROW[name]] @ post * value)


def check_modify(subject_level: int, resource_level: int, u_star: float,
                 u: float) -> tuple[bool, str]:
    """Формула (3.9): modify(s, o) ⇒ i(s) ≥ i(o) ∧ u(t) < u*(o)."""
    if subject_level < resource_level:
        return False, (f"Відмовлено: рівень цілісності суб'єкта ({subject_level}) "
                       f"нижчий за рівень ресурсу ({resource_level})")
    if u >= u_star:
        return False, (f"Відмовлено: режим підвищеної загрози, u = {u:.2f} ≥ "
                       f"u* = {u_star:.2f}")
    return True, "Дозволено: умови моделі цілісності та рівня загрози виконано"
