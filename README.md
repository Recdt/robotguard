# RobotGuard — інформаційна система захисту критичних ресурсів промислового робота

Прототип до магістерської дисертації (КПІ ім. Ігоря Сікорського, ІК-52мп, Чопик М. С.).

## Склад
- `robotguard/` — математична модель: марковська модель атаки, адаптивний (M)CUSUM, байєсівський фільтр стадій, комбінований детектор, оцінка ризику, правило контролю змін (Біба + рівень загрози), моделі нападника; `legacy.py` — прототип з переддипломної практики.
- `app/` — FastAPI-сервер, SQLite (журнал із ланцюжком хешів SHA-256), вебпанель оператора (`app/static`).
- `experiments/run_all.py` — обчислювальні експерименти E1–E14 (результати в `results/*.json`, графіки в `results/figures`).
- `scripts/demo.py` — демонстраційний сценарій і знімки екрана (`results/screens`); `scripts/diagrams.py` — діаграми.
- `tests/` — 43 автотести (pytest), покриття 94 %.

## Запуск
```bash
pip install -r requirements.txt
python -m pytest --cov=robotguard --cov=app     # тести
python experiments/run_all.py                  # усі експерименти (довго, ~1 год)
python experiments/run_all.py e2 e5            # лише вибрані експерименти
uvicorn app.main:app --port 8000               # сервер; панель: http://localhost:8000, API: /docs
                                               # у панелі — кнопка «Запустити демо-атаку»
python -m playwright install chromium          # один раз, для знімків екрана
python scripts/demo.py                         # демо + знімки екрана
python scripts/diagrams.py                     # діаграми (потрібен Graphviz: https://graphviz.org/download/)
python scripts/startup_calc.py                 # економічні розрахунки розділу 6
```

Команди виконуються з кореня проєкту (теки `robotguard`). На Windows замість шрифту Liberation Serif автоматично використовується Times New Roman.
