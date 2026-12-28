"""
Автономные тесты ядра WZA (без внешних файлов-образцов).

Fixture строится программно через модель/писатель, поэтому тесты проверяют
корректность формата (round-trip, патч, diff, MD5) без проприетарных данных.

Запуск:  python tests/test_wza.py   или   python -m pytest tests/ -v
"""
import hashlib
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import wza
from wza import patch, diff
from wza.format import WzaFile, Param, MetaEntry, ScanEntity, T_BOOL, T_U32, T_F64, T_STR


def fixture() -> WzaFile:
    """Синтетический WZA с параметрами всех типов и одним вектором."""
    f = WzaFile()
    f.name = "test_job"
    f.unknown_double = 0.0
    f.params = [
        Param(1000, T_F64, 0.01),
        Param(1031, T_STR, "AR"),
        Param(1040, T_U32, 3),
        Param(2010, T_BOOL, 1),
        Param(3000, T_U32, 160),
        Param(5030, T_F64, 45.0),
        Param(5070, T_F64, 0.1),
    ]
    f.meta = [
        MetaEntry("Machine Type", "TRUPRINT 1000"),
        MetaEntry("BP Version", "4.0.0"),
    ]
    f.layer_thickness = 0.02
    f.count_a, f.count_b, f.count_c = 1, 1, 0
    f.layer_name = "1_1"
    f.notes = ""
    f.entities = [ScanEntity(1300.0, 10.0, 0.03, 2000, [(-1.5, 0.0), (1.5, 0.0)])]
    return f


def test_roundtrip():
    raw = wza.serialize(fixture())
    assert wza.serialize(wza.parse(raw)) == raw


def test_md5_valid():
    raw = wza.serialize(fixture())
    assert hashlib.md5(raw[:-32]).hexdigest().upper().encode() == raw[-32:]


def test_parsed_values():
    f = wza.parse(wza.serialize(fixture()))
    assert f.name == "test_job"
    assert f.power == 10.0
    assert f.speed == 1300.0
    assert abs(f.entities[0].beam - 0.03) < 1e-6
    assert abs(f.layer_thickness - 0.02) < 1e-6
    assert f.get_meta("Machine Type") == "TRUPRINT 1000"
    assert f.get_param(3000).value == 160
    assert f.get_param(1031).value == "AR"
    assert f.entities[0].points == [(-1.5, 0.0), (1.5, 0.0)]


def test_patch_power_changes_only_power():
    f = fixture()
    g = patch.set_power(f, 180.0)
    raw0, raw1 = wza.serialize(f), wza.serialize(g)
    # MD5 пересчитан
    assert hashlib.md5(raw1[:-32]).hexdigest().upper().encode() == raw1[-32:]
    # тело изменилось, но только мощность
    assert raw0[:-32] != raw1[:-32]
    h = wza.parse(raw1)
    assert h.power == 180.0
    assert h.speed == 1300.0
    assert h.entities[0].points == [(-1.5, 0.0), (1.5, 0.0)]
    changes = diff.diff(f, g)
    assert len(changes) == 1 and "power" in changes[0]


def test_speed_patch():
    g = patch.set_speed(fixture(), 900.0)
    h = wza.parse(wza.serialize(g))
    assert h.speed == 900.0
    assert h.power == 10.0


def test_trajectory_replace():
    g = patch.replace_trajectory(fixture(), [(-3.0, 1.0), (3.0, 1.0)])
    h = wza.parse(wza.serialize(g))
    assert h.entities[0].points == [(-3.0, 1.0), (3.0, 1.0)]
    assert h.power == 10.0


def test_param_patch():
    g = patch.set_param(fixture(), 3000, 200)
    h = wza.parse(wza.serialize(g))
    assert h.get_param(3000).value == 200


def test_multi_entity_roundtrip():
    f = fixture()
    f.entities.append(ScanEntity(800.0, 150.0, 0.03, 2000,
                                 [(0.0, 0.0), (1.0, 1.0), (2.0, 0.0)]))
    raw = wza.serialize(f)
    h = wza.parse(raw)
    assert len(h.entities) == 2
    assert h.entities[1].power == 150.0
    assert h.entities[1].points == [(0.0, 0.0), (1.0, 1.0), (2.0, 0.0)]
    assert wza.serialize(h) == raw


def test_corrupt_md5_detected():
    raw = bytearray(wza.serialize(fixture()))
    raw[-1] ^= 0xFF
    try:
        wza.parse(bytes(raw), verify=True)
        assert False, "ожидалась ошибка верификации"
    except wza.WzaError:
        pass


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("PASS", fn.__name__)
    print(f"\n{len(fns)} тестов пройдено.")