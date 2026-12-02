"""
robotguard.openloop — оцінювання детекторів на розімкнених епізодах атаки.

Кожен епізод: L0 кроків нормальної роботи (з дрейфом норми), потім атака,
що розвивається за марковським ланцюгом без протидії (u = 0) до стадії S4.
Усі детектори обробляють ті самі епізоди, тому їх можна чесно порівняти
за однакової частоти хибних тривог (операційні характеристики).
Обчислення векторизовані за епізодами.
"""
from __future__ import annotations

import numpy as np

from .model import (P_ADV, SIG_1D, SIG_3D, DRIFT_1D, DRIFT_3D, N_STAGES,
                    CRITICAL, Params)


def make_episodes(n: int, scenario: str, noise: float, seed: int,
                  L0: int = 1200, L: int = 2000, warm: int = 200,
                  sig_scale: float = 1.0, drift: float = 0.12,
                  sig_actual: np.ndarray | None = None):
    """sig_scale — масштаб фактичного сліду атаки; sig_actual — фактичний слід,
    що відрізняється від номінальної моделі (дослідження невідповідності моделі).
    Детектори, що спираються на модель, завжди використовують номінальний слід."""
    rng = np.random.default_rng(seed)
    sig_model = SIG_1D if scenario == "1d" else SIG_3D
    sig = (sig_model if sig_actual is None else sig_actual) * sig_scale
    dvec = DRIFT_1D if scenario == "1d" else DRIFT_3D
    stages = np.zeros((n, L), dtype=int)
    s = np.zeros(n, dtype=int)
    for t in range(L0, L):
        if t == L0:
            s[:] = 1
        else:
            adv = (rng.random(n) < P_ADV[s]) & (s < CRITICAL)
            s = s + adv
        stages[:, t] = s
    t_axis = np.arange(L)
    # дрейф норми: плавне зростання на інтервалі [300, 1100)
    b = drift * np.clip((t_axis - 300) / 800, 0, 1)
    y = b[None, :, None] * dvec[None, None, :] + sig[stages] \
        + rng.normal(0, noise, size=(n, L, sig.shape[1]))
    reach = {k: np.argmax(stages >= k, axis=1) for k in (3, CRITICAL)}
    for k in reach:                       # атака могла не дійти до стадії
        miss = ~(stages >= k).any(axis=1)
        reach[k] = np.where(miss, L, reach[k])
    return dict(y=y, stages=stages, L0=L0, L=L, warm=warm, reach3=reach[3],
                reach4=reach[CRITICAL], sig=sig, sig_model=sig_model, noise=noise)


# --------------------------- векторизовані детектори ------------------------
def run_static(ep, thr):
    return ep["y"].max(axis=2) > thr


def run_cusum(ep, p: Params, h=None, kappa=None, guard=True):
    y = ep["y"]; n, L, d = y.shape
    h = p.h if h is None else h
    kappa = p.kappa if kappa is None else kappa
    mu = np.zeros((n, d)); var = np.full((n, d), ep["noise"] ** 2)
    S = np.zeros((n, d)); alarms = np.zeros((n, L), bool)
    for t in range(L):
        sd = np.sqrt(var)
        S = np.maximum(0, S + y[:, t] - mu - kappa * sd)
        al = (S / sd > h).any(axis=1)
        alarms[:, t] = al
        upd = (S < 2 * sd) if guard else np.ones_like(S, bool)
        mu = np.where(upd, mu + p.alpha * (y[:, t] - mu), mu)
        var = np.where(upd, var + p.alpha * ((y[:, t] - mu) ** 2 - var), var)
        S[al] = 0.0
    return alarms


def run_bayes(ep, p: Params, theta):
    """Байєсівський фільтр стадій; тривога, якщо P(атака) > theta."""
    y = ep["y"]; sig = ep["sig_model"]; n, L, d = y.shape
    A = np.zeros((N_STAGES, N_STAGES))
    for k in range(N_STAGES):
        A[k, k] = 1 - P_ADV[k]
        if k + 1 < N_STAGES:
            A[k, k + 1] = P_ADV[k]
    post = np.zeros((n, N_STAGES)); post[:, 0] = 1
    mu = np.zeros((n, d)); var = np.full((n, d), ep["noise"] ** 2)
    alarms = np.zeros((n, L), bool)
    for t in range(L):
        prior = post @ A
        z = (y[:, t, None, :] - mu[:, None, :] - sig[None, :, :]) / np.sqrt(var)[:, None, :]
        ll = -0.5 * (z ** 2).sum(axis=2)
        w = prior * np.exp(ll - ll.max(axis=1, keepdims=True))
        post = np.maximum(w / w.sum(axis=1, keepdims=True), 1e-12)
        post /= post.sum(axis=1, keepdims=True)
        al = (1 - post[:, 0]) > theta
        alarms[:, t] = al
        wa = (p.alpha * post[:, 0])[:, None]     # м'яке оновлення профілю
        mu = mu + wa * (y[:, t] - mu)
        var = var + wa * ((y[:, t] - mu) ** 2 - var)
        post[al] = np.eye(N_STAGES)[0]
    return alarms


def iforest_scores(ep, model, w=8):
    """Ізолюючий ліс за ознаками ковзного вікна (середнє та останнє значення)."""
    y = ep["y"]; n, L, d = y.shape
    cs = np.cumsum(np.concatenate([np.zeros((n, 1, d)), y], axis=1), axis=1)
    idx = np.arange(L)
    lo = np.maximum(idx - w + 1, 0)
    mean = (cs[:, idx + 1] - cs[:, lo]) / (idx - lo + 1)[None, :, None]
    feats = np.concatenate([mean, y], axis=2).reshape(n * L, 2 * d)
    return (-model.score_samples(feats)).reshape(n, L)


def fit_iforest(train_ep, w=8, seed=0):
    from sklearn.ensemble import IsolationForest
    y = train_ep["y"][:, train_ep["warm"]:train_ep["L0"]]
    n, L, d = y.shape
    cs = np.cumsum(np.concatenate([np.zeros((n, 1, d)), y], axis=1), axis=1)
    idx = np.arange(L); lo = np.maximum(idx - w + 1, 0)
    mean = (cs[:, idx + 1] - cs[:, lo]) / (idx - lo + 1)[None, :, None]
    X = np.concatenate([mean, y], axis=2).reshape(-1, 2 * d)
    return IsolationForest(n_estimators=200, random_state=seed).fit(X)


# --------------------------------- метрики ---------------------------------
def evaluate(ep, alarms):
    """FAR — хибних тривог на 1000 кроків норми; early — частка атак,
    виявлених до доступу до контролера (S3); before_comp — до стадії S4;
    delay — середній час від початку атаки до першої тривоги."""
    L0, warm = ep["L0"], ep["warm"]
    far = alarms[:, warm:L0].mean() * 1000
    post = alarms[:, L0:]
    has = post.any(axis=1)
    first = np.where(has, L0 + post.argmax(axis=1), ep["L"])
    early = np.mean(first < ep["reach3"]) * 100
    before = np.mean(first < ep["reach4"]) * 100
    delay = float(np.mean((first - L0)[has])) if has.any() else float("nan")
    return dict(far=float(far), early=float(early), before_comp=float(before),
                delay=delay)
