"""Чтение (разбор) WZA файла в структуру WzaFile."""
from __future__ import annotations

import hashlib
import struct

from .format import (
    MAGIC, PT0MS_TAG, META_TAG, SLC_HEADER, WRZ_HEADER,
    T_BOOL, T_U32, T_F64, T_STR,
    TAG_SPEED, TAG_POWER, TAG_BEAM, TAG_ENTITY, TAG_NPOINTS,
    Param, MetaEntry, ScanEntity, WzaFile,
)


class WzaError(ValueError):
    pass


class _Cursor:
    def __init__(self, data: bytes):
        self.d = data
        self.o = 0

    def take(self, n: int) -> bytes:
        b = self.d[self.o:self.o + n]
        if len(b) != n:
            raise WzaError(f"неожиданный конец файла @ {hex(self.o)} (нужно {n})")
        self.o += n
        return b

    def u8(self) -> int:
        return self.take(1)[0]

    def u32(self) -> int:
        return struct.unpack('<I', self.take(4))[0]

    def f32(self) -> float:
        return struct.unpack('<f', self.take(4))[0]

    def f64(self) -> float:
        return struct.unpack('<d', self.take(8))[0]

    def cstr(self) -> str:
        end = self.d.index(b'\x00', self.o)
        s = self.d[self.o:end].decode('utf-8', errors='replace')
        self.o = end + 1
        return s

    def expect(self, b: bytes) -> None:
        got = self.take(len(b))
        if got != b:
            raise WzaError(f"ожидалось {b!r} @ {hex(self.o - len(b))}, получено {got!r}")


def _read_param(c: _Cursor) -> Param:
    pid = c.u32()
    t = c.u8()
    if t == T_BOOL:
        v = c.u8()
    elif t == T_U32:
        v = c.u32()
    elif t == T_F64:
        v = c.f64()
    elif t == T_STR:
        v = c.cstr()
    else:
        raise WzaError(f"неизвестный тип параметра {t} (id={pid}) @ {hex(c.o)}")
    return Param(pid, t, v)


def _read_entity(c: _Cursor) -> ScanEntity:
    e = ScanEntity()
    # Порядок тегов в образце: S, P, F, G, M, затем точки.
    while True:
        tag = c.u8()
        if tag == TAG_SPEED:
            e.speed = c.f32()
        elif tag == TAG_POWER:
            e.power = c.f32()
        elif tag == TAG_BEAM:
            e.beam = c.f32()
        elif tag == TAG_ENTITY:
            e.entity_type = c.u32()
        elif tag == TAG_NPOINTS:
            n = c.u32()
            e.points = [(c.f32(), c.f32()) for _ in range(n)]
            break
        else:
            raise WzaError(f"неизвестный тег вектора {hex(tag)} @ {hex(c.o - 1)}")
    return e


def parse(data: bytes, verify: bool = True) -> WzaFile:
    if len(data) < 40:
        raise WzaError("файл слишком мал")
    body, checksum = data[:-32], data[-32:]
    if verify:
        if not checksum.isascii():
            raise WzaError("контрольная сумма не ASCII")
        expect = hashlib.md5(body).hexdigest().upper().encode('ascii')
        if checksum != expect:
            raise WzaError(
                f"MD5 не совпадает: в файле {checksum.decode()}, "
                f"вычислено {expect.decode()}"
            )
    c = _Cursor(body)
    f = WzaFile()
    c.expect(MAGIC)
    f.version = c.u32()
    model_size = c.u32()
    model_start = c.o
    f.name = c.cstr()
    f.unknown_double = c.f64()
    f.unknown_u16 = c.take(2)
    # PT0MS
    c.expect(PT0MS_TAG)
    n_params = c.u32()
    param_size = c.u32()
    param_end = c.o + param_size
    f.params = [_read_param(c) for _ in range(n_params)]
    if c.o != param_end:
        raise WzaError(f"PT0MS: размер блока не сошёлся ({c.o} != {param_end})")
    # META
    c.expect(META_TAG)
    n_meta = c.u32()
    meta_size = c.u32()
    meta_end = c.o + meta_size
    f.meta = []
    for _ in range(n_meta):
        key = c.cstr()
        t = c.u8()
        if t != T_STR:
            raise WzaError(f"META: ожидался строковый тип, получен {t}")
        f.meta.append(MetaEntry(key, c.cstr()))
    if c.o != meta_end:
        raise WzaError("META: размер блока не сошёлся")
    # Информация о детали/слое
    f.layer_thickness = c.f32()
    f.count_a = c.u32()
    f.count_b = c.u32()
    f.count_c = c.u32()
    f.layer_name = c.cstr()
    f.notes = c.cstr()
    if c.o != model_start + model_size:
        raise WzaError(
            f"model block: размер не сошёлся ({c.o} != {model_start + model_size})"
        )
    # Секция среза
    slice_size = c.u32()
    f.slice_zero = c.u32()
    slice_end = c.o + slice_size
    c.expect(SLC_HEADER)
    c.expect(WRZ_HEADER)
    payload_size = c.u32()
    payload_end = c.o + payload_size
    f.entities = []
    while c.o < payload_end:
        f.entities.append(_read_entity(c))
    if c.o != payload_end:
        raise WzaError("WRZ payload: размер не сошёлся")
    if c.o != slice_end:
        raise WzaError("slice block: размер не сошёлся")
    if c.o != len(body):
        raise WzaError(f"остались неразобранные байты: {len(body) - c.o}")
    return f


def load(path: str, verify: bool = True) -> WzaFile:
    with open(path, 'rb') as fh:
        return parse(fh.read(), verify=verify)