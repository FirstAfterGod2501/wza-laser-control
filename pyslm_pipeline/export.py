"""Конвертер геометрии PySLM (Layer / BuildStyle) в формат WZA."""
from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np
from pyslm import geometry

import wza
from wza.format import ScanEntity, WzaFile


def layer_to_entities(
    layer: geometry.Layer,
    power: float,
    speed: float,
    beam: float,
    entity_type: int = 2000,
    contour_entity_type: Optional[int] = None,
    offset: Tuple[float, float] = (0.0, 0.0),
) -> List[ScanEntity]:
    """
    Преобразовать слой PySLM в список сканирующих сущностей WZA.

    HatchGeometry.coords — массив (2N, 2): каждая пара строк = один вектор.
    ContourGeometry.coords — (M, 2): полилиния контура.
    """
    ox, oy = offset
    entities: List[ScanEntity] = []
    for lg in layer.geometry:
        coords = np.asarray(lg.coords, dtype=float)
        if isinstance(lg, geometry.HatchGeometry):
            for i in range(0, len(coords) - 1, 2):
                p0 = (float(coords[i, 0]) + ox, float(coords[i, 1]) + oy)
                p1 = (float(coords[i + 1, 0]) + ox, float(coords[i + 1, 1]) + oy)
                entities.append(ScanEntity(speed, power, beam, entity_type, [p0, p1]))
        elif isinstance(lg, geometry.ContourGeometry):
            pts = [(float(x) + ox, float(y) + oy) for x, y in coords]
            entities.append(ScanEntity(speed, power, beam,
                                       contour_entity_type or entity_type, pts))
        # PointsGeometry (точечная экспозиция) пока не поддержана форматом WZA-образца
    return entities


def export_layer(
    layer: geometry.Layer,
    template_path: str,
    out_path: str,
    build_style: Optional[geometry.BuildStyle] = None,
    power: Optional[float] = None,
    speed: Optional[float] = None,
    beam: Optional[float] = None,
    name: Optional[str] = None,
    layer_thickness: Optional[float] = None,
    layer_name: Optional[str] = None,
    offset: Tuple[float, float] = (0.0, 0.0),
    entity_type: int = 2000,
) -> WzaFile:
    """
    Экспортировать один слой в WZA на основе шаблона.

    Параметры лазера берутся из build_style (приоритет) либо из явных
    power/speed/beam, либо наследуются от шаблона. Траектории заменяются
    полностью; машинные параметры PT0MS/META шаблона сохраняются.
    """
    f = wza.load(template_path)
    tmpl_e = f.entities[0] if f.entities else ScanEntity()
    if build_style is not None:
        power = build_style.laserPower if power is None else power
        speed = build_style.laserSpeed if speed is None else speed
        beam = build_style.laserFocus if beam is None else beam
    power = tmpl_e.power if power is None else power
    speed = tmpl_e.speed if speed is None else speed
    beam = tmpl_e.beam if beam is None else beam

    f.entities = layer_to_entities(layer, power, speed, beam,
                                   entity_type=entity_type, offset=offset)
    if name is not None:
        f.name = name
        f.set_meta("Build Strategy Part 0", name)
    if layer_thickness is not None:
        f.layer_thickness = float(layer_thickness)
    if layer_name is not None:
        f.layer_name = layer_name
    wza.save(f, out_path)
    return f


def slice_part(part, layer_thickness: float, z_start: Optional[float] = None,
               z_end: Optional[float] = None) -> List[Tuple[float, list]]:
    """
    Послойное разбиение STL (part.getVectorSlice). Возвращает [(z, contours)].
    Координаты сохраняются как в STL (деталь уже ориентирована/размещена в Magics).
    """
    bb = part.boundingBox  # [minx,miny,minz, maxx,maxy,maxz]
    z0 = bb[2] if z_start is None else z_start
    z1 = bb[5] if z_end is None else z_end
    out = []
    z = z0 + layer_thickness / 2.0
    while z < z1:
        sl = part.getVectorSlice(z)
        if sl:
            out.append((z, sl))
        z += layer_thickness
    return out