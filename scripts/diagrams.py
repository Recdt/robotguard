"""Діаграми для пояснювальної записки (Graphviz + Matplotlib)."""
import os as _os, sys as _sys  # ROOT_FIX: запуск як `python experiments/run_all.py`
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import os
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Ellipse, FancyBboxPatch, Rectangle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "diagrams")
os.makedirs(OUT, exist_ok=True)
from matplotlib import font_manager as _fm
_names = {f.name for f in _fm.fontManager.ttflist}
FONT = next((n for n in ("Liberation Sans", "Arial", "DejaVu Sans") if n in _names), "DejaVu Sans")


def dot(name, src):
    path = os.path.join(OUT, name + ".png")
    subprocess.run(["dot", "-Tpng", "-Gdpi=200", "-o", path], input=src.encode(), check=True)
    return path


# ---------------------------------------------------------------- 1 структурна схема
STRUCT = r'''
digraph G {
  rankdir=TB; nodesep=0.3; ranksep=0.45; newrank=true; compound=true;
  node [shape=box, style="rounded,filled", fillcolor="#ffffff", color="#33475b",
        fontname="%F", fontsize=11, margin="0.12,0.06"];
  edge [color="#33475b", fontname="%F", fontsize=9.5, arrowsize=0.7];

  subgraph cluster_robot { label="Технологічний сегмент (джерела даних)"; fontname="%F"; fontsize=12;
    style="rounded,dashed"; color="#7a7a7a";
    rc [label="Контролер робота"]; sw [label="Комутатор\n(порт дзеркалювання)"];
    tp [label="Пульт навчання"]; ew [label="Інженерна станція"]; }

  subgraph cluster_col { label="1 Підсистема збору даних"; fontname="%F"; fontsize=12;
    style="rounded,filled"; fillcolor="#eaf2fb"; color="#257de0";
    a1 [label="Адаптер\nтелеметрії"]; a2 [label="Мережевий сенсор\n(пасивний)"]; a3 [label="Збирач\nжурналів"];
    fe [label="Формування ознак y(t) = (y_net, y_tel, y_log)"]; }

  subgraph cluster_an { label="2 Підсистема аналізу"; fontname="%F"; fontsize=12;
    style="rounded,filled"; fillcolor="#fdf0e8"; color="#f47230";
    cu [label="MCUSUM з адаптивним\nпрофілем (3.3)–(3.6)"]; bf [label="Байєсівський фільтр\nстадій атаки"];
    fu [label="Комбіноване правило\nтривоги"]; rk [label="Оцінювання ризику\nресурсів (3.8)"];
    ad [label="Адаптація рівня\nзахисту u(t) (3.7)"]; }

  subgraph cluster_re { label="3 Підсистема реагування"; fontname="%F"; fontsize=12;
    style="rounded,filled"; fillcolor="#e8f7f2"; color="#00b894";
    inc [label="Реєстрація інцидентів"]; da [label="Захисні дії"]; pc [label="Контроль змін\nресурсів (3.9)"]; }

  subgraph cluster_st { label="4 Підсистема зберігання"; fontname="%F"; fontsize=12;
    style="rounded,filled"; fillcolor="#f1effc"; color="#6a4ce2";
    au [label="Журнал подій\n(ланцюжок SHA-256)"]; db [label="База даних\n(9 сутностей)", shape=cylinder]; }

  subgraph cluster_ui { label="5 Підсистема представлення"; fontname="%F"; fontsize=12;
    style="rounded,filled"; fillcolor="#f4f4f4"; color="#7a7a7a";
    api [label="REST API (FastAPI, OpenAPI)"]; ui [label="Панель оператора (вебзастосунок)"]; }

  rc -> a1; sw -> a2; tp -> a3; ew -> a3;
  a1 -> fe; a2 -> fe; a3 -> fe;
  fe -> cu; fe -> bf; cu -> fu; bf -> fu; bf -> rk; fu -> ad;
  fu -> inc; ad -> pc; inc -> da;
  inc -> db; rk -> db; pc -> db; fe -> au [style=dashed]; au -> db;
  db -> api; api -> ui [dir=both];
  { rank=same; inc; da; pc; }
}
'''.replace("%F", FONT)

# ---------------------------------------------------------------- 2 марковський ланцюг
MARKOV = r'''
digraph G {
  rankdir=LR; nodesep=0.4; ranksep=0.55;
  node [shape=circle, style=filled, fontname="%F", fontsize=11, width=1.15, fixedsize=true, color="#33475b"];
  edge [fontname="%F", fontsize=10, color="#33475b"];
  S0 [label="S0\nНорма", fillcolor="#e8f7f2"];
  S1 [label="S1\nРозвідка", fillcolor="#eaf2fb"];
  S2 [label="S2\nПроникнення", fillcolor="#d5e6f8"];
  S3 [label="S3\nДоступ до\nконтролера", fillcolor="#fde5d6"];
  S4 [label="S4\nМодифікація\nпрограми", fillcolor="#f8c6b0", penwidth=2.2];
  S5 [label="S5\nВплив на\nробота", fillcolor="#e7a093"];
  S0 -> S1 [label="p₀(u)"]; S1 -> S2 [label="p₁(u)"]; S2 -> S3 [label="p₂(u)"];
  S3 -> S4 [label="p₃(u)"]; S4 -> S5 [label="p₄(u)"];
  S0 -> S0 [label="1−p₀"]; S1 -> S1 [label="1−p₁"]; S2 -> S2 [label="1−p₂"];
  S3 -> S3 [label="1−p₃"]; S4 -> S4 [label="1−p₄"]; S5 -> S5 [label="1"];
  S1 -> S0 [style=dashed, color="#c0392b", constraint=false, label="тривога"];
  S2 -> S0 [style=dashed, color="#c0392b", constraint=false];
  S3 -> S0 [style=dashed, color="#c0392b", constraint=false];
}
'''.replace("%F", FONT)

# ---------------------------------------------------------------- 3 контур «нападник — захисник»
LOOP = r'''
digraph G {
  rankdir=LR; nodesep=0.7; ranksep=0.9; splines=spline;
  node [shape=box, style="rounded,filled", fillcolor="#ffffff", color="#33475b", fontname="%F", fontsize=11];
  { rank=same; A; P; } { rank=same; X; U; } { rank=same; O; Z; }
  edge [fontname="%F", fontsize=10, color="#33475b"];
  A [label="Нападник\na(t+1) ~ P(a(t), u(t), x(t))", fillcolor="#fde5d6"];
  X [label="Стан системи x(t)\nстадія атаки, стан робота", fillcolor="#f4f4f4"];
  O [label="Спостереження\ny(t) = b(t) + δ(a(t)) + ν(t)", fillcolor="#eaf2fb"];
  D [label="Виявлення\nMCUSUM ∨ байєсівський фільтр", fillcolor="#eaf2fb"];
  Z [label="Індикатор інциденту z(t)\n(утримання τ або до рішення оператора)", fillcolor="#f1effc"];
  U [label="Політика захисту\nu(t+1) = u(t) + η(z(t) − u(t))", fillcolor="#e8f7f2"];
  P [label="Контроль змін (3.9)\ni(s) ≥ i(o) ∧ u(t) < u*(o)", fillcolor="#e8f7f2"];
  A -> X [label="дії атаки"]; X -> O; O -> D [label="y(t)"]; D -> Z [label="тривога"];
  Z -> U [dir=back]; U -> P [dir=back]; 
  U -> A [label="уповільнення p_k(1 − γu)", style=dashed, constraint=false];
  D -> A [label="розрив сеансу", style=dashed, color="#c0392b", constraint=false];
  P -> X [label="блокування змін", style=dashed, constraint=false];
}
'''.replace("%F", FONT)

# ---------------------------------------------------------------- 4 ER-діаграма
def tbl(name, title, rows):
    r = "".join(f'<TR><TD ALIGN="LEFT">{k}</TD><TD ALIGN="LEFT"><FONT COLOR="#555555">{t}</FONT></TD></TR>'
                for k, t in rows)
    return (f'{name} [label=<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="3">'
            f'<TR><TD COLSPAN="2" BGCOLOR="#dce8f7"><B>{title}</B></TD></TR>{r}</TABLE>>];')


ER = "digraph G { rankdir=LR; nodesep=0.3; ranksep=0.9; node [shape=plaintext, fontname=\"%F\", fontsize=10]; edge [arrowhead=crow, arrowtail=tee, dir=both, color=\"#33475b\"];\n" % () if False else ""
ER = ('digraph G {\n rankdir=LR; nodesep=0.3; ranksep=0.8;\n node [shape=plaintext, fontname="' + FONT +
      '", fontsize=10];\n edge [arrowhead=crow, arrowtail=tee, dir=both, color="#33475b"];\n')
ER += tbl("robot", "robot (робот)", [("PK id", "INTEGER"), ("model", "TEXT"), ("serial_no", "TEXT UNIQUE"),
                                     ("location", "TEXT"), ("controller_ip", "TEXT"), ("api_key", "TEXT")])
ER += tbl("resource", "resource (критичний ресурс)", [("PK id", "INTEGER"), ("FK robot_id", "INTEGER"),
                                                       ("name", "TEXT"), ("integrity", "INTEGER 0..4"),
                                                       ("u_star", "REAL (0;1]"), ("value_kuah", "REAL ≥ 0"),
                                                       ("checksum", "TEXT")])
ER += tbl("subject", "subject (суб'єкт)", [("PK id", "INTEGER"), ("full_name", "TEXT"), ("role", "TEXT"),
                                            ("integrity", "INTEGER 0..4")])
ER += tbl("operation", "operation (запит на зміну)", [("PK id", "INTEGER"), ("FK subject_id", "INTEGER"),
                                                        ("FK resource_id", "INTEGER"), ("op_type", "TEXT"),
                                                        ("ts", "TEXT"), ("u_level", "REAL"),
                                                        ("allowed", "INTEGER"), ("reason", "TEXT")])
ER += tbl("event", "event (подія, журнал)", [("PK id", "INTEGER"), ("FK robot_id", "INTEGER"), ("step", "INTEGER"),
                                              ("ts", "TEXT"), ("y_net, y_tel, y_log", "REAL"), ("score", "REAL"),
                                              ("u_level, p_attack", "REAL"), ("stage_est", "INTEGER"),
                                              ("alarm", "INTEGER"), ("prev_hash", "TEXT"), ("hash", "TEXT UNIQUE")])
ER += tbl("incident", "incident (інцидент)", [("PK id", "INTEGER"), ("FK robot_id", "INTEGER"), ("opened_at", "TEXT"),
                                               ("step", "INTEGER"), ("stage_est", "INTEGER"), ("p_attack", "REAL"),
                                               ("status", "open|confirmed|dismissed"), ("description", "TEXT"),
                                               ("comment", "TEXT")])
ER += tbl("risk", "risk_assessment (оцінка ризику)", [("PK id", "INTEGER"), ("FK resource_id", "INTEGER"),
                                                       ("step", "INTEGER"), ("ts", "TEXT"), ("risk_kuah", "REAL"),
                                                       ("level", "низький|середній|високий")])
ER += tbl("action", "defense_action (захисна дія)", [("PK id", "INTEGER"), ("FK incident_id", "INTEGER"),
                                                      ("action", "TEXT"), ("u_level", "REAL"), ("ts", "TEXT"),
                                                      ("result", "TEXT")])
ER += tbl("params", "model_params (параметри)", [("PK id", "INTEGER = 1"), ("kappa, h", "REAL"),
                                                  ("alpha, eta", "REAL"), ("gamma, theta", "REAL"),
                                                  ("updated_at", "TEXT")])
ER += """
 robot -> resource; robot -> event; robot -> incident; resource -> operation; subject -> operation;
 resource -> risk; incident -> action;
}"""

# ---------------------------------------------------------------- 5 схема алгоритму
ALGO = r'''
digraph G {
  nodesep=0.3; ranksep=0.32;
  node [shape=box, fontname="%F", fontsize=10.5, color="#33475b", width=3.2];
  edge [fontname="%F", fontsize=10, color="#33475b"];
  s [label="Початок", shape=ellipse, width=1.4];
  a [label="Отримати пакет телеметрії (net, tel, log)", shape=parallelogram];
  k [label="Ключ джерела вірний?", shape=diamond, width=2.6];
  e401 [label="Відповідь 401", shape=box, width=1.6];
  c [label="Оновити CUSUM: S = max(0, S + y − μ̂ − κσ̂)"];
  b [label="Прямий крок байєсівського фільтра:\nP(a(t) = k | y(1..t))"];
  f [label="S/σ̂ > h  або  P(атака) > θ ?", shape=diamond, width=3.0];
  g [label="S < 2σ̂ ?", shape=diamond, width=1.8];
  m [label="Оновити профіль μ̂, σ̂² (3.5), (3.6)"];
  i [label="Відкрити інцидент (якщо немає),\nвиконати захисні дії, S = 0"];
  z [label="z(t) = 1, якщо є відкритий інцидент"];
  u [label="u(t+1) = u(t) + η(z(t) − u(t))"];
  r [label="Обчислити ризик R_j для ресурсів (3.8)"];
  w [label="Записати подію в журнал\nз хешем SHA-256 попереднього запису"];
  o [label="Повернути стан: тривога, u, P(атака), R_j", shape=parallelogram];
  t [label="Кінець", shape=ellipse, width=1.4];
  s -> a -> k; k -> e401 [label="ні"]; k -> c [label="так"];
  c -> b -> f; f -> i [label="так"]; f -> g [label="ні"];
  g -> m [label="так"]; g -> z [label="ні"]; m -> z; i -> z; z -> u -> r -> w -> o -> t;
}
'''.replace("%F", FONT)

# ---------------------------------------------------------------- 6 розгортання
DEPLOY = r'''
digraph G {
  rankdir=LR; nodesep=0.5; ranksep=1.1; forcelabels=true;
  node [shape=box3d, fontname="%F", fontsize=10.5, color="#33475b", style=filled, fillcolor="#ffffff"];
  edge [fontname="%F", fontsize=9.5, color="#33475b"];
  subgraph cluster_ot { label="Мережа OT (цех)"; fontname="%F"; style="rounded,dashed";
    r1 [label="Робот №1\nконтролер KR C4"]; r2 [label="Робот №2\nконтролер R-30iB"];
    sw [label="Керований комутатор\n(SPAN-порт)"]; }
  subgraph cluster_dmz { label="Сегмент безпеки (DMZ)"; fontname="%F"; style="rounded,dashed";
    gw [label="Шлюз збору даних\n(адаптери, мережевий сенсор)"];
    srv [label="Сервер RobotGuard\nPython 3, FastAPI, Uvicorn\nSQLite / PostgreSQL"]; }
  subgraph cluster_it { label="Мережа підприємства"; fontname="%F"; style="rounded,dashed";
    op [label="АРМ оператора\nвеббраузер"]; sec [label="АРМ інженера з безпеки\nвеббраузер"]; }
  r1 -> sw; r2 -> sw; sw -> gw;
  r1 -> gw [label="телеметрія, журнали\n(OPC UA / файли)"]; gw -> srv [label="HTTPS, X-API-Key"];
  op -> srv [label="HTTPS"]; sec -> srv [label="HTTPS"];
  srv -> sw [label="команда ізоляції порту\n(через API комутатора)", style=dashed];
}
'''.replace("%F", FONT)


# ---------------------------------------------------------------- 7 діаграма прецедентів
def actor(ax, x, y, name):
    ax.add_patch(plt.Circle((x, y + 0.42), 0.12, fill=False, lw=1.4, color="#33475b"))
    ax.plot([x, x], [y + 0.30, y - 0.05], color="#33475b", lw=1.4)
    ax.plot([x - 0.2, x + 0.2], [y + 0.18, y + 0.18], color="#33475b", lw=1.4)
    ax.plot([x, x - 0.17], [y - 0.05, y - 0.35], color="#33475b", lw=1.4)
    ax.plot([x, x + 0.17], [y - 0.05, y - 0.35], color="#33475b", lw=1.4)
    ax.text(x, y - 0.52, name, ha="center", va="top", fontsize=10, fontfamily=FONT)


def usecase():
    fig, ax = plt.subplots(figsize=(13, 9.2))
    ax.set_xlim(0, 13); ax.set_ylim(0, 9.4); ax.axis("off")
    ax.add_patch(Rectangle((2.3, 0.2), 8.4, 9.0, fill=False, lw=1.3, color="#33475b"))
    ax.text(6.5, 8.98, "Інформаційна система RobotGuard", ha="center", fontsize=11.5,
            fontweight="bold", fontfamily=FONT)
    uc = {
        "UC1": (4.4, 8.25, "UC1 Переглянути стан\nробота й ризики"),
        "UC2": (4.4, 7.25, "UC2 Розглянути\nінцидент"),
        "UC3": (4.4, 6.25, "UC3 Подати запит на\nзміну ресурсу"),
        "UC4": (8.6, 7.25, "UC4 Перевірити права\nі рівень загрози (3.9)"),
        "UC5": (4.4, 5.15, "UC5 Вести реєстр\nресурсів і суб'єктів"),
        "UC6": (4.4, 4.15, "UC6 Налаштувати\nпараметри моделі"),
        "UC7": (4.4, 3.15, "UC7 Перевірити цілісність\nжурналу, звіти"),
        "UC8": (8.6, 4.2, "UC8 Передати\nтелеметрію"),
        "UC9": (8.6, 2.65, "UC9 Виявити атаку,\nоцінити стадію й ризик"),
        "UC10": (8.6, 1.05, "UC10 Виконати\nзахисні дії"),
        "UC11": (8.6, 5.75, "UC11 Автентифікувати\nджерело даних"),
    }
    for k, (x, y, t) in uc.items():
        ax.add_patch(Ellipse((x, y), 3.3, 0.82, fill=True, fc="#eef4fb", ec="#33475b", lw=1.2))
        ax.text(x, y, t, ha="center", va="center", fontsize=9.5, fontfamily=FONT)
    acts = {"op": (1.0, 7.4, "Оператор"), "eng": (1.0, 5.6, "Інженер-\nпрограміст"),
            "sec": (1.0, 3.7, "Інженер з\nбезпеки"), "adm": (1.0, 1.7, "Адміністратор"),
            "rob": (12.0, 3.4, "Контролер\nробота")}
    for k, (x, y, n) in acts.items():
        actor(ax, x, y, n)

    def link(a, u, dx=0.25):
        ax2, ay = acts[a][0], acts[a][1] + 0.15
        ux, uy = uc[u][0], uc[u][1]
        sx = ax2 + (dx if ux > ax2 else -dx)
        ex = ux - 1.65 if ux > ax2 else ux + 1.65
        ax.plot([sx, ex], [ay, uy], color="#33475b", lw=0.9)
    for a, us in (("op", ["UC1", "UC2"]), ("eng", ["UC1", "UC3"]),
                  ("sec", ["UC1", "UC2", "UC3", "UC5", "UC6", "UC7"]), ("adm", ["UC5", "UC7"]),
                  ("rob", ["UC8", "UC10"])):
        for u in us:
            link(a, u)

    def dep(u1, u2, kind):
        x1, y1 = uc[u1][0], uc[u1][1]; x2, y2 = uc[u2][0], uc[u2][1]
        if x1 < x2:
            x1 += 1.65; x2 -= 1.65
        else:
            y1 -= 0.41; y2 += 0.41
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="->", ls="--", color="#33475b", lw=0.9))
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.12, f"«{kind}»", ha="center", fontsize=8.5,
                fontfamily=FONT, color="#555")
    def vdep(u_from, u_to, kind):
        x, y1 = uc[u_from][0], uc[u_from][1]; y2 = uc[u_to][1]
        s1 = 0.41 if y2 > y1 else -0.41
        ax.annotate("", xy=(x, y2 - s1), xytext=(x, y1 + s1),
                    arrowprops=dict(arrowstyle="->", ls="--", color="#33475b", lw=0.9))
        ax.text(x + 0.12, (y1 + y2) / 2, f"«{kind}»", fontsize=8.5, fontfamily=FONT,
                color="#555", va="center")
    dep("UC3", "UC4", "include")
    vdep("UC8", "UC11", "include")
    vdep("UC8", "UC9", "include")
    vdep("UC10", "UC9", "extend")
    fig.savefig(os.path.join(OUT, "usecase.png"), dpi=200, bbox_inches="tight")
    plt.close(fig)


def loop():
    """Замкнений контур «нападник — захисник» (кресленик)."""
    from matplotlib.patches import FancyArrowPatch
    fig, ax = plt.subplots(figsize=(12, 7))
    ax.set_xlim(0, 12); ax.set_ylim(0, 7); ax.axis("off")
    B = {
        "A": (2.0, 6.0, "Нападник\na(t+1) ~ P(a(t), u(t), x(t))", "#fde5d6"),
        "X": (6.0, 6.0, "Стан системи x(t)\nстадія атаки, стан робота", "#f4f4f4"),
        "O": (10.0, 6.0, "Спостереження\ny(t) = b(t) + δ(a(t)) + ν(t)", "#eaf2fb"),
        "D": (10.0, 3.5, "Виявлення: MCUSUM\nабо байєсівський фільтр", "#eaf2fb"),
        "Z": (10.0, 1.0, "Індикатор інциденту z(t)\n(до рішення оператора)", "#f1effc"),
        "U": (6.0, 1.0, "Політика захисту\nu(t+1) = u(t) + η(z(t) − u(t))", "#e8f7f2"),
        "P": (2.0, 1.0, "Контроль змін (3.9)\ni(s) ≥ i(o)  і  u(t) < u*(o)", "#e8f7f2"),
    }
    W, H = 3.3, 1.0
    for k, (x, y, t, c) in B.items():
        ax.add_patch(FancyBboxPatch((x - W / 2, y - H / 2), W, H, boxstyle="round,pad=0.05,rounding_size=0.15",
                                    fc=c, ec="#33475b", lw=1.3))
        ax.text(x, y, t, ha="center", va="center", fontsize=11, fontfamily=FONT)

    def arr(p, q, label="", dashed=False, color="#33475b", rad=0.0, off=(0, 0.18)):
        a = FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=14, lw=1.4, color=color,
                            ls="--" if dashed else "-", connectionstyle=f"arc3,rad={rad}")
        ax.add_patch(a)
        if label:
            ax.text((p[0] + q[0]) / 2 + off[0], (p[1] + q[1]) / 2 + off[1], label, ha="center",
                    fontsize=10, fontfamily=FONT, color=color)
    arr((3.65, 6.0), (4.35, 6.0), "дії")
    arr((7.65, 6.0), (8.35, 6.0))
    arr((10.0, 5.5), (10.0, 4.0), "y(t)", off=(0.35, 0))
    arr((10.0, 3.0), (10.0, 1.5), "тривога", off=(0.55, 0))
    arr((8.35, 1.0), (7.65, 1.0))
    arr((4.35, 1.0), (3.65, 1.0), "u(t)")
    arr((6.0, 1.5), (2.6, 5.5), dashed=True)
    arr((2.0, 1.5), (5.4, 5.5), dashed=True)
    ax.text(5.15, 2.35, "уповільнення\np_k(1 − γu)", fontsize=10, fontfamily=FONT, color="#33475b", ha="left")
    ax.text(2.75, 2.35, "блокування\nзмін", fontsize=10, fontfamily=FONT, color="#33475b", ha="right")
    arr((8.35, 3.5), (2.2, 5.5), "розрив сеансу", dashed=True, color="#c0392b", rad=-0.12, off=(0.6, 0.55))
    fig.savefig(os.path.join(OUT, "loop.png"), dpi=200, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    dot("structure", STRUCT); dot("markov", MARKOV); loop()
    dot("er", ER); dot("algorithm", ALGO); dot("deployment", DEPLOY)
    usecase()
    print(sorted(os.listdir(OUT)))
