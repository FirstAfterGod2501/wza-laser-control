"""
Сравнение двух WZA файлов на уровне полей.

Поддерживает рабочий процесс из Задачи I: генерируем серию файлов с разным
параметром/траекторией и смотрим, какие поля меняются -> так восстанавливаем
смысл неизвестных параметров.
"""
from __future__ import annotations

from typing import List

from .format import WzaFile
from .reader import load


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.6g}"
    return repr(v)


def diff(a: WzaFile, b: WzaFile) -> List[str]:
    """Вернуть список человекочитаемых различий (пустой, если файлы равны)."""
    out: List[str] = []

    def cmp(label, x, y):
        if x != y:
            out.append(f"{label}: {_fmt(x)}  ->  {_fmt(y)}")

    cmp("version", a.version, b.version)
    cmp("name", a.name, b.name)
    cmp("unknown_double", a.unknown_double, b.unknown_double)
    cmp("unknown_u16", a.unknown_u16, b.unknown_u16)
    cmp("layer_thickness", a.layer_thickness, b.layer_thickness)
    cmp("count_a", a.count_a, b.count_a)
    cmp("count_b", a.count_b, b.count_b)
    cmp("count_c", a.count_c, b.count_c)
    cmp("layer_name", a.layer_name, b.layer_name)
    cmp("notes", a.notes, b.notes)
    cmp("slice_zero", a.slice_zero, b.slice_zero)

    # PT0MS параметры (по id)
    pa = {p.id: p for p in a.params}
    pb = {p.id: p for p in b.params}
    for pid in sorted(set(pa) | set(pb)):
        if pid not in pa:
            out.append(f"param[{pid}] ({pb[pid].name}): добавлен = {_fmt(pb[pid].value)}")
        elif pid not in pb:
            out.append(f"param[{pid}] ({pa[pid].name}): удалён")
        else:
            x, y = pa[pid], pb[pid]
            if x.type != y.type:
                out.append(f"param[{pid}] ({x.name}): тип {x.type} -> {y.type}")
            if x.value != y.value:
                out.append(f"param[{pid}] ({x.name}): {_fmt(x.value)}  ->  {_fmt(y.value)}")

    # META
    ma = {m.key: m.value for m in a.meta}
    mb = {m.key: m.value for m in b.meta}
    for k in sorted(set(ma) | set(mb)):
        if k not in ma:
            out.append(f"meta[{k!r}]: добавлен = {mb[k]!r}")
        elif k not in mb:
            out.append(f"meta[{k!r}]: удалён")
        elif ma[k] != mb[k]:
            out.append(f"meta[{k!r}]: {ma[k]!r}  ->  {mb[k]!r}")

    # Сканирующие сущности
    if len(a.entities) != len(b.entities):
        out.append(f"entities: число {len(a.entities)} -> {len(b.entities)}")
    for i, (ea, eb) in enumerate(zip(a.entities, b.entities)):
        cmp(f"entity[{i}].speed", ea.speed, eb.speed)
        cmp(f"entity[{i}].power", ea.power, eb.power)
        cmp(f"entity[{i}].beam", ea.beam, eb.beam)
        cmp(f"entity[{i}].entity_type", ea.entity_type, eb.entity_type)
        if ea.points != eb.points:
            out.append(
                f"entity[{i}].points: {len(ea.points)} точек -> {len(eb.points)} точек"
            )
            for j, (pt_a, pt_b) in enumerate(zip(ea.points, eb.points)):
                if pt_a != pt_b:
                    out.append(f"    point[{j}]: {pt_a} -> {pt_b}")
    return out


def diff_files(path_a: str, path_b: str) -> List[str]:
    return diff(load(path_a), load(path_b))


def byte_diff(raw_a: bytes, raw_b: bytes) -> List[int]:
    """Список offset'ов, где байты различаются (для сырого сравнения)."""
    n = min(len(raw_a), len(raw_b))
    idx = [i for i in range(n) if raw_a[i] != raw_b[i]]
    if len(raw_a) != len(raw_b):
        idx.append(-1)  # маркер разной длины
    return idx