"""
Высокоуровневое редактирование WZA («Пример 1» из задания, автоматизировано).

Надёжный путь создания собственных файлов по заданию — правка уже созданного
системой WZA: меняем нужные поля и пересчитываем MD5. Все функции возвращают
новый WzaFile (исходный не мутируется) либо работают inplace по флагу.
"""
from __future__ import annotations

import copy
from typing import Iterable, List, Tuple

from .format import WzaFile, ScanEntity
from .reader import load
from .writer import serialize, save


def _clone(f: WzaFile) -> WzaFile:
    return copy.deepcopy(f)


def set_power(f: WzaFile, watts: float, inplace: bool = False) -> WzaFile:
    """Задать мощность лазера (Вт) для всех сканирующих сущностей."""
    g = f if inplace else _clone(f)
    for e in g.entities:
        e.power = float(watts)
    return g


def set_speed(f: WzaFile, mm_s: float, inplace: bool = False) -> WzaFile:
    """Задать скорость сканирования (мм/с) для всех сущностей."""
    g = f if inplace else _clone(f)
    for e in g.entities:
        e.speed = float(mm_s)
    return g


def set_beam(f: WzaFile, mm: float, inplace: bool = False) -> WzaFile:
    g = f if inplace else _clone(f)
    for e in g.entities:
        e.beam = float(mm)
    return g


def set_param(f: WzaFile, pid: int, value, inplace: bool = False) -> WzaFile:
    """Изменить параметр PT0MS по id (напр. задержки 3000/3010/3020)."""
    g = f if inplace else _clone(f)
    g.set_param(pid, value)
    return g


def replace_trajectory(
    f: WzaFile,
    points: Iterable[Tuple[float, float]],
    entity_index: int = 0,
    inplace: bool = False,
) -> WzaFile:
    """Заменить траекторию (полилинию) одной сущности, сохранив её параметры."""
    g = f if inplace else _clone(f)
    g.entities[entity_index].points = [(float(x), float(y)) for x, y in points]
    return g


def patch_file(src: str, dst: str, **changes) -> WzaFile:
    """
    Прочитать src, применить изменения, записать dst с корректным MD5.

    Поддерживаемые ключи: power, speed, beam, points (для entity 0),
    param={id: value}, meta={key: value}, name, layer_thickness.
    """
    f = load(src)
    if 'power' in changes:
        set_power(f, changes['power'], inplace=True)
    if 'speed' in changes:
        set_speed(f, changes['speed'], inplace=True)
    if 'beam' in changes:
        set_beam(f, changes['beam'], inplace=True)
    if 'points' in changes:
        replace_trajectory(f, changes['points'], inplace=True)
    for pid, val in changes.get('param', {}).items():
        f.set_param(pid, val)
    for key, val in changes.get('meta', {}).items():
        f.set_meta(key, val)
    if 'name' in changes:
        f.name = changes['name']
    if 'layer_thickness' in changes:
        f.layer_thickness = changes['layer_thickness']
    save(f, dst)
    return f