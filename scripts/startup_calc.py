"""Економічні розрахунки стартап-проєкту RobotGuard (розділ 6).

Усі вхідні припущення зібрано в INPUT; результати записуються в startup.json
і використовуються в тексті розділу та на рисунках.
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "startup")
os.makedirs(OUT, exist_ok=True)
import logging
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # тихий підбір запасного шрифту
plt.rcParams.update({"font.family": ["Liberation Serif", "Times New Roman", "DejaVu Serif"], "font.size": 12})

USD = 45.50          # курс НБУ на 11.11.2026, грн/дол.
EUR = 51.08          # курс НБУ на 11.11.2026, грн/євро

INPUT = dict(
    price_robot_year=12000,      # грн за робот на рік (підписка)
    impl_fee=30000,             # грн, впровадження та калібрування на одного клієнта
    pilot_fee=15000,            # грн, пілотний проєкт (50 % вартості впровадження)
    robots_per_client=10,       # середня кількість роботів у клієнта першого року
    var_per_client=8000,        # грн, виїзд інженера, пусконалагодження (на нового клієнта)
    var_per_robot_month=60,     # грн, підтримка, оновлення моделей атак (на робот-місяць)
    partner_share=0.5,          # частка продажів через інтеграторів
    partner_commission=0.15,    # комісія інтегратора від доходу таких продажів
    tax_rate=0.05,              # єдиний податок, 3 група (ТОВ без ПДВ)
    discount=0.25,              # ставка дисконтування для NPV
)

# --- стартові витрати (I0), грн
STARTUP = [
    ("Розроблення MVP: адаптери даних KUKA, FANUC, ABB, інсталятор, документація (оплата команди, міс. 1–3)",
     (60000 + 118300) * 3),
    ("Оренда часу на навчальному/партнерському роботизованому стенді (3 міс.)", 3 * 15000),
    ("Зовнішній тест на проникнення та аудит коду продукту", 60000),
    ("Реєстрація торговельної марки (збори та послуги патентного повіреного, оцінка)", 15000),
    ("Обладнання: 2 робочі станції, керований комутатор із дзеркалюванням портів", 2 * 55000 + 20000),
    ("Створення сайту (лендингу) і первинного маркетингового контенту", 25000 + 15000),
    ("Реєстрація ТОВ, договори, NDA-шаблони (юридичні послуги)", 15000),
]

# --- постійні витрати з 4-го місяця, грн/міс.
FIXED = [
    ("Засновник, керівник продукту і розробки", 60000),
    ("Розробник Python (рівень Middle)", 118300),
    ("Менеджер з розвитку бізнесу (часткова зайнятість)", 45000),
    ("Коворкінг, 3 робочі місця", 13500),
    ("Програмне забезпечення та онлайн-сервіси", 5000),
    ("Бухгалтерські та юридичні послуги", 6000),
    ("Просування: галузеві заходи, контент, реклама", 15000),
    ("Відрядження до клієнтів", 8000),
]

# нові клієнти за місяцями першого року (пілоти — міс. 4–6, оплата з міс. 7)
PILOTS = {5: 3}
NEW_PAID = {7: 3, 8: 1, 9: 1, 10: 2, 11: 1, 12: 2}

# прогноз на 3 роки: нові платні клієнти за рік і середня кількість роботів
YEARS = [
    dict(year=2027, new=None),                         # рахується помісячно
    dict(year=2028, new=30, robots=12, fixed_mult=1.5),  # +1 інженер впровадження, вихід на ринок Польщі
    dict(year=2029, new=50, robots=14, fixed_mult=2.0),  # +інженер, +менеджер у Польщі
    dict(year=2030, new=60, robots=14, fixed_mult=2.4),
    dict(year=2031, new=70, robots=14, fixed_mult=2.8),
]


def month_model():
    p = INPUT
    fixed_m = sum(v for _, v in FIXED)
    clients = 0
    rows = []
    for m in range(1, 13):
        new = NEW_PAID.get(m, 0)
        clients += new
        robots = clients * p["robots_per_client"]
        sub = robots * p["price_robot_year"] / 12
        impl = new * p["impl_fee"] + PILOTS.get(m, 0) * p["pilot_fee"]
        rev = sub + impl
        fixed = fixed_m if m >= 4 else 0       # міс. 1–3 входять до стартових витрат
        var = ((new + PILOTS.get(m, 0)) * p["var_per_client"] + robots * p["var_per_robot_month"]
               + rev * p["partner_share"] * p["partner_commission"])
        tax = rev * p["tax_rate"]
        rows.append(dict(m=m, new=new, clients=clients, robots=robots, rev=rev, fixed=fixed, var=var,
                         tax=tax, profit=rev - fixed - var - tax))
    return rows


def main():
    p = INPUT
    I0 = sum(v for _, v in STARTUP)
    fixed_m = sum(v for _, v in FIXED)
    months = month_model()
    R = sum(r["rev"] for r in months)
    F = sum(r["fixed"] for r in months)
    V = sum(r["var"] for r in months)
    T = sum(r["tax"] for r in months)
    P = R - F - V - T
    E = P - I0
    roi = E / I0 * 100
    tb1 = R * F / (R - V) if R > V else None

    # беззбитковість у кількості роботів (повний рік роботи, без разових платежів)
    var_robot_year = p["var_per_robot_month"] * 12 + p["price_robot_year"] * (
        p["partner_share"] * p["partner_commission"] + p["tax_rate"])
    be_robots = fixed_m * 12 / (p["price_robot_year"] - var_robot_year)

    def forecast(scale=1.0):
        ys = [dict(year=2027, rev=R, fixed=F, var=V, tax=T, profit=P, clients=months[-1]["clients"],
                   robots=months[-1]["robots"])]
        clients, robots = months[-1]["clients"], months[-1]["robots"]
        for y in YEARS[1:]:
            new = round(y["new"] * scale)
            start_robots = robots
            clients += new
            robots += new * y["robots"]
            avg_robots = (start_robots + robots) / 2
            rev = avg_robots * p["price_robot_year"] + new * p["impl_fee"]
            fixed = fixed_m * 12 * y["fixed_mult"]
            var = (new * p["var_per_client"] + avg_robots * 12 * p["var_per_robot_month"]
                   + rev * p["partner_share"] * p["partner_commission"])
            # понад ліміт доходу 3 групи (1167 МЗП ≈ 10,1 млн грн) — загальна система, податок на прибуток 18 %
            if rev <= 1167 * 8647:
                tax = rev * p["tax_rate"]
            else:
                tax = max(0.0, rev - fixed - var) * 0.18
            ys.append(dict(year=y["year"], rev=rev, fixed=fixed, var=var, tax=tax,
                           profit=rev - fixed - var - tax, clients=clients, robots=robots))
        cf_ = [-I0] + [y_["profit"] for y_ in ys]
        cum_, pb = 0, None
        for k, c in enumerate(cf_):
            prev = cum_
            cum_ += c
            if pb is None and k > 0 and cum_ >= 0:
                pb = k - 1 + (-prev) / c
        npv_ = sum(c / (1 + p["discount"]) ** k for k, c in enumerate(cf_))
        return ys, cf_, pb, npv_

    years, cf, payback, npv = forecast()
    _, _, payback_low, npv_low = forecast(2 / 3)
    cumlist = []
    s = 0
    for c in cf:
        s += c
        cumlist.append(s)

    # обсяг ринку
    market = dict(
        pam_robots=5_000_000, pam_v_usd=300,
        tam_robots=712_000, tam_v_usd=300,
        sam_robots=26_400 + 3_000, sam_v=p["price_robot_year"],
        som_share=years[2]["robots"] / (26_400 + 3_000),
    )
    market["pam"] = market["pam_robots"] * market["pam_v_usd"] * USD
    market["tam"] = market["tam_robots"] * market["tam_v_usd"] * USD
    market["sam"] = market["sam_robots"] * market["sam_v"]
    market["som"] = years[2]["robots"] * p["price_robot_year"]

    # параметричний метод: Claroty, 300 дол./пристрій/рік
    params = [("Виявлення атак, специфічних для роботів (стадії атаки, цілісність програм)", 0.30, 4, 9),
              ("Охоплення різнорідних пристроїв ОТ і протоколів", 0.20, 10, 4),
              ("Простота розгортання на малій дільниці", 0.15, 4, 8),
              ("Пояснюваність рішень і оцінка ризику в грошах", 0.15, 6, 9),
              ("Відомість бренду, підтримка, сертифікація", 0.20, 10, 3)]
    pa = sum(w * a for _, w, a, _ in params)
    ps = sum(w * s for _, w, _, s in params)
    analog = 300 * USD
    param_price = analog * ps / pa

    res = dict(USD=USD, EUR=EUR, input=p, I0=I0, startup=STARTUP, fixed=FIXED, fixed_m=fixed_m,
               months=months, R=R, F=F, V=V, T=T, P=P, E=E, roi=roi, tb1=tb1,
               var_robot_year=var_robot_year, be_robots=be_robots, years=years, cf=cf, cum=cumlist,
               npv=npv, payback=payback, payback_low=payback_low, npv_low=npv_low, deficit=-min(cumlist), market=market, params=params, pa=pa, ps=ps,
               analog=analog, param_price=param_price)
    json.dump(res, open(os.path.join(OUT, "startup.json"), "w"), ensure_ascii=False, indent=1)

    # ---------- рисунок: TAM/SAM/SOM
    fig, ax = plt.subplots(figsize=(6.5, 6.5))
    circles = [("PAM", market["pam"], 3.0, "#dbe5f1"), ("TAM", market["tam"], 2.3, "#b8cce4"),
               ("SAM", market["sam"], 1.3, "#95b3d7"), ("SOM", market["som"], 0.6, "#4f81bd")]
    for name, val, r, col in circles:
        ax.add_patch(plt.Circle((0, r - 3.0), r, color=col, ec="#1f3864", lw=1.2))
    labels = [("PAM — роботи у світі", market["pam"], 3.0), ("TAM — роботи ЄС-27", market["tam"], 2.3),
              ("SAM — Польща та Україна", market["sam"], 1.3), ("SOM — 2029 р.", market["som"], 0.6)]
    for t, v, r in labels:
        s_ = f"{v / 1e9:.1f} млрд грн" if v >= 1e9 else f"{v / 1e6:.1f} млн грн"
        y = 2 * r - 3.0 - (0.42 if r > 1 else 0.6)
        ax.text(0, y, f"{t}\n{s_}", ha="center", va="center", fontsize=11,
                color="white" if r < 1 else "black")
    ax.set_xlim(-3.2, 3.2); ax.set_ylim(-3.1, 3.1); ax.set_aspect("equal"); ax.axis("off")
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "market.png"), dpi=200); plt.close(fig)

    # ---------- рисунок: діаграма Ганта
    tasks = [("Передпосівна стадія: проблема, інтерв'ю з клієнтами", 0, 3, "#9bbb59"),
             ("Посівна: MVP, адаптери KUKA/FANUC/ABB, грант", 1, 4, "#9bbb59"),
             ("Пілотні впровадження (3 підприємства)", 4, 3, "#4f81bd"),
             ("Відповідність продукту ринку, перші продажі", 7, 6, "#4f81bd"),
             ("«Долина смерті»: IEC 62443-4-1, seed-раунд", 10, 6, "#c0504d"),
             ("Запуск продукту в Україні", 13, 6, "#f79646"),
             ("Зростання: вихід на ринок Польщі", 19, 6, "#8064a2"),
             ("Стадія ведення бізнесу", 25, 4, "#7f7f7f")]
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for i, (t, s, d, col) in enumerate(tasks):
        ax.barh(i, d, left=s, color=col, edgecolor="black", height=0.6)
        ax.barh(i, 1, left=s + d, color="white", edgecolor="black", hatch="///", height=0.6)
    miles = [(5, 1, "MVP"), (7, 2, "пілоти"), (13, 3, "10 клієнтів"), (16, 4, "seed"), (25, 6, "Польща")]
    for x, i, t in miles:
        ax.plot(x, i, marker="D", color="black", ms=7)
    ax.set_yticks(range(len(tasks))); ax.set_yticklabels([t[0] for t in tasks]); ax.invert_yaxis()
    ticks = list(range(0, 31, 3))
    names = ["12.26", "03.27", "06.27", "09.27", "12.27", "03.28", "06.28", "09.28", "12.28", "03.29", "06.29"]
    ax.set_xticks(ticks); ax.set_xticklabels(names); ax.set_xlim(0, 31)
    ax.grid(axis="x", ls=":", color="#999")
    ax.legend(handles=[Patch(facecolor="white", edgecolor="black", hatch="///", label="резерв часу"),
                       plt.Line2D([], [], marker="D", color="black", ls="", label="контрольна точка")],
              loc="upper center", bbox_to_anchor=(0.35, -0.16), ncol=2, fontsize=10, frameon=False)
    ax.set_xlabel("Місяць.рік")
    fig.savefig(os.path.join(OUT, "gantt.png"), dpi=200, bbox_inches="tight"); plt.close(fig)

    # ---------- рисунок: беззбитковість та накопичений грошовий потік
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.4), gridspec_kw=dict(wspace=0.3))
    n = range(0, 1601, 50)
    fixed_y = fixed_m * 12
    ax = axs[0]
    ax.plot(n, [k * p["price_robot_year"] / 1e6 for k in n], color="#1f77b4", lw=2, label="Дохід")
    ax.plot(n, [(fixed_y + k * var_robot_year) / 1e6 for k in n], color="#d62728", lw=2, label="Загальні витрати")
    ax.axhline(fixed_y / 1e6, color="#7f7f7f", ls="--", lw=1.2, label="Постійні витрати")
    ax.axvline(be_robots, color="black", ls=":", lw=1)
    ax.annotate(f"ТБ ≈ {be_robots:.0f} роботів", (be_robots + 330, fixed_y / 1e6 * 0.45), ha="center", fontsize=11,
                bbox=dict(fc="white", ec="none"))
    ax.set_xlabel("Кількість роботів під захистом"); ax.set_ylabel("млн грн на рік")
    ax.legend(fontsize=10, loc="upper left"); ax.grid(ls=":", color="#bbb"); ax.set_title("а)", loc="left")
    ax = axs[1]
    labels_y = ["Старт"] + [str(y["year"]) for y in years]
    ax.bar(labels_y, [c / 1e6 for c in cf], color=["#c0504d" if c < 0 else "#4f81bd" for c in cf],
           edgecolor="black", label="Грошовий потік за період")
    ax.plot(labels_y, [c / 1e6 for c in cumlist], color="black", marker="o", lw=2, label="Накопичений потік")
    ax.axhline(0, color="black", lw=0.8)
    ax.set_ylabel("млн грн"); ax.legend(fontsize=10, loc="upper left"); ax.grid(axis="y", ls=":", color="#bbb")
    ax.set_title("б)", loc="left")
    fig.savefig(os.path.join(OUT, "breakeven.png"), dpi=200, bbox_inches="tight"); plt.close(fig)

    print(json.dumps(dict(I0=I0, R=R, F=F, V=V, T=T, P=P, E=E, roi=roi, tb1=tb1, be_robots=be_robots,
                          years=[(y["year"], round(y["rev"]), round(y["profit"]), y["clients"], y["robots"])
                                 for y in years],
                          npv=npv, payback=payback, payback_low=payback_low, npv_low=npv_low, deficit=-min(cumlist), pa=pa, ps=ps, param_price=param_price,
                          market={k: (round(v) if isinstance(v, (int, float)) else v)
                                  for k, v in market.items()}), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
