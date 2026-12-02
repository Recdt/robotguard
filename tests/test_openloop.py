"""Тести модуля порівняння детекторів на розімкнених епізодах."""
import numpy as np

from robotguard import analytics
from robotguard import openloop as ol
from robotguard.model import Params


def test_tc34_episodes_structure():
    """TC-34: епізоди мають коректну структуру; атака починається з L0."""
    ep = ol.make_episodes(20, "3d", 0.1, seed=1, L0=300, L=900)
    assert ep["y"].shape == (20, 900, 3)
    assert (ep["stages"][:, :300] == 0).all() and (ep["stages"][:, 300] == 1).all()
    assert (ep["reach4"] >= ep["reach3"]).all()


def test_tc35_detectors_ranked_by_far():
    """TC-35 (FR2): усі детектори виявляють базову атаку; FAR зменшується з порогом."""
    p = Params()
    ep = ol.make_episodes(60, "1d", 0.1, seed=2)
    lo = ol.evaluate(ep, ol.run_static(ep, 0.35))
    hi = ol.evaluate(ep, ol.run_static(ep, 0.55))
    assert lo["far"] >= hi["far"] and lo["delay"] <= hi["delay"]
    for al in (ol.run_cusum(ep, p), ol.run_bayes(ep, p, 0.999)):
        m = ol.evaluate(ep, al)
        assert m["before_comp"] > 95


def test_tc36_iforest_pipeline():
    """TC-36: ізолюючий ліс навчається на нормі й дає вищі оцінки під час атаки."""
    tr = ol.make_episodes(10, "3d", 0.1, seed=3)
    model = ol.fit_iforest(tr)
    ep = ol.make_episodes(10, "3d", 0.1, seed=4)
    sc = ol.iforest_scores(ep, model)
    assert sc[:, 1300:].mean() > sc[:, 200:1200].mean()


def test_tc37_early_detection_formula():
    """TC-37: аналітична ймовірність раннього виявлення в межах [0, 1] і монотонна."""
    d_lo = {k: analytics.static_detection_prob(k, 0.05) for k in (1, 2, 3)}
    d_hi = {k: analytics.static_detection_prob(k, 0.15) for k in (1, 2, 3)}
    a, b = analytics.early_detection_prob(d_lo), analytics.early_detection_prob(d_hi)
    assert 0 <= a < b <= 1
    assert np.isclose(analytics.compromise_prob({1: 1.0, 2: 1.0, 3: 1.0}), 0.0)
