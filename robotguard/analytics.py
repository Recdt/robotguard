"""
robotguard.analytics — аналітичні розрахунки на марковському ланцюгу атаки.

1. Час до компрометації: ланцюг S1→S2→S3→S4 з поглинанням у S4; на кожній
   стадії кількість кроків має геометричний розподіл з параметром p_k(u),
   тому M[T] = Σ 1/p_k,  D[T] = Σ (1 − p_k)/p_k².
2. Імовірність компрометації для детектора з імовірністю тривоги d_k на кроці
   у стадії k (детектор без пам'яті, наприклад статичний поріг):
   f_k = p_k·g_{k+1} / (1 − (1 − p_k)(1 − d_k)),  g_j = (1 − d_j)·f_j,  g_4 = 1,
   P_comp = (1 − d_1)·f_1.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import norm

from .model import P_ADV, SIG_1D, CRITICAL, p_advance


def time_to_compromise(u: float = 0.0, gamma: float = 0.7) -> dict:
    p = np.array([p_advance(k, u, gamma) for k in range(1, CRITICAL)])
    mean = float(np.sum(1 / p))
    var = float(np.sum((1 - p) / p ** 2))
    per_stage = (1 / p).tolist()
    return dict(mean=mean, std=float(np.sqrt(var)), per_stage=per_stage)


def static_detection_prob(stage: int, noise: float, thr: float = 0.45,
                          baseline: float = 0.0) -> float:
    """d_k = P(δ_k + b + ν > thr) для одновимірного індикатора."""
    return float(1 - norm.cdf((thr - baseline - SIG_1D[stage, 0]) / noise))


def compromise_prob(d: dict, u: float = 0.0, gamma: float = 0.7) -> float:
    """Імовірність дійти до S4 до першої тривоги (за формулами з опису модуля)."""
    f = {}
    g = {CRITICAL: 1.0}
    for k in range(CRITICAL - 1, 0, -1):
        pk = p_advance(k, u, gamma)
        f[k] = pk * g[k + 1] / (1 - (1 - pk) * (1 - d[k]))
        g[k] = (1 - d[k]) * f[k]
    return (1 - d[1]) * f[1]


def static_compromise_prob(noise: float, thr: float = 0.45) -> float:
    d = {k: static_detection_prob(k, noise, thr) for k in range(1, CRITICAL)}
    return compromise_prob(d)


def early_detection_prob(d: dict, gamma: float = 0.7) -> float:
    """Імовірність тривоги на стадіях S1–S2 (до доступу до контролера)."""
    # P(тривога до S3) = 1 − P(дійти до S3 без тривоги)
    g3 = 1.0
    f2 = p_advance(2, 0, gamma) * g3 / (1 - (1 - p_advance(2, 0, gamma)) * (1 - d[2]))
    g2 = (1 - d[2]) * f2
    f1 = p_advance(1, 0, gamma) * g2 / (1 - (1 - p_advance(1, 0, gamma)) * (1 - d[1]))
    return 1 - (1 - d[1]) * f1
