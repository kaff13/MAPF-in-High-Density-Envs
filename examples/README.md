# Готовые примеры

В каждом каталоге есть `input.hd` и ожидаемый `output.json`. Для контрольных входов файл `id.txt` содержит исходный идентификатор. Воспроизведение из корня проекта после `make`

```bash
build/transit examples/intro/input.hd > build/intro.json
python3 tools/validate.py examples/intro/input.hd build/intro.json
python3 visualization/view.py examples/intro/input.hd build/intro.json build/intro.html
```

| Пример | Сетка | Цели | Makespan Transit | Что проверить |
|---|---|---:|---:|---|
| [intro](intro) | 8×8 | 2 | 15 | Правила движения, учебный вход вне бенчмарка |
| [small](small) | 14×7 | 2 | 38 | PHANS завершает тот же вход за 44 такта, рядом лежит `phans.json` |
| [warehouse](warehouse) | 48×48 | 16 | 69 | Стеллажи и подвод пустот |
| [large](large) | 144×144 | 48 | 294 | Более крупный пример для проверки масштабирования |

Для сравнения двух траекторий передайте план PHANS последним аргументом

```bash
python3 visualization/view.py examples/small/input.hd examples/small/output.json build/pair.html examples/small/phans.json
```

В файлах агенты нумеруются с нуля. В демонстрации для удобства зрителя первый агент обозначен единицей.
