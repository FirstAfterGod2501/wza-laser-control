"""
Командная строка WZA toolkit.

  python -m wza.cli info FILE            # разбор и вывод полей
  python -m wza.cli verify FILE          # проверить MD5
  python -m wza.cli patch SRC DST ...    # изменить поля, пересчитать MD5
  python -m wza.cli diff A B             # сравнить два файла по полям
"""
from __future__ import annotations

import argparse
import sys

from .reader import load, WzaError
from .writer import save
from . import patch as P
from . import diff as D


def _print_info(f):
    print(f"name            : {f.name}")
    print(f"version         : {f.version}")
    print(f"machine         : {f.get_meta('Machine Type')}")
    print(f"material        : {f.get_meta('Material')}")
    print(f"BP Version      : {f.get_meta('BP Version')}")
    print(f"layer_thickness : {f.layer_thickness:.4f} mm")
    print(f"layer_name      : {f.layer_name}")
    print(f"unknown_double  : {f.unknown_double!r}")
    print(f"unknown_u16     : {f.unknown_u16.hex(' ')}")
    print(f"counts (a,b,c)  : {f.count_a}, {f.count_b}, {f.count_c}")
    print(f"\nPT0MS параметры ({len(f.params)}):")
    for p in f.params:
        hint = ""
        from .format import PARAM_NAMES
        if p.id in PARAM_NAMES:
            hint = "  # " + PARAM_NAMES[p.id][1]
        print(f"  [{p.id:5d}] type={p.type} {p.name:20s} = {p.value!r}{hint}")
    print(f"\nMETA ({len(f.meta)}):")
    for m in f.meta:
        print(f"  {m.key} = {m.value}")
    print(f"\nСканирующие сущности ({len(f.entities)}):")
    for i, e in enumerate(f.entities):
        print(f"  entity[{i}]: speed={e.speed:g} mm/s  power={e.power:g} W  "
              f"beam={e.beam:g} mm  type={e.entity_type}  "
              f"points={len(e.points)}  length={e.length_mm():.4f} mm")
        for j, (x, y) in enumerate(e.points):
            print(f"      p[{j}] = ({x:.6f}, {y:.6f})")


def cmd_info(args):
    f = load(args.file, verify=not args.no_verify)
    _print_info(f)


def cmd_verify(args):
    try:
        load(args.file, verify=True)
        print(f"OK: {args.file} — MD5 корректна")
    except WzaError as e:
        print(f"FAIL: {args.file} — {e}")
        sys.exit(1)


def cmd_patch(args):
    changes = {}
    if args.power is not None:
        changes['power'] = args.power
    if args.speed is not None:
        changes['speed'] = args.speed
    if args.beam is not None:
        changes['beam'] = args.beam
    if args.name is not None:
        changes['name'] = args.name
    if args.layer_thickness is not None:
        changes['layer_thickness'] = args.layer_thickness
    if args.param:
        changes['param'] = {}
        for kv in args.param:
            k, v = kv.split('=', 1)
            pid = int(k)
            # пробуем int, потом float, иначе строка
            try:
                val = int(v)
            except ValueError:
                try:
                    val = float(v)
                except ValueError:
                    val = v
            changes['param'][pid] = val
    if args.points:
        pts = []
        for xy in args.points:
            x, y = xy.split(',')
            pts.append((float(x), float(y)))
        changes['points'] = pts
    f = P.patch_file(args.src, args.dst, **changes)
    print(f"Записано: {args.dst}  (power={f.power}, speed={f.speed})")


def cmd_diff(args):
    changes = D.diff_files(args.a, args.b)
    if not changes:
        print("Файлы идентичны по всем разобранным полям.")
        return
    print(f"Различия ({len(changes)}):")
    for line in changes:
        print("  " + line)
    if args.bytes:
        ra = open(args.a, 'rb').read()
        rb = open(args.b, 'rb').read()
        idx = D.byte_diff(ra, rb)
        print(f"\nСырые byte-offset'ы различий: {[hex(i) for i in idx]}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wza", description="WZA toolkit (TRUMPF TruPrint)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("info", help="разбор файла")
    p.add_argument("file")
    p.add_argument("--no-verify", action="store_true")
    p.set_defaults(fn=cmd_info)

    p = sub.add_parser("verify", help="проверить MD5")
    p.add_argument("file")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("patch", help="изменить поля и записать новый файл")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--power", type=float)
    p.add_argument("--speed", type=float)
    p.add_argument("--beam", type=float)
    p.add_argument("--name")
    p.add_argument("--layer-thickness", type=float)
    p.add_argument("--param", action="append", metavar="ID=VALUE")
    p.add_argument("--points", action="append", metavar="X,Y",
                   help="точка траектории (повторять); заменяет entity[0]")
    p.set_defaults(fn=cmd_patch)

    p = sub.add_parser("diff", help="сравнить два файла")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--bytes", action="store_true", help="показать сырые offset'ы")
    p.set_defaults(fn=cmd_diff)

    args = ap.parse_args(argv)
    try:
        args.fn(args)
    except WzaError as e:
        print(f"Ошибка WZA: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()