"""
Модель данных формата WZA (TRUMPF TruPrint 1000 / TruTops Print).

Формат восстановлен методом обратного инжиниринга: разбор образцов -> правка полей
-> пересчёт контрольной суммы (раскладка полей — в комментариях reader.py/writer.py).

Все многобайтовые числа — Little Endian, если не указано иное.
Контрольная сумма: последние 32 байта файла = MD5 (UPPERCASE hex, ASCII)
всех предшествующих байт. Без корректной суммы файл не проходит верификацию
в TruTops Print Viewer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Tuple

# --- Константы заголовка / фрейминга (наблюдаемые в образцах) ---
MAGIC = b"SiAMODeL"          # 8 байт, сигнатура файла
FORMAT_VERSION = 2000        # u32 @0x08 (наблюдаемое значение)
PT0MS_TAG = b"PT0MS"         # 5 байт, "Part 0 Machine Settings" (гипотеза)
META_TAG = b"META"           # 4 байта, метаданные
SLC_HEADER = b"SLC4\x00\x00\x00"        # 7 байт, заголовок секции среза
WRZ_HEADER = b"WRZ\x00\x00\x00\x00"     # 7 байт, заголовок блока векторов
UNKNOWN_U16 = b"\x03\xe8"    # 2 байта @0x26 (возможно код машины 1000 BE)

# Типы значений параметров PT0MS
T_BOOL = 0x01   # 1 байт
T_U32 = 0x02    # u32
T_F64 = 0x04    # float64
T_STR = 0x05    # null-terminated string

# Теги полей сканирующего вектора (блок WRZ)
TAG_SPEED = ord('S')     # f32, скорость сканирования, мм/с
TAG_POWER = ord('P')     # f32, мощность лазера, Вт
TAG_BEAM = ord('F')      # f32, диаметр луча / фокус, мм
TAG_ENTITY = ord('G')    # u32, тип сущности (Entity Type, напр. 2000)
TAG_NPOINTS = ord('M')   # u32, число точек полилинии

# Известные/предполагаемые имена параметров PT0MS.
# Точное соответствие требует генерации множества образцов (Задача I).
# Помечено: confirmed — подтверждено скриншотом/значением; guess — гипотеза.
PARAM_NAMES = {
    1000: ("param_1000", "guess: возможно компенсация/шаг (0.01)"),
    1010: ("param_1010", "guess: (2.5)"),
    1031: ("param_1031", "guess: имя региона/области ('AR')"),
    1040: ("param_1040", "guess: (3)"),
    1050: ("param_1050", "guess: (10.0)"),
    2010: ("param_2010", "guess: флаг (1)"),
    3000: ("delay_3000", "guess: задержка, мкс (160) — laser on/off/skywriting?"),
    3010: ("delay_3010", "guess: задержка, мкс (80)"),
    3020: ("delay_3020", "guess: задержка, мкс (250)"),
    4010: ("param_4010", "guess: ('NO')"),
    4040: ("speed_4040", "guess: скорость контура, мм/с (300.0)"),
    4060: ("speed_4060", "guess: скорость контура, мм/с (150.0)"),
    4085: ("param_4085", "guess: (20)"),
    4086: ("param_4086", "guess: (300.0)"),
    4090: ("param_4090", "guess: (2.5)"),
    5010: ("param_5010", "guess: ('NONE')"),
    5020: ("num_contours_5020", "guess: число контуров (1.0)"),
    5030: ("hatch_angle_5030", "guess: угол штриховки, град (45.0)"),
    5040: ("param_5040", "guess: (5.0)"),
    5050: ("jump_speed_5050", "guess: скорость холостого хода, мм/с (2000.0)"),
    5060: ("param_5060", "guess: (80.0)"),
    5070: ("hatch_spacing_5070", "guess: шаг штриховки, мм (0.1)"),
    6010: ("param_6010", "guess: флаг (1)"),
}


@dataclass
class Param:
    """Один параметр PT0MS: [u32 id][u8 type][value]."""
    id: int
    type: int
    value: Any

    @property
    def name(self) -> str:
        return PARAM_NAMES.get(self.id, (f"param_{self.id}", ""))[0]


@dataclass
class MetaEntry:
    key: str
    value: str  # тип всегда T_STR


@dataclass
class ScanEntity:
    """
    Сканирующая сущность (блок WRZ): параметры + полилиния.
    Сериализуется как: S f32 | P f32 | F f32 | G u32 | M u32 | M*(f32 x, f32 y).
    """
    speed: float = 1300.0       # мм/с
    power: float = 10.0         # Вт
    beam: float = 0.03          # мм
    entity_type: int = 2000
    points: List[Tuple[float, float]] = field(default_factory=list)

    def length_mm(self) -> float:
        import math
        return sum(
            math.hypot(b[0] - a[0], b[1] - a[1])
            for a, b in zip(self.points, self.points[1:])
        )


@dataclass
class WzaFile:
    """Полная разборка WZA файла. Поля с префиксом raw/unknown сохраняются как есть."""
    # Заголовок
    version: int = FORMAT_VERSION
    name: str = ""
    unknown_double: float = 0.0  # @0x1E, назначение не установлено (сохранять из шаблона)
    unknown_u16: bytes = UNKNOWN_U16           # @0x26
    # PT0MS
    params: List[Param] = field(default_factory=list)
    # META
    meta: List[MetaEntry] = field(default_factory=list)
    # Информация о детали/слое
    layer_thickness: float = 0.02   # f32 @0x1C0, мм
    count_a: int = 1                # u32 @0x1C4 (число деталей?)
    count_b: int = 1                # u32 @0x1C8 (число слоёв?)
    count_c: int = 0                # u32 @0x1CC
    layer_name: str = "1_1"
    notes: str = ""
    # Секция среза
    slice_zero: int = 0             # u32 @0x1E7
    entities: List[ScanEntity] = field(default_factory=list)

    # --- Удобный доступ ---
    def get_param(self, pid: int) -> Param | None:
        for p in self.params:
            if p.id == pid:
                return p
        return None

    def set_param(self, pid: int, value: Any, type: int | None = None) -> None:
        p = self.get_param(pid)
        if p is None:
            if type is None:
                raise ValueError(f"param {pid} отсутствует; укажите type")
            self.params.append(Param(pid, type, value))
        else:
            p.value = value
            if type is not None:
                p.type = type

    def get_meta(self, key: str) -> str | None:
        for m in self.meta:
            if m.key == key:
                return m.value
        return None

    def set_meta(self, key: str, value: str) -> None:
        for m in self.meta:
            if m.key == key:
                m.value = value
                return
        self.meta.append(MetaEntry(key, value))

    @property
    def power(self) -> float | None:
        return self.entities[0].power if self.entities else None

    @property
    def speed(self) -> float | None:
        return self.entities[0].speed if self.entities else None