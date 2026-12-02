"""
Прототип зі звіту з практики (robot_sim.py) без змін логіки.
Зберігається для відтворення результатів таблиці 5.2 звіту з практики.
"""
import numpy as np

STAGES = ["Норма", "Розвідка", "Проникнення", "Доступ до контролера",
          "Модифікація програми", "Вплив на робота"]
N = len(STAGES)
P_ADV = np.array([0.003, 0.020, 0.018, 0.015, 0.012, 0.0])
SIG = np.array([0.00, 0.15, 0.22, 0.30, 0.50, 0.80])
CRITICAL = 4


def run(seed, T=4000, noise=0.10, adaptive=True, kappa=0.75, h=6.0):
    rng = np.random.default_rng(seed)
    s = 0
    thr_static = 0.45
    level = 0.0
    lr, a = 0.05, 0.003
    mu, var = 0.0, noise ** 2
    S = 0.0
    fp = tn = 0
    campaigns, early, compromised, ttd = 0, 0, 0, []
    t_start, reached = None, False
    for t in range(T):
        base = 0.12 * min(max((t - T / 2) / 800, 0.0), 1.0)
        p = P_ADV[s] * (1.0 - 0.7 * level)
        if s < N - 1 and rng.random() < p:
            s += 1
            if s == 1:
                campaigns += 1; t_start = t
                reached = False
            if s == CRITICAL and not reached:
                reached = True; compromised += 1
        y = base + SIG[s] + rng.normal(0, noise)
        if adaptive:
            sd = np.sqrt(var)
            S = max(0.0, S + (y - mu - kappa * sd))
            alarm = bool(S > h * sd)
        else:
            alarm = bool(y > thr_static)
        if s == 0:
            fp += alarm; tn += (not alarm)
        elif alarm and t_start is not None:
            ttd.append(t - t_start); t_start = None
            if s < 3:
                early += 1
        if adaptive:
            if S < 2.0 * np.sqrt(var):
                mu += a * (y - mu); var += a * ((y - mu) ** 2 - var)
            level += lr * ((1.0 if alarm else 0.0) - level)
            if alarm:
                S = 0.0
        if alarm and s >= 1:
            s, t_start = 0, None
    return dict(fpr=fp / max(fp + tn, 1), campaigns=campaigns,
                early=early, compromised=compromised, ttd=ttd)


def mc(adaptive, noise, runs=30, **kw):
    c = e = k = 0; fpr = []; ttd = []
    for r in range(runs):
        o = run(1000 + r, noise=noise, adaptive=adaptive, **kw)
        c += o["campaigns"]; e += o["early"]; k += o["compromised"]
        fpr.append(o["fpr"]); ttd += o["ttd"]
    return dict(campaigns=c, early=round(e / c * 100, 1),
                compromised=round(k / c * 100, 1),
                fpr=round(float(np.mean(fpr)) * 100, 2),
                ttd=round(float(np.mean(ttd)), 1))
