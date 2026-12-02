"""Модульні тести математичної моделі (robotguard.model, robotguard.analytics)."""
import numpy as np
import pytest

from robotguard import analytics
from robotguard.model import (AdaptiveCusum, Attacker, IMPACT, P_ADV, Params,
                              SIG_1D, SIG_3D, StageFilter, StaticDetector,
                              VALUE_KUAH, check_modify, monte_carlo, p_advance,
                              simulate, drift_value)


def test_tc01_p_advance_formula_3_1():
    """TC-01 (FR5): p_k(u) = p_k0 · (1 − γu)."""
    assert p_advance(1, 0.0, 0.7) == pytest.approx(P_ADV[1])
    assert p_advance(1, 1.0, 0.7) == pytest.approx(P_ADV[1] * 0.3)
    assert p_advance(5, 0.5, 0.7) == 0.0


def test_tc02_drift_profile():
    """TC-02: дрейф норми b(t) зростає плавно від 0 до заданої амплітуди."""
    assert drift_value(0, 4000, 0.12) == 0
    assert drift_value(2400, 4000, 0.12) == pytest.approx(0.06)
    assert drift_value(3999, 4000, 0.12) == pytest.approx(0.12)


def test_tc03_cusum_detects_small_shift():
    """TC-03 (FR2): CUSUM виявляє зсув 1,5σ, якого не помічає поріг 0,45."""
    p = Params()
    rng = np.random.default_rng(1)
    cus, st = AdaptiveCusum(1, p), StaticDetector(1, p)
    for _ in range(500):                       # навчання профілю
        y = rng.normal(0, 0.1, 1); a, _ = cus.step(y); cus.after(y, a)
    hits_c = hits_s = 0
    for _ in range(40):
        y = 0.15 + rng.normal(0, 0.1, 1)
        a, _ = cus.step(y); cus.after(y, a); hits_c += a
        hits_s += st.step(y)[0]
    assert hits_c >= 1 and hits_s == 0


def test_tc04_cusum_false_alarm_rate_low():
    """TC-04 (NFR3): частка хибних тривог CUSUM на стаціонарному шумі < 0,5 %."""
    p = Params()
    rng = np.random.default_rng(2)
    cus = AdaptiveCusum(1, p); alarms = 0
    for _ in range(20000):
        y = rng.normal(0, 0.1, 1); a, _ = cus.step(y); cus.after(y, a); alarms += a
    assert alarms / 20000 < 0.005


def test_tc05_profile_guard_freezes_update():
    """TC-05 (FR2): профіль норми не оновлюється при накопиченій підозрі."""
    p = Params()
    cus = AdaptiveCusum(1, p)
    cus.S[:] = 0.5                             # S > 2σ
    mu0 = cus.mu.copy()
    cus.after(np.array([1.0]), False)
    assert np.allclose(cus.mu, mu0)
    unguarded = AdaptiveCusum(1, p, guard=False); unguarded.S[:] = 0.5
    unguarded.after(np.array([1.0]), False)
    assert unguarded.mu[0] > 0


def test_tc06_stage_filter_posterior_is_distribution():
    """TC-06 (FR3): апостеріорний розподіл стадій — коректний розподіл імовірностей."""
    f = StageFilter(SIG_3D, Params())
    rng = np.random.default_rng(3)
    for _ in range(100):
        f.step(rng.normal(0, 0.1, 3))
        assert f.post.sum() == pytest.approx(1.0)
        assert (f.post >= 0).all()


def test_tc07_stage_filter_tracks_attack():
    """TC-07 (FR3): за сліду стадії S3 фільтр оцінює атаку з імовірністю > 0,9."""
    f = StageFilter(SIG_3D, Params())
    rng = np.random.default_rng(4)
    for _ in range(300):
        y = rng.normal(0, 0.1, 3); f.step(y); f.after(y, False)
    for _ in range(30):
        y = SIG_3D[3] + rng.normal(0, 0.1, 3); f.step(y); f.after(y, False)
    assert 1 - f.post[0] > 0.9
    assert int(np.argmax(f.post)) in (2, 3, 4)


def test_tc08_risk_formula_3_8():
    """TC-08 (FR4): R_j = Σ_k P(k)·I_jk·V_j; у нормі ризик нульовий."""
    f = StageFilter(SIG_1D, Params())
    assert np.allclose(f.risk(), 0)
    f.post = np.eye(6)[4]
    assert np.allclose(f.risk(), IMPACT[:, 4] * VALUE_KUAH)


@pytest.mark.parametrize("level,u,mode,expected", [
    (3, 0.0, "biba+u", True),     # інженер, загрози немає
    (2, 0.0, "biba+u", False),    # оператор — рівень нижчий
    (3, 0.5, "biba+u", False),    # інженер, але u ≥ u*
    (3, 0.5, "biba", True),       # лише Біба — загрозу не враховано
    (0, 0.9, "none", True),       # контроль вимкнено
])
def test_tc09_check_modify_formula_3_9(level, u, mode, expected):
    """TC-09 (FR6): правило (3.9) для керуючої програми (i(o) = 3, u* = 0,3)."""
    assert check_modify(level, "Керуюча програма", u, mode)[0] is expected


def test_tc10_analytic_time_to_compromise():
    """TC-10: M[T] = Σ 1/p_k = 172,2 кроку без захисту, 574,1 — при u = 1."""
    assert analytics.time_to_compromise(0)["mean"] == pytest.approx(172.22, abs=0.01)
    assert analytics.time_to_compromise(1)["mean"] == pytest.approx(574.07, abs=0.01)


def test_tc11_analytic_matches_simulation():
    """TC-11: аналітична P(компрометації) статичного детектора узгоджується з імітацією."""
    pa = analytics.static_compromise_prob(0.10) * 100
    m = monte_carlo(runs=12, p=Params(noise=0.10, drift=0.0, T=20000, hold=0),
                    scenario="1d", detector="static")
    assert abs(m["compromised"] - pa) < 4.0


def test_tc12_simulation_reproducible():
    """TC-12: імітація відтворювана при однаковому зерні генератора."""
    a = simulate(7, Params(T=1000), "3d", "cusum")
    b = simulate(7, Params(T=1000), "3d", "cusum")
    assert (a.campaigns, a.early, a.fp) == (b.campaigns, b.early, b.fp)


def test_tc13_reproduces_practice_results():
    """TC-13: за τ = 0 нова модель дає ті самі результати, що прототип з практики."""
    from robotguard import legacy
    m = monte_carlo(runs=5, p=Params(noise=0.10, hold=0), scenario="1d", detector="cusum")
    l = legacy.mc(True, 0.10, runs=5)
    assert m["campaigns"] == l["campaigns"]
    assert round(m["early"], 1) == l["early"]


def test_tc14_attacker_models():
    """TC-14: обережний нападник зменшує слід, «отруйник» чекає на стадії S1."""
    a = Attacker("cautious")
    assert a.signature_scale(0.5, 10) == 0.5 and a.signature_scale(0.0, 10) == 1.0
    b = Attacker("poison", ramp=100)
    assert b.signature_scale(0.0, 50) == 0.5
    assert b.speed_scale(0.0, 1, 50) == 0.0 and b.speed_scale(0.0, 1, 150) == 1.0


def test_tc38_fusion_detector():
    """TC-38 (FR2): комбіноване правило спрацьовує, якщо спрацював будь-який детектор."""
    from robotguard.model import FusionDetector
    f = FusionDetector(SIG_3D, Params(theta=0.999))
    rng = np.random.default_rng(6)
    for _ in range(300):
        y = rng.normal(0, 0.1, 3); a, _ = f.step(y); f.after(y, a)
    hit = False
    for _ in range(30):
        y = SIG_3D[3] + rng.normal(0, 0.1, 3); a, _ = f.step(y); f.after(y, a); hit |= a
    assert hit
    r = simulate(11, Params(T=1500), "3d", "fusion")
    assert r.campaigns >= 0 and r.fp + r.tn > 0
