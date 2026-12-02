"""
robotguard.model — розширена математична модель адаптивного захисту
критичних ресурсів промислового робота.

Реалізовано формули (3.1)–(3.9) звіту з практики та їх розширення:
  * багатоканальна модель спостережень (мережа, телеметрія, журнали);
  * адаптивний CUSUM для одного і кількох каналів (MCUSUM);
  * байєсівський фільтр стадій атаки (прихована марковська модель) та
    оцінка ризику кожного критичного ресурсу за формулою (3.8);
  * політика контролю змін критичних ресурсів за формулою (3.9);
  * моделі нападника: стандартний, обережний, інсайдер, «отруйник» профілю.

Автор: Чопик М. С., 2026
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# ---------------------------------------------------------------------------
# Параметри моделі атаки
# ---------------------------------------------------------------------------
STAGES = ["S0 Норма", "S1 Розвідка", "S2 Проникнення", "S3 Доступ до контролера",
          "S4 Модифікація програми", "S5 Вплив на робота"]
N_STAGES = 6
CRITICAL = 4                     # стадія компрометації керуючої програми
P_ADV = np.array([0.003, 0.020, 0.018, 0.015, 0.012, 0.0])

# Сліди атаки δ(a) у спостереженнях (рядок — стадія, стовпець — канал)
SIG_1D = np.array([[0.00], [0.15], [0.22], [0.30], [0.50], [0.80]])
CHANNELS_3D = ("Мережа", "Телеметрія", "Журнали")
SIG_3D = np.array([
    [0.00, 0.00, 0.00],          # S0 норма
    [0.18, 0.00, 0.04],          # S1 сканування мережі
    [0.22, 0.02, 0.12],          # S2 проникнення: трафік і невдалі входи
    [0.12, 0.05, 0.28],          # S3 сеанси на контролері, зміна конфігурації
    [0.06, 0.40, 0.25],          # S4 змінена програма: відхилення траєкторії
    [0.05, 0.85, 0.30],          # S5 фізичний вплив
])
# Розподіл дрейфу нормального режиму між каналами (нагрівання, знос — телеметрія)
DRIFT_1D = np.array([1.0])
DRIFT_3D = np.array([0.3, 1.0, 0.0])

# ---------------------------------------------------------------------------
# Критичні ресурси, наслідки I_jk (частка максимального збитку) та вартість
# ---------------------------------------------------------------------------
RESOURCES = ["Керуюча програма", "Параметри калібрування", "Безпекові обмеження",
             "Облікові записи", "Журнали подій"]
IMPACT = np.array([
    # S0   S1    S2    S3    S4    S5
    [0.0, 0.00, 0.10, 0.40, 1.00, 1.00],   # керуюча програма
    [0.0, 0.00, 0.05, 0.30, 0.80, 1.00],   # параметри калібрування
    [0.0, 0.00, 0.05, 0.40, 0.90, 1.00],   # безпекові обмеження
    [0.0, 0.10, 0.50, 0.80, 0.80, 0.80],   # облікові записи
    [0.0, 0.05, 0.20, 0.60, 0.70, 0.70],   # журнали подій
])
VALUE_KUAH = np.array([500.0, 300.0, 3000.0, 100.0, 50.0])   # тис. грн


@dataclass
class Params:
    noise: float = 0.10          # σ — СКВ шуму спостережень
    drift: float = 0.12          # амплітуда дрейфу норми b(t)
    gamma: float = 0.7           # ефективність захисних заходів γ
    kappa: float = 0.75          # чутливість CUSUM κ
    h: float = 6.0               # поріг CUSUM h
    alpha: float = 0.003         # швидкість оновлення профілю α
    eta: float = 0.05            # швидкість адаптації політики η
    thr_static: float = 0.45     # поріг статичного детектора
    theta: float = 0.95          # поріг байєсівського детектора
    hold: int = 60               # τ — тривалість режиму активного інциденту, кроків
    T: int = 4000                # тривалість прогону, кроків


def drift_value(t: int, T: int, amp: float) -> float:
    """b(t): плавне зростання норми у другій половині прогону."""
    return amp * min(max((t - T / 2) / 800, 0.0), 1.0)


def p_advance(stage: int, u: float, gamma: float) -> float:
    """Формула (3.1): p_k(u) = p_k⁰ · (1 − γ·u)."""
    return P_ADV[stage] * (1.0 - gamma * u)


# ---------------------------------------------------------------------------
# Детектори
# ---------------------------------------------------------------------------
class StaticDetector:
    """Базова модель: тривога, якщо будь-який канал перевищує фіксований поріг."""
    name = "Статичний поріг"

    def __init__(self, dim: int, p: Params):
        self.thr = p.thr_static

    def step(self, y: np.ndarray) -> tuple[bool, float]:
        score = float(np.max(y))
        return score > self.thr, score

    def after(self, y, alarm):
        pass


class AdaptiveCusum:
    """Формули (3.3)–(3.6): CUSUM з адаптивним профілем норми.

    Для d > 1 каналів статистика рахується окремо для кожного каналу,
    тривога — якщо хоча б один канал перевищив поріг (MCUSUM).
    guard=False вимикає захист профілю від «отруєння» (для порівняння).
    drift_limit задає монітор дрейфу профілю: тривога, якщо оцінка норми
    відійшла від еталонної більше ніж на drift_limit (по каналу).
    """
    name = "Адаптивний CUSUM"

    def __init__(self, dim: int, p: Params, guard: bool = True,
                 drift_limit: np.ndarray | None = None):
        self.p = p
        self.mu = np.zeros(dim)
        self.var = np.full(dim, p.noise ** 2)
        self.S = np.zeros(dim)
        self.guard = guard
        self.mu_ref = np.zeros(dim)
        self.drift_limit = drift_limit

    def step(self, y: np.ndarray) -> tuple[bool, float]:
        sd = np.sqrt(self.var)
        self.S = np.maximum(0.0, self.S + (y - self.mu - self.p.kappa * sd))
        ratio = self.S / sd
        alarm = bool(np.any(ratio > self.p.h))
        if self.drift_limit is not None:
            alarm = alarm or bool(np.any(np.abs(self.mu - self.mu_ref) > self.drift_limit))
        return alarm, float(np.max(ratio))

    def after(self, y: np.ndarray, alarm: bool):
        sd = np.sqrt(self.var)
        upd = (self.S < 2.0 * sd) if self.guard else np.ones_like(self.S, bool)
        a = self.p.alpha
        self.mu = np.where(upd, self.mu + a * (y - self.mu), self.mu)
        self.var = np.where(upd, self.var + a * ((y - self.mu) ** 2 - self.var), self.var)
        if alarm:
            self.S[:] = 0.0
            if self.drift_limit is not None:      # повернути лише «отруєні» канали
                bad = np.abs(self.mu - self.mu_ref) > self.drift_limit
                self.mu = np.where(bad, self.mu_ref, self.mu)


class StageFilter:
    """Байєсівська оцінка стадії атаки (прихована марковська модель).

    Прямий алгоритм: π_t(k) ∝ N(y_t | μ̂ + δ_k, σ̂²) · Σ_j π_{t−1}(j) · A_jk(u),
    де A(u) — матриця переходів марковського ланцюга з формули (3.1).
    Дає апостеріорні ймовірності стадій, потрібні для ризику (3.8).
    """
    name = "Байєсівський фільтр"

    def __init__(self, sig: np.ndarray, p: Params):
        self.sig = sig
        self.p = p
        dim = sig.shape[1]
        self.mu = np.zeros(dim)
        self.var = np.full(dim, p.noise ** 2)
        self.post = np.eye(N_STAGES)[0]
        self.u = 0.0

    def transition(self, u: float) -> np.ndarray:
        A = np.zeros((N_STAGES, N_STAGES))
        for k in range(N_STAGES):
            pk = p_advance(k, u, self.p.gamma)
            A[k, k] = 1.0 - pk
            if k + 1 < N_STAGES:
                A[k, k + 1] = pk
        return A

    def step(self, y: np.ndarray) -> tuple[bool, float]:
        prior = self.post @ self.transition(self.u)
        z = (y[None, :] - self.mu[None, :] - self.sig) / np.sqrt(self.var)[None, :]
        loglik = -0.5 * np.sum(z ** 2, axis=1)
        w = prior * np.exp(loglik - loglik.max())
        self.post = np.maximum(w / w.sum(), 1e-12)
        self.post /= self.post.sum()
        score = 1.0 - self.post[0]
        return bool(score > self.p.theta), float(score)

    def after(self, y: np.ndarray, alarm: bool):
        a = self.p.alpha * self.post[0]         # м'яке оновлення профілю,
        self.mu += a * (y - self.mu)             # зважене ймовірністю норми
        self.var += a * ((y - self.mu) ** 2 - self.var)
        if alarm:
            self.post = np.eye(N_STAGES)[0]

    def risk(self) -> np.ndarray:
        """Формула (3.8): R_j = Σ_k P(a=k | y) · I_jk · V_j, тис. грн."""
        return (IMPACT @ self.post) * VALUE_KUAH


class FusionDetector:
    """Комбіноване правило: тривога, якщо спрацював адаптивний CUSUM
    (не залежить від моделі сліду атаки) АБО байєсівський фільтр
    (найчутливіший за відомої моделі сліду)."""
    name = "Комбіноване правило"

    def __init__(self, sig: np.ndarray, p: Params):
        self.cus = AdaptiveCusum(sig.shape[1], p)
        self.flt = StageFilter(sig, p)

    def step(self, y: np.ndarray) -> tuple[bool, float]:
        a1, s1 = self.cus.step(y)
        a2, _ = self.flt.step(y)
        return a1 or a2, s1

    def after(self, y: np.ndarray, alarm: bool):
        self.cus.after(y, alarm)
        self.flt.after(y, alarm)


# ---------------------------------------------------------------------------
# Політика контролю змін критичних ресурсів (3.9)
# ---------------------------------------------------------------------------
SUBJECT_LEVEL = {"Інженер з безпеки": 4, "Інженер-програміст": 3, "Оператор": 2,
                 "Сервісний інженер": 1, "Невідомий": 0}
# Ресурс: (рівень цілісності i(o), граничний рівень адаптації u*(o))
RESOURCE_POLICY = {"Безпекові обмеження": (4, 0.15),
                   "Керуюча програма": (3, 0.30),
                   "Параметри калібрування": (3, 0.30),
                   "Режим роботи": (2, 0.60)}


def check_modify(subject_level: int, resource: str, u: float,
                 mode: str = "biba+u") -> tuple[bool, str]:
    """Формула (3.9): modify(s, o) ⇒ i(s) ≥ i(o) ∧ u(t) < u*(o)."""
    level, u_star = RESOURCE_POLICY[resource]
    if mode == "none":
        return True, "контроль вимкнено"
    if subject_level < level:
        return False, f"рівень суб'єкта {subject_level} < рівня ресурсу {level}"
    if mode == "biba+u" and u >= u_star:
        return False, f"підвищена загроза: u = {u:.2f} ≥ u* = {u_star:.2f}"
    return True, "дозволено"


# ---------------------------------------------------------------------------
# Моделі нападника
# ---------------------------------------------------------------------------
@dataclass
class Attacker:
    """kind: standard — стандартний (3.1);
             cautious — обережний: побачивши реакцію захисту (u > 0,1), удвічі
                         зменшує свій слід і сповільнюється;
             insider  — інсайдер: починає одразу зі стадії S3 (вкрадені облікові дані);
             poison   — «отруйник»: на стадії S1 повільно нарощує слід, щоб
                         захисник звик до нього, і лише потім просувається далі.
    """
    kind: str = "standard"
    ramp: int = 3000             # тривалість нарощування для poison

    def signature_scale(self, u: float, t_in_campaign: int) -> float:
        if self.kind == "cautious" and u > 0.1:
            return 0.5
        if self.kind == "poison":
            return min(1.0, t_in_campaign / self.ramp)
        return 1.0

    def speed_scale(self, u: float, stage: int, t_in_campaign: int) -> float:
        if self.kind == "cautious" and u > 0.1:
            return 0.5
        if self.kind == "poison" and stage >= 1 and t_in_campaign < self.ramp:
            return 0.0           # чекає, доки норма «звикне»
        return 1.0


# ---------------------------------------------------------------------------
# Імітація із замкненим контуром «нападник — захисник»
# ---------------------------------------------------------------------------
@dataclass
class RunResult:
    campaigns: int = 0
    early: int = 0
    compromised: int = 0
    ttd: list = field(default_factory=list)
    fp: int = 0
    tn: int = 0
    mal_requests: int = 0
    mal_success: int = 0
    legit_requests: int = 0
    legit_blocked: int = 0
    history: dict | None = None


def simulate(seed: int, p: Params, scenario: str = "1d", detector: str = "cusum",
             attacker: Attacker | None = None, policy: str | None = None,
             guard: bool = True, drift_limit=None, record: bool = False) -> RunResult:
    """Один прогін тривалістю p.T кроків.

    scenario: "1d" — один інтегральний індикатор (як у звіті з практики);
              "3d" — три канали спостережень.
    detector: "static" | "cusum" | "bayes" | "fusion".
    policy:   None — без запитів на зміну; "none" | "biba" | "biba+u" — режим (3.9).
    """
    rng = np.random.default_rng(seed)
    att = attacker or Attacker()
    sig = SIG_1D if scenario == "1d" else SIG_3D
    drift_vec = DRIFT_1D if scenario == "1d" else DRIFT_3D
    dim = sig.shape[1]
    if detector == "static":
        det = StaticDetector(dim, p)
    elif detector == "cusum":
        det = AdaptiveCusum(dim, p, guard=guard, drift_limit=drift_limit)
    elif detector == "bayes":
        det = StageFilter(sig, p)
    elif detector == "fusion":
        det = FusionDetector(sig, p)
    else:
        raise ValueError(detector)
    adaptive = detector != "static"
    flt = StageFilter(sig, p) if record else None

    res = RunResult()
    s, u = 0, 0.0
    last_alarm = -10 ** 9
    t_start, reached, t_camp = None, False, 0
    creds = 0
    H = {k: [] for k in ("stage", "y", "score", "u", "alarm", "risk", "post")} if record else None

    for t in range(p.T):
        # --- хід нападника: формула (3.1) з поправками його тактики ---
        pk = p_advance(s, u, p.gamma) * att.speed_scale(u, s, t_camp)
        if s < N_STAGES - 1 and rng.random() < pk:
            s += 1
            if s == 1:
                res.campaigns += 1; t_start = t; reached = False; t_camp = 0
                if att.kind == "insider":
                    s = 3
                if policy is not None:                       # вкрадені облікові дані
                    creds = int(rng.choice([0, 2, 3], p=[0.1, 0.5, 0.4]))
            if s >= CRITICAL and not reached:
                reached = True; res.compromised += 1
        if s >= 1:
            t_camp += 1

        # --- спостереження (3.2) ---
        b = drift_value(t, p.T, p.drift) * drift_vec
        y = b + sig[s] * att.signature_scale(u, t_camp) + rng.normal(0, p.noise, size=dim)

        # --- виявлення ---
        alarm, score = det.step(y)
        if s == 0:
            res.fp += alarm; res.tn += (not alarm)
        elif alarm and t_start is not None:
            res.ttd.append(t - t_start); t_start = None
            if s < 3:
                res.early += 1

        # --- адаптація (3.5)–(3.7) ---
        det.after(y, alarm)
        if alarm:
            last_alarm = t
        # z(t) — індикатор активного інциденту: 1 протягом τ кроків після тривоги
        z = 1.0 if (alarm or t - last_alarm < p.hold) else 0.0
        if adaptive:
            u += p.eta * (z - u)
            if isinstance(det, StageFilter):
                det.u = u
            elif isinstance(det, FusionDetector):
                det.flt.u = u

        # --- запити на зміну критичних ресурсів (3.9) ---
        if policy is not None:
            if rng.random() < 1 / 150:                       # легітимний запит
                subj, res_name = [("Інженер-програміст", "Керуюча програма"),
                                  ("Інженер-програміст", "Параметри калібрування"),
                                  ("Оператор", "Режим роботи"),
                                  ("Інженер з безпеки", "Безпекові обмеження")][
                    rng.choice(4, p=[0.45, 0.2, 0.3, 0.05])]
                ok, _ = check_modify(SUBJECT_LEVEL[subj], res_name, u, policy)
                res.legit_requests += 1; res.legit_blocked += (not ok)
            if s >= 3 and rng.random() < 0.05:                # спроба нападника
                target = "Керуюча програма" if rng.random() < 0.8 else "Безпекові обмеження"
                ok, _ = check_modify(creds, target, u, policy)
                res.mal_requests += 1; res.mal_success += ok
                if ok and not reached:           # змінено програму — ресурс скомпрометовано
                    reached = True; res.compromised += 1

        if record:
            flt.u = u
            flt.step(y); flt.after(y, False)
            H["stage"].append(s); H["y"].append(y.copy()); H["score"].append(score)
            H["u"].append(u); H["alarm"].append(alarm)
            H["risk"].append(flt.risk()); H["post"].append(flt.post.copy())

        # --- реагування: ізоляція сегмента, сеанс нападника розірвано ---
        if alarm and s >= 1:
            s, t_start = 0, None
            if record:
                flt.post = np.eye(N_STAGES)[0]

    if record:
        res.history = {k: np.array(v) for k, v in H.items()}
    return res


def monte_carlo(runs: int = 30, seed0: int = 1000, **kw) -> dict:
    """Метод Монте-Карло: runs незалежних прогонів, зведені показники."""
    agg = RunResult()
    per_run = []
    for r in range(runs):
        o = simulate(seed0 + r, **kw)
        for f in ("campaigns", "early", "compromised", "fp", "tn", "mal_requests",
                  "mal_success", "legit_requests", "legit_blocked"):
            setattr(agg, f, getattr(agg, f) + getattr(o, f))
        agg.ttd += o.ttd
        per_run.append(o)
    c = max(agg.campaigns, 1)
    return dict(
        campaigns=agg.campaigns,
        early=100 * agg.early / c,
        compromised=100 * agg.compromised / c,
        n_compromised=agg.compromised,
        fpr=100 * agg.fp / max(agg.fp + agg.tn, 1),
        ttd=float(np.mean(agg.ttd)) if agg.ttd else float("nan"),
        ttd_all=list(agg.ttd),
        mal_requests=agg.mal_requests, mal_success=agg.mal_success,
        legit_requests=agg.legit_requests, legit_blocked=agg.legit_blocked,
        per_run_early=[100 * o.early / max(o.campaigns, 1) for o in per_run],
        per_run_comp=[o.compromised for o in per_run],
        per_run_camp=[o.campaigns for o in per_run],
    )
