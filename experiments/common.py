"""Спільні налаштування експериментів: стиль графіків, збереження результатів."""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
FIG = os.path.join(RES, "figures")
os.makedirs(FIG, exist_ok=True)

# Кольори закріплені за методами (однакові на всіх рисунках)
COLORS = {"static": "#7a7a7a", "cusum": "#257de0", "bayes": "#f47230",
          "iforest": "#00b894", "cusum3": "#1a5aa6", "bayes3": "#c2541b",
          "fusion3": "#6a4ce2"}
MARKERS = {"static": "s", "cusum": "o", "bayes": "^", "iforest": "D",
           "cusum3": "o", "bayes3": "^", "fusion3": "P"}
LABELS = {"static": "Статичний поріг", "cusum": "Адаптивний CUSUM",
          "bayes": "Байєсівський фільтр", "iforest": "Isolation Forest",
          "cusum3": "MCUSUM (3 канали)", "bayes3": "Байєсівський фільтр (3 канали)",
          "fusion3": "Комбіноване правило (3 канали)"}

import logging
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # тихий підбір запасного шрифту
plt.rcParams.update({
    "font.family": ["Liberation Serif", "Times New Roman", "DejaVu Serif"], "font.size": 11,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.25, "grid.linewidth": 0.6,
    "lines.linewidth": 2.0, "lines.markersize": 6,
    "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 200,
    "savefig.bbox": "tight",
})


def save_fig(fig, name):
    path = os.path.join(FIG, name + ".png")
    fig.savefig(path)
    plt.close(fig)
    return path


def save_json(name, obj):
    with open(os.path.join(RES, name + ".json"), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=float)


def load_json(name):
    with open(os.path.join(RES, name + ".json"), encoding="utf-8") as f:
        return json.load(f)
