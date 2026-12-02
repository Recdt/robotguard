"""
Повний набір обчислювальних експериментів магістерської дисертації.
Запуск:  python -m experiments.run_all            (усі)
         python -m experiments.run_all e3 e5      (вибрані)
Результати: results/*.json, рисунки: results/figures/*.png
"""
import os as _os, sys as _sys  # ROOT_FIX: запуск як `python experiments/run_all.py`
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import sys
import time

import numpy as np
from scipy import stats

from experiments.common import (COLORS, MARKERS, LABELS, plt, save_fig,
                                save_json)
from robotguard import analytics, legacy
from robotguard import openloop as ol
from robotguard.model import (Params, Attacker, monte_carlo, simulate,
                              STAGES, RESOURCES, IMPACT, VALUE_KUAH,
                              AdaptiveCusum, StageFilter, StaticDetector,
                              SIG_1D, SIG_3D, CRITICAL, check_modify)

NOISES = [0.05, 0.10, 0.15]
P0 = Params()


# ---------------------------------------------------------------------------
def e1_reproduce():
    """Відтворення результатів прототипу зі звіту з практики."""
    out = {}
    for n in NOISES:
        for ad in (False, True):
            out[f"{'cusum' if ad else 'static'}_{n}"] = legacy.mc(ad, n)
    save_json("e1_reproduce", out)
    return out


# ---------------------------------------------------------------------------
def e2_analytics():
    """Аналітичні розрахунки та верифікація імітаційної моделі."""
    out = {"ttc_u0": analytics.time_to_compromise(0.0),
           "ttc_u1": analytics.time_to_compromise(1.0)}
    # емпірична перевірка часу до компрометації (розімкнений контур)
    ep = ol.make_episodes(3000, "1d", 0.10, seed=7, L0=10, L=3000, warm=0)
    t = ep["reach4"] - ep["L0"]
    t = t[ep["reach4"] < ep["L"]]
    out["ttc_sim"] = dict(mean=float(t.mean()), std=float(t.std()), n=int(t.size))
    # розподіл часу до компрометації (для рисунка)
    rows = []
    for n in NOISES:
        d = {k: analytics.static_detection_prob(k, n) for k in (1, 2, 3)}
        pc = analytics.static_compromise_prob(n)
        pe = analytics.early_detection_prob(d)
        m = monte_carlo(runs=40, p=Params(noise=n, drift=0.0, T=20000),
                        scenario="1d", detector="static")
        rows.append(dict(noise=n, d1=d[1], d2=d[2], d3=d[3],
                         comp_analytic=100 * pc, early_analytic=100 * pe,
                         comp_sim=m["compromised"], early_sim=m["early"],
                         campaigns=m["campaigns"]))
    out["validation"] = rows
    save_json("e2_analytics", out)

    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    bins = np.arange(0, 700, 20)
    ax.hist(t, bins=bins, color=COLORS["cusum"], alpha=0.75, density=True,
            label="Імітація, 3000 епізодів")
    # теоретична щільність суми трьох геометричних (згортка)
    from robotguard.model import P_ADV
    pmf = np.zeros(1500); pmf[0] = 1
    for k in (1, 2, 3):
        g = P_ADV[k] * (1 - P_ADV[k]) ** np.arange(1500)
        g = np.concatenate([[0], g[:-1]])
        pmf = np.convolve(pmf, g)[:1500]
    ax.plot(np.arange(1500), pmf, color=COLORS["bayes"], label="Аналітичний розподіл")
    ax.axvline(out["ttc_u0"]["mean"], color="#333", ls="--", lw=1.2)
    ax.text(out["ttc_u0"]["mean"] + 8, ax.get_ylim()[1] * 0.85,
            f"M[T] = {out['ttc_u0']['mean']:.0f}", fontsize=10)
    ax.set_xlim(0, 650)
    ax.set_xlabel("Час від початку атаки до компрометації, кроків")
    ax.set_ylabel("Щільність")
    ax.legend()
    save_fig(fig, "e2_ttc")
    return out


# ---------------------------------------------------------------------------
def _calibrate(kind, ep_cal, p, target_far, model=None, cal_scores=None):
    """Підбір порогу детектора під задану частоту хибних тривог."""
    if kind == "static":
        f = lambda x: ol.evaluate(ep_cal, ol.run_static(ep_cal, x))["far"]
        lo, hi = 0.1, 1.5; inc = False
    elif kind == "cusum":
        f = lambda x: ol.evaluate(ep_cal, ol.run_cusum(ep_cal, p, h=x))["far"]
        lo, hi = 0.5, 60.0; inc = False
    elif kind == "bayes":
        f = lambda x: ol.evaluate(ep_cal, ol.run_bayes(ep_cal, p, 1 - 10 ** (-x)))["far"]
        lo, hi = 0.5, 12.0; inc = False
    elif kind == "iforest":
        f = lambda x: ol.evaluate(ep_cal, cal_scores > x)["far"]
        lo, hi = float(cal_scores.min()), float(cal_scores.max()); inc = False
    for _ in range(18):
        mid = (lo + hi) / 2
        if f(mid) > target_far:
            lo = mid
        else:
            hi = mid
    return hi


def _alarms(kind, ep, p, x, model=None):
    if kind == "static":
        return ol.run_static(ep, x)
    if kind == "cusum":
        return ol.run_cusum(ep, p, h=x)
    if kind == "bayes":
        return ol.run_bayes(ep, p, 1 - 10 ** (-x))
    return ol.iforest_scores(ep, model) > x


def e3_operating():
    """Операційні характеристики: затримка виявлення vs частота хибних тривог."""
    p = Params()
    out = {}
    targets = [0.1, 0.3, 1.0, 3.0, 10.0]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharey=True)
    for ax, sc in zip(axes, ("1d", "3d")):
        cal = ol.make_episodes(150, sc, 0.10, seed=11)
        test = ol.make_episodes(300, sc, 0.10, seed=12)
        train = ol.make_episodes(40, sc, 0.10, seed=13)
        model = ol.fit_iforest(train)
        cal_scores = ol.iforest_scores(cal, model)
        res = {}
        for kind in ("static", "cusum", "bayes", "iforest"):
            pts = []
            for tf in targets:
                x = _calibrate(kind, cal, p, tf, model, cal_scores)
                m = ol.evaluate(test, _alarms(kind, test, p, x, model))
                m["target"] = tf; m["threshold"] = x
                pts.append(m)
            res[kind] = pts
            ax.plot([q["far"] for q in pts], [q["delay"] for q in pts],
                    color=COLORS[kind], marker=MARKERS[kind], label=LABELS[kind])
        out[sc] = res
        ax.set_xscale("log"); ax.set_yscale("log")
        ax.set_xlabel("Хибних тривог на 1000 кроків норми")
        ax.set_title("Один інтегральний індикатор" if sc == "1d"
                     else "Три канали спостережень", fontsize=11)
    axes[0].set_ylabel("Середня затримка виявлення, кроків")
    axes[0].legend(loc="upper right")
    save_fig(fig, "e3_operating")
    save_json("e3_operating", out)
    return out


# ---------------------------------------------------------------------------
def e4_stealth():
    """Межа непомітності: раннє виявлення залежно від масштабу сліду атаки
    при FAR = 1 на 1000 кроків."""
    p = Params()
    scales = [0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0]
    out = {}
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharey=True)
    for ax, sc in zip(axes, ("1d", "3d")):
        cal = ol.make_episodes(150, sc, 0.10, seed=21)
        train = ol.make_episodes(40, sc, 0.10, seed=23)
        model = ol.fit_iforest(train)
        cal_scores = ol.iforest_scores(cal, model)
        thr = {k: _calibrate(k, cal, p, 1.0, model, cal_scores)
               for k in ("static", "cusum", "bayes", "iforest")}
        res = {k: [] for k in thr}
        for c in scales:
            test = ol.make_episodes(250, sc, 0.10, seed=22, sig_scale=c)
            for k in thr:
                m = ol.evaluate(test, _alarms(k, test, p, thr[k], model))
                m["scale"] = c
                res[k].append(m)
        for k in res:
            ax.plot(scales, [q["early"] for q in res[k]], color=COLORS[k],
                    marker=MARKERS[k], label=LABELS[k])
        out[sc] = dict(thresholds=thr, curves=res)
        ax.set_xlabel("Масштаб сліду атаки c (1 — базовий сценарій)")
        ax.set_title("Один інтегральний індикатор" if sc == "1d"
                     else "Три канали спостережень", fontsize=11)
        ax.axhline(90, color="#999", lw=1, ls=":")
    axes[0].set_ylabel("Раннє виявлення (до S3), %")
    axes[1].legend(loc="lower right")
    save_fig(fig, "e4_stealth")
    save_json("e4_stealth", out)
    return out


# ---------------------------------------------------------------------------
def _row(m):
    return {k: m[k] for k in ("campaigns", "early", "compromised", "n_compromised",
                              "fpr", "ttd")} | {
        "per_run_early": m["per_run_early"], "per_run_comp": m["per_run_comp"],
        "per_run_camp": m["per_run_camp"], "ttd_all": m["ttd_all"]}


CONFIGS = [("static", "1d", "static"), ("cusum", "1d", "cusum"),
           ("bayes", "1d", "bayes"), ("cusum3", "3d", "cusum"),
           ("bayes3", "3d", "bayes"), ("fusion3", "3d", "fusion")]


def e5_closed_loop():
    """Замкнений контур: усі детектори, три рівні шуму, 30 прогонів."""
    out = {}
    for n in NOISES:
        for key, sc, det in CONFIGS:
            p = Params(noise=n, theta=0.999)
            out[f"{key}_{n}"] = _row(monte_carlo(runs=30, p=p, scenario=sc, detector=det))
    save_json("e5_closed_loop", out)
    return out


# ---------------------------------------------------------------------------
def e6_attackers():
    """Різні моделі нападника (σ = 0,10)."""
    out = {}
    for kind in ("standard", "cautious", "insider"):
        for key, sc, det in CONFIGS:
            p = Params(noise=0.10, theta=0.999)
            out[f"{kind}_{key}"] = _row(monte_carlo(
                runs=30, p=p, scenario=sc, detector=det, attacker=Attacker(kind)))
    save_json("e6_attackers", out)
    return out


# ---------------------------------------------------------------------------
def e7_poisoning():
    """«Отруєння» профілю: повільне нарощування сліду на стадії S1 (3 канали)."""
    out = {}
    dl = np.array([0.03, np.inf, 0.03])          # монітор дрейфу: мережа й журнали
    variants = {
        "no_guard": dict(guard=False),
        "guard": dict(guard=True),
        "no_guard_monitor": dict(guard=False, drift_limit=dl),
        "guard_monitor": dict(guard=True, drift_limit=dl),
    }
    for ramp in (500, 1500, 3000):
        for name, kw in variants.items():
            p = Params(noise=0.10)
            m = monte_carlo(runs=30, p=p, scenario="3d", detector="cusum",
                            attacker=Attacker("poison", ramp=ramp), **kw)
            out[f"{name}_{ramp}"] = _row(m)
    # частота хибних тривог монітора дрейфу без атак (легітимний дрейф телеметрії)
    p = Params(noise=0.10)
    for name, kw in variants.items():
        fp = tn = 0
        for r in range(30):
            o = simulate(5000 + r, p, "3d", "cusum", attacker=Attacker("standard"), **kw)
            fp += o.fp; tn += o.tn
        out[f"fpr_{name}"] = 100 * fp / (fp + tn)
    save_json("e7_poisoning", out)
    return out


# ---------------------------------------------------------------------------
def e8_policy():
    """Політика контролю змін (3.9) для інсайдера з вкраденими обліковими даними."""
    out = {}
    for pol in ("none", "biba", "biba+u"):
        p = Params(noise=0.10)
        m = monte_carlo(runs=60, p=p, scenario="1d", detector="cusum",
                        attacker=Attacker("insider"), policy=pol)
        out[pol] = dict(mal_requests=m["mal_requests"], mal_success=m["mal_success"],
                        legit_requests=m["legit_requests"], legit_blocked=m["legit_blocked"],
                        campaigns=m["campaigns"], n_compromised=m["n_compromised"],
                        compromised=m["compromised"])
    # компроміс «захищеність — доступність» залежно від тривалості режиму інциденту τ
    sweep = []
    for hold in (0, 15, 30, 60, 120):
        m = monte_carlo(runs=60, p=Params(noise=0.10, hold=hold), scenario="1d",
                        detector="cusum", attacker=Attacker("insider"), policy="biba+u")
        sweep.append(dict(hold=hold,
                          mal=100 * m["mal_success"] / max(m["mal_requests"], 1),
                          legit=100 * m["legit_blocked"] / max(m["legit_requests"], 1),
                          comp=m["compromised"]))
    out["sweep"] = sweep
    save_json("e8_policy", out)

    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    hs = [q["hold"] for q in sweep]
    ax.plot(hs, [q["mal"] for q in sweep], color=COLORS["bayes"], marker="^",
            label="Успішні шкідливі зміни")
    ax.plot(hs, [q["legit"] for q in sweep], color=COLORS["cusum"], marker="o",
            label="Заблоковані легітимні зміни")
    ax.set_xlabel("Тривалість режиму активного інциденту τ, кроків")
    ax.set_ylabel("Частка запитів, %")
    ax.legend()
    save_fig(fig, "e8_policy")
    return out


# ---------------------------------------------------------------------------
def e9_risk():
    """Точність байєсівської оцінки стадії та динаміка ризику."""
    p = Params(noise=0.10)
    out = {}
    for sc in ("1d", "3d"):
        ep = ol.make_episodes(200, sc, 0.10, seed=31, drift=0.0)
        y = ep["y"]; n, L, d = y.shape
        flt = [StageFilter(SIG_1D if sc == "1d" else SIG_3D, p) for _ in range(n)]
        conf = np.zeros((5, 5))
        for i in range(n):
            f = flt[i]
            for t in range(L):
                f.step(y[i, t]); f.after(y[i, t], False)
                if t >= ep["L0"] - 300 and t < min(ep["reach4"][i] + 1, L):
                    true = min(ep["stages"][i, t], 4)
                    est = int(np.argmax(f.post[:5]))
                    conf[true, est] += 1
        conf_n = conf / conf.sum(axis=1, keepdims=True)
        out[sc] = dict(confusion=conf_n.tolist(),
                       accuracy=float(np.trace(conf) / conf.sum()),
                       attack_vs_normal=float(
                           (conf[0, 0] + conf[1:, 1:].sum()) / conf.sum()))
    # приклад динаміки ризику: розімкнений епізод, 3 канали
    ep = ol.make_episodes(1, "3d", 0.10, seed=41, drift=0.0, L0=300, L=800, warm=0)
    f = StageFilter(SIG_3D, p)
    risk, post = [], []
    for t in range(ep["L"]):
        f.step(ep["y"][0, t]); f.after(ep["y"][0, t], False)
        risk.append(f.risk()); post.append(f.post.copy())
    risk = np.array(risk); post = np.array(post)
    st = ep["stages"][0]
    out["example"] = dict(reach3=int(ep["reach3"][0]), reach4=int(ep["reach4"][0]))
    save_json("e9_risk", out)

    fig, axes = plt.subplots(3, 1, figsize=(9, 7.2), sharex=True,
                             gridspec_kw=dict(height_ratios=[1, 1.2, 1.4]))
    t = np.arange(ep["L"])
    axes[0].step(t, st, color="#333", where="post")
    axes[0].set_yticks(range(5)); axes[0].set_ylabel("Справжня\nстадія")
    cols = ["#d9d9d9", "#9ecae1", "#4292c6", "#f4a582", "#d6604d", "#67001f"]
    axes[1].stackplot(t, post.T, colors=cols, labels=[s.split()[0] for s in STAGES])
    axes[1].set_ylabel("P(стадія | y)"); axes[1].set_ylim(0, 1)
    axes[1].legend(loc="center left", bbox_to_anchor=(1.01, 0.5), fontsize=9)
    rc = ["#257de0", "#00b894", "#f47230", "#6a4ce2", "#7a7a7a"]
    for j, name in enumerate(RESOURCES):
        axes[2].plot(t, risk[:, j], color=rc[j], lw=1.6, label=name)
    axes[2].set_yscale("symlog", linthresh=1)
    axes[2].set_ylabel("Ризик, тис. грн")
    axes[2].legend(loc="center left", bbox_to_anchor=(1.01, 0.5), fontsize=9)
    axes[2].set_xlabel("Час, кроків")
    for a in axes:
        a.axvline(ep["L0"], color="#999", ls=":", lw=1)
    save_fig(fig, "e9_risk")

    # матриця помилок для 3 каналів
    fig, ax = plt.subplots(figsize=(5.2, 4.2))
    cm = np.array(out["3d"]["confusion"])
    im = ax.imshow(cm, cmap="Blues", vmin=0, vmax=1)
    for i in range(5):
        for j in range(5):
            ax.text(j, i, f"{cm[i, j]*100:.0f}", ha="center", va="center",
                    color="white" if cm[i, j] > 0.55 else "#222", fontsize=10)
    ax.set_xticks(range(5)); ax.set_yticks(range(5))
    ax.set_xticklabels([f"S{k}" for k in range(5)])
    ax.set_yticklabels([f"S{k}" for k in range(5)])
    ax.set_xlabel("Оцінена стадія"); ax.set_ylabel("Справжня стадія")
    ax.grid(False)
    fig.colorbar(im, ax=ax, fraction=0.046, label="Частка кроків")
    save_fig(fig, "e9_confusion")
    return out


# ---------------------------------------------------------------------------
def e10_stats(e5=None):
    """Статистична значущість відмінностей (на основі e5)."""
    from experiments.common import load_json
    e5 = e5 or load_json("e5_closed_loop")
    out = []
    rng = np.random.default_rng(0)
    for n in NOISES:
        s, c = e5[f"static_{n}"], e5[f"cusum_{n}"]
        table = [[s["n_compromised"], s["campaigns"] - s["n_compromised"]],
                 [c["n_compromised"], c["campaigns"] - c["n_compromised"]]]
        fisher_p = stats.fisher_exact(table)[1]
        mw = stats.mannwhitneyu(s["ttd_all"], c["ttd_all"], alternative="greater")
        def boot(a):
            a = np.array(a); bs = [rng.choice(a, a.size).mean() for _ in range(2000)]
            return [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
        out.append(dict(noise=n, fisher_p=float(fisher_p), mw_p=float(mw.pvalue),
                        ttd_static_median=float(np.median(s["ttd_all"])),
                        ttd_cusum_median=float(np.median(c["ttd_all"])),
                        early_ci_static=boot(s["per_run_early"]),
                        early_ci_cusum=boot(c["per_run_early"]),
                        comp_upper95_cusum=float(
                            100 * (1 - 0.05 ** (1 / c["campaigns"]))
                            if c["n_compromised"] == 0 else float("nan"))))
    save_json("e10_stats", out)
    return out


# ---------------------------------------------------------------------------
def e11_sensitivity():
    """Чутливість до параметрів κ і h (σ = 0,10, 15 прогонів на точку)."""
    kappas = [0.5, 0.75, 1.0, 1.25]
    hs = [4, 6, 8, 10]
    early = np.zeros((len(kappas), len(hs))); fpr = np.zeros_like(early)
    ttd = np.zeros_like(early)
    for i, k in enumerate(kappas):
        for j, h in enumerate(hs):
            m = monte_carlo(runs=15, p=Params(noise=0.10, kappa=k, h=h),
                            scenario="1d", detector="cusum")
            early[i, j], fpr[i, j], ttd[i, j] = m["early"], m["fpr"], m["ttd"]
    out = dict(kappas=kappas, hs=hs, early=early.tolist(), fpr=fpr.tolist(),
               ttd=ttd.tolist())
    save_json("e11_sensitivity", out)
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8), gridspec_kw=dict(wspace=0.45))
    for ax, data, title, cmap, fmt in (
            (axes[0], fpr, "Хибні тривоги, %", "Oranges", "{:.2f}"),
            (axes[1], ttd, "Час до виявлення, кроків", "Blues", "{:.1f}")):
        im = ax.imshow(data, cmap=cmap, aspect="auto")
        for i in range(len(kappas)):
            for j in range(len(hs)):
                v = data[i, j]
                ax.text(j, i, fmt.format(v), ha="center", va="center", fontsize=10,
                        color="white" if v > data.max() * 0.6 else "#222")
        ax.set_xticks(range(len(hs))); ax.set_xticklabels(hs)
        ax.set_yticks(range(len(kappas))); ax.set_yticklabels(kappas)
        ax.set_xlabel("Поріг h"); ax.set_ylabel("Чутливість κ")
        ax.set_title(title, fontsize=11); ax.grid(False)
        fig.colorbar(im, ax=ax, fraction=0.046)
    save_fig(fig, "e11_sensitivity")
    return out


# ---------------------------------------------------------------------------
def e12_speed():
    """Швидкодія: час обробки одного кроку кожним детектором."""
    p = Params()
    rng = np.random.default_rng(0)
    out = {}
    for name, det, dim in (("static", StaticDetector(1, p), 1),
                           ("cusum", AdaptiveCusum(1, p), 1),
                           ("cusum3", AdaptiveCusum(3, p), 3),
                           ("bayes", StageFilter(SIG_1D, p), 1),
                           ("bayes3", StageFilter(SIG_3D, p), 3)):
        ys = rng.normal(0, 0.1, size=(20000, dim))
        t0 = time.perf_counter()
        for y in ys:
            a, _ = det.step(y); det.after(y, a)
        out[name] = (time.perf_counter() - t0) / len(ys) * 1e6
    train = ol.make_episodes(20, "3d", 0.10, seed=1)
    model = ol.fit_iforest(train)
    ep = ol.make_episodes(5, "3d", 0.10, seed=2)
    t0 = time.perf_counter(); ol.iforest_scores(ep, model)
    out["iforest3_batch"] = (time.perf_counter() - t0) / (5 * ep["L"]) * 1e6
    X = np.zeros((1, 6)); t0 = time.perf_counter()
    for _ in range(200):
        model.score_samples(X)
    out["iforest3_single"] = (time.perf_counter() - t0) / 200 * 1e6
    save_json("e12_speed", out)
    return out


# ---------------------------------------------------------------------------
def e13_economics(e5=None, e10=None):
    """Очікувані річні збитки (ілюстративна оцінка)."""
    from experiments.common import load_json
    e5 = e5 or load_json("e5_closed_loop")
    lam = 12                                    # спроб атаки на рік (припущення)
    loss_given = float((IMPACT[:, CRITICAL] * VALUE_KUAH).sum())
    out = dict(lam=lam, loss_given_kuah=loss_given, rows=[])
    for n in NOISES:
        for key in ("static", "cusum", "bayes", "cusum3", "bayes3", "fusion3"):
            m = e5[f"{key}_{n}"]
            pc = m["n_compromised"] / m["campaigns"]
            upper = (1 - 0.05 ** (1 / m["campaigns"])) if m["n_compromised"] == 0 \
                else stats.beta.ppf(0.975, m["n_compromised"] + 1,
                                    m["campaigns"] - m["n_compromised"])
            out["rows"].append(dict(noise=n, key=key, p_comp=pc, p_upper=float(upper),
                                    loss=lam * pc * loss_given,
                                    loss_upper=lam * float(upper) * loss_given))
    save_json("e13_economics", out)
    return out


# ---------------------------------------------------------------------------
def fig_closed_loop():
    """Зведений рисунок до e5."""
    from experiments.common import load_json
    e5 = load_json("e5_closed_loop")
    keys = ["static", "cusum", "bayes", "cusum3", "bayes3", "fusion3"]
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 3.9))
    x = np.arange(len(NOISES)); w = 0.135
    for i, k in enumerate(keys):
        e = [e5[f"{k}_{n}"]["early"] for n in NOISES]
        f = [e5[f"{k}_{n}"]["fpr"] for n in NOISES]
        axes[0].bar(x + (i - 2.5) * w, e, w * 0.92, color=COLORS[k], label=LABELS[k])
        axes[1].bar(x + (i - 2.5) * w, f, w * 0.92, color=COLORS[k], label=LABELS[k])
    for ax, t in zip(axes, ("Раннє виявлення (S1–S2), %",
                            "Хибні тривоги, % кроків норми")):
        ax.set_xticks(x); ax.set_xticklabels([f"σ = {n:.2f}".replace(".", ",") for n in NOISES])
        ax.set_title(t, fontsize=11); ax.grid(axis="x", visible=False)
    axes[0].set_ylim(0, 105)
    axes[1].set_yscale("symlog", linthresh=0.01); axes[1].set_ylim(0, 6)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=3, fontsize=10, bbox_to_anchor=(0.5, -0.08))
    save_fig(fig, "e5_closed_loop")

    # приклад одного прогону (3 канали, MCUSUM) з оцінкою ризику
    r = simulate(1003, Params(noise=0.10), "3d", "cusum", record=True)
    H = r.history
    t = np.arange(len(H["stage"]))
    fig, axes = plt.subplots(4, 1, figsize=(10, 8.4), sharex=True)
    for c, nm, col in zip(range(3), ("Мережа", "Телеметрія", "Журнали"),
                          ("#257de0", "#00b894", "#f47230")):
        axes[0].plot(t, H["y"][:, c], lw=0.5, color=col, label=nm)
    axes[0].set_ylabel("Індикатори y(t)"); axes[0].legend(ncol=3, fontsize=9, loc="upper left")
    axes[1].step(t, H["stage"], color="#333", lw=0.9, where="post")
    al = np.where(H["alarm"])[0]
    axes[1].plot(al, np.full(al.size, 4.6), "v", color="#c0392b", ms=4, label="Тривога")
    axes[1].set_ylabel("Стадія атаки"); axes[1].set_yticks(range(6))
    axes[1].legend(loc="upper left", fontsize=9)
    axes[2].plot(t, H["u"], color="#6a4ce2", lw=1.2)
    axes[2].set_ylabel("Рівень захисту u(t)")
    axes[3].plot(t, H["risk"].sum(axis=1), color="#c2541b", lw=1)
    axes[3].set_ylabel("Сумарний ризик,\nтис. грн"); axes[3].set_xlabel("Час, кроків")
    save_fig(fig, "e5_timeline")


def e14_mismatch():
    """Невідповідність моделі: фактичний слід атаки відрізняється від номінального."""
    p = Params()
    cal = ol.make_episodes(150, "3d", 0.10, seed=51)
    train = ol.make_episodes(40, "3d", 0.10, seed=53)
    model = ol.fit_iforest(train)
    cs = ol.iforest_scores(cal, model)
    thr = {k: _calibrate(k, cal, p, 1.0, model, cs) for k in ("cusum", "bayes", "iforest")}
    thr_half = {k: _calibrate(k, cal, p, 0.5, model, cs) for k in ("cusum", "bayes")}
    cases = {
        "nominal": SIG_3D,
        "rotated": SIG_3D[:, [2, 0, 1]],                 # слід в інших каналах
        "telemetry_only": np.column_stack([np.zeros(6), SIG_3D.sum(axis=1) * 0.6,
                                           np.zeros(6)]),  # лише телеметрія
    }
    out = dict(thresholds=thr, rows=[])
    for name, sa in cases.items():
        for c in (0.5, 1.0):
            ep = ol.make_episodes(250, "3d", 0.10, seed=52, sig_actual=sa, sig_scale=c)
            row = dict(case=name, scale=c)
            for k in ("cusum", "bayes", "iforest"):
                row[k] = ol.evaluate(ep, _alarms(k, ep, p, thr[k], model))
            fus = ol.run_cusum(ep, p, h=thr_half["cusum"]) | \
                ol.run_bayes(ep, p, 1 - 10 ** (-thr_half["bayes"]))
            row["fusion"] = ol.evaluate(ep, fus)
            out["rows"].append(row)
    save_json("e14_mismatch", out)
    return out


ALL = dict(e1=e1_reproduce, e2=e2_analytics, e3=e3_operating, e4=e4_stealth,
           e5=e5_closed_loop, e6=e6_attackers, e7=e7_poisoning, e8=e8_policy,
           e9=e9_risk, e10=e10_stats, e11=e11_sensitivity, e12=e12_speed,
           e13=e13_economics, fig5=fig_closed_loop, e14=e14_mismatch)

if __name__ == "__main__":
    names = sys.argv[1:] or list(ALL)
    for nm in names:
        t0 = time.time()
        ALL[nm]()
        print(f"{nm}: {time.time() - t0:.1f} с", flush=True)
