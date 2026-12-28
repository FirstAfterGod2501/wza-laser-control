"""Сериализация WzaFile обратно в байты (с пересчётом MD5)."""
from __future__ import annotations

import hashlib
import struct

from .format import (
    MAGIC, PT0MS_TAG, META_TAG, SLC_HEADER, WRZ_HEADER,
    T_BOOL, T_U32, T_F64, T_STR,
    TAG_SPEED, TAG_POWER, TAG_BEAM, TAG_ENTITY, TAG_NPOINTS,
    WzaFile, Param, ScanEntity,
)


def _cstr(s: str) -> bytes:
    return s.encode('utf-8') + b'\x00'


def _param(p: Param) -> bytes:
    out = struct.pack('<I', p.id) + bytes([p.type])
    if p.type == T_BOOL:
        out += bytes([p.value & 0xFF])
    elif p.type == T_U32:
        out += struct.pack('<I', p.value)
    elif p.type == T_F64:
        out += struct.pack('<d', p.value)
    elif p.type == T_STR:
        out += _cstr(p.value)
    else:
        raise ValueError(f"неизвестный тип параметра {p.type}")
    return out


def _entity(e: ScanEntity) -> bytes:
    out = b''
    out += bytes([TAG_SPEED]) + struct.pack('<f', e.speed)
    out += bytes([TAG_POWER]) + struct.pack('<f', e.power)
    out += bytes([TAG_BEAM]) + struct.pack('<f', e.beam)
    out += bytes([TAG_ENTITY]) + struct.pack('<I', e.entity_type)
    out += bytes([TAG_NPOINTS]) + struct.pack('<I', len(e.points))
    for x, y in e.points:
        out += struct.pack('<ff', x, y)
    return out


def serialize(f: WzaFile) -> bytes:
    # --- model block ---
    model = b''
    model += _cstr(f.name)
    model += struct.pack('<d', f.unknown_double)
    model += f.unknown_u16
    # PT0MS
    params = b''.join(_param(p) for p in f.params)
    model += PT0MS_TAG + struct.pack('<II', len(f.params), len(params)) + params
    # META
    meta = b''
    for m in f.meta:
        meta += _cstr(m.key) + bytes([T_STR]) + _cstr(m.value)
    model += META_TAG + struct.pack('<II', len(f.meta), len(meta)) + meta
    # part/layer info
    model += struct.pack('<f', f.layer_thickness)
    model += struct.pack('<III', f.count_a, f.count_b, f.count_c)
    model += _cstr(f.layer_name)
    model += _cstr(f.notes)

    # --- slice block ---
    payload = b''.join(_entity(e) for e in f.entities)
    slice_block = SLC_HEADER + WRZ_HEADER + struct.pack('<I', len(payload)) + payload

    # --- header ---
    body = MAGIC + struct.pack('<II', f.version, len(model)) + model
    body += struct.pack('<II', len(slice_block), f.slice_zero) + slice_block

    checksum = hashlib.md5(body).hexdigest().upper().encode('ascii')
    return body + checksum


def save(f: WzaFile, path: str) -> None:
    with open(path, 'wb') as fh:
        fh.write(serialize(f))