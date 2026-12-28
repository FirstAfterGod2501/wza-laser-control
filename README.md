# wza-laser-control

Инструменты для прямого управления лазером **TRUMPF TruPrint 1000** (ПО TruTops
Print): обратный инжиниринг формата build-файлов **WZA** и генерация собственных
траекторий сканирования через **PySLM** — мощность, скорость, траектория.

Проект решает две задачи:

1. **Обратный инжиниринг WZA.** Структура файла восстановлена; написаны
   чтение / запись / правка / сравнение. Главное: последние 32 байта файла —
   это **MD5-хеш** тела (UPPERCASE hex ASCII), а не шифрование. Без его
   пересчёта файл не проходит верификацию в TruTops Print Viewer.
2. **Генерация траекторий (PySLM).** Пайплайн `STL → slicing → hatching → WZA`
   с кастомными стратегиями сканирования.

> Корректность формата проверена: разбор файла и запись обратно дают идентичные
> байты, а патч мощности пересчитывает MD5 так, что файл принимается Viewer.

---

## Возможности

- **`wza`** — ядро формата (только стандартная библиотека Python):
  - `info` — полный разбор файла (поля, параметры, векторы);
  - `verify` — проверка контрольной суммы MD5;
  - `patch` — правка мощности / скорости / диаметра луча / траектории /
    параметров PT0MS с автоматическим пересчётом MD5;
  - `diff` — сравнение двух файлов по полям (+ сырые byte-offset'ы).
- **`pyslm_pipeline`** — STL → послойное разбиение → штриховка → WZA:
  - стратегии: `standard`, `sinusoidal` (кастомная), `island`, `stripe`;
  - превью траекторий в PNG;
  - экспорт через шаблон (машинные параметры берутся из готового WZA).
- **`scan_plan.py`** — генератор offline scan-plan в CSV с per-region
  параметрами (мощность/скорость по зонам, слоям, contour/hatch).

## Установка

```bash
# ядро WZA работает без зависимостей (Python >= 3.9)
# для пайплайна PySLM:
python3 -m pip install -r requirements.txt
```

> PySLM устанавливается из пакета PyPI **`PythonSLM`** (импорт `import pyslm`).

## Быстрый старт

```bash
# проверка контрольной суммы
python3 -m wza.cli verify build.wza

# полный разбор файла
python3 -m wza.cli info build.wza

# поменять мощность и скорость (MD5 пересчитается автоматически)
python3 -m wza.cli patch in.wza out.wza --power 180 --speed 1000

# заменить траекторию (точки X,Y; параметры лазера сохраняются)
python3 -m wza.cli patch in.wza out.wza --points -2,0 --points 2,0

# suspected задержки (skywriting / laser on-off) — параметры PT0MS
python3 -m wza.cli patch in.wza out.wza --param 3000=200 --param 3010=120

# сравнить два файла: что именно изменилось
python3 -m wza.cli diff base.wza variant.wza --bytes
```

Из Python:

```python
import wza
from wza import patch

f = wza.load("build.wza")
print(f.power, f.speed, f.entities[0].points)

g = patch.set_power(f, 180.0)   # новый объект, исходник не мутируется
wza.save(g, "out.wza")          # MD5 пересчитан автоматически
```

## Пайплайн PySLM (STL → WZA)

```bash
# стандартная штриховка, свои мощность/скорость
python3 -m pyslm_pipeline.stl_to_wza model.stl --out job.wza \
    --template template.wza --strategy standard \
    --power 180 --speed 1000 --hatch-distance 0.1 --preview paths.png

# синусоидальная стратегия (кастомный SinusoidalHatcher)
python3 -m pyslm_pipeline.stl_to_wza model.stl --out job.wza \
    --template template.wza --strategy sinusoidal \
    --amplitude 0.5 --wavelength 2.0 --preview paths.png
```

Как это работает:
1. `Part.setGeometry(trimesh.load(stl))` — импорт STL **с сохранением координат**
   (деталь уже ориентирована и размещена на платформе, напр. в Magics).
2. `part.getVectorSlice(z)` — послойное разбиение.
3. `Hatcher.hatch(contours)` — контуры + штриховка. Кастомные стратегии — через
   переопределение `generateHatching` (см. `pyslm_pipeline/hatchers.py`).
4. `export.export_layer(...)` — конвертация в WZA **на основе шаблона**:
   машинные параметры PT0MS/META сохраняются, заменяются траектории и параметры
   лазера (`BuildStyle.laserPower/Speed/Focus`).

`--template` — любой WZA, созданный системой (источник машинных параметров).
Экспорт через шаблон — надёжный путь: гарантирует наличие всех требуемых
машинных полей.

## Кратко о формате WZA

Все многобайтовые числа — **Little Endian**; строки — null-terminated.

```
[0x00] магия "SiAMODeL" | версия (u32) | размер model-блока (u32)
  MODEL: имя | f64(?) | 2 байта(?) | PT0MS-параметры | META |
         толщина слоя (f32) | счётчики | имя слоя | заметки
  SLICE: заголовки "SLC4…" "WRZ…" | размер payload | сканирующие сущности
[последние 32 байта] MD5(body) — UPPERCASE hex ASCII
```

Сканирующая сущность (блок `WRZ`) — поля с однобуквенными тегами:

| Тег | Тип | Смысл |
|----:|-----|-------|
| `S` | f32 | скорость сканирования, мм/с |
| `P` | f32 | **мощность лазера, Вт** |
| `F` | f32 | диаметр луча / фокус, мм |
| `G` | u32 | Entity Type |
| `M` | u32 | число точек полилинии |
| — | M×(f32 x, f32 y) | координаты точек, мм |

Параметры PT0MS: `[u32 id][u8 type][value]`, типы: `01` bool, `02` u32,
`04` float64, `05` cstring. META: `[cstr key][u8 type=05][cstr value]`.

> ❓ Часть полей пока не расшифрована (неизвестный f64, счётчики, заголовки
> SLC4/WRZ, смысл параметров PT0MS). **Фрейминг множества векторов и множества
> слоёв не подтверждён** — генератор пишет гипотезу (самодостаточные сущности
> `S/P/F/G/M+точки` на вектор, один слой).

## Дальнейшая расшифровка (метод diff)

Смысл неизвестных параметров (особенно задержек) и фрейминг multi-vector /
multi-layer восстанавливаются так:

1. На ПК с TruTops сгенерировать **серию WZA**, меняя по одному параметру
   (мощность, скорость, задержки, угол, шаг, число векторов/слоёв…).
2. Сравнить попарно: `python3 -m wza.cli diff base.wza variant.wza --bytes` —
   инструмент покажет, какие поля и байты изменились.
3. Сопоставить параметр ↔ байты и уточнить модель в `wza/format.py`.

## ⚠️ Ограничения и безопасность

- **Перед печатью** обязательно открыть сгенерированный файл в TruTops Print
  Viewer и проверить траекторию/параметры, затем валидировать на машине.
  Надёжный путь для печати сейчас — правка готовых файлов (`patch`).
- Управление реальным лазером и металлической AM-установкой **опасно**:
  неверные мощность/скорость/траектория могут повредить оборудование или
  создать угрозу. Все файлы проверяйте в Viewer и согласуйте с оператором.

## Структура проекта

```
wza/                  ядро формата (stdlib): format / reader / writer / patch / diff / cli
pyslm_pipeline/       PySLM: hatchers / export / stl_to_wza
scan_plan.py          генератор CSV scan-plan с per-region параметрами
tests/test_wza.py     автономные тесты (round-trip, патч, diff, MD5)
```

## Тесты

```bash
python3 tests/test_wza.py        # или: python3 -m pytest tests/ -v
```

## Источники

- PySLM: https://pyslm.readthedocs.io (пакет PyPI `PythonSLM`)
- Диссертация Luke Parry, гл. 5: https://repository.nottingham.ac.uk/handle/123456789/28136
- Кастомные стратегии: https://lukeparry.uk/custom-scan-strategy-sinusoidal-scanning ,
  https://lukeparry.uk/custom-island-scan-strategies
- Статьи: https://doi.org/10.1016/j.addma.2017.02.002 ,
  https://doi.org/10.1016/j.addma.2020.101588 ,
  https://doi.org/10.1016/j.addma.2023.103432 ,
  https://doi.org/10.1016/j.addma.2021.102116