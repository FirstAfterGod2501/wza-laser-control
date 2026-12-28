"""
CLI: STL -> slicing -> hatching -> WZA.

  python -m pyslm_pipeline.stl_to_wza model.stl --out job.wza \
      --template template.wza --strategy sinusoidal \
      --power 180 --speed 1000 --hatch-distance 0.1 --preview paths.png

Стратегии: standard (Hatcher), sinusoidal (SinusoidalHatcher),
island (IslandHatcher), stripe (StripeHatcher).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import trimesh
from pyslm import Part, hatching, geometry

from .hatchers import SinusoidalHatcher
from . import export


def make_hatcher(strategy: str, args):
    if strategy == "sinusoidal":
        h = SinusoidalHatcher(amplitude=args.amplitude, wavelength=args.wavelength)
    elif strategy == "island":
        h = hatching.IslandHatcher()
    elif strategy == "stripe":
        h = hatching.StripeHatcher()
    else:
        h = hatching.Hatcher()
    h.hatchDistance = args.hatch_distance
    h.hatchAngle = args.hatch_angle
    h.numInnerContours = args.inner_contours
    h.numOuterContours = args.outer_contours
    return h


def preview(entities, path, title=""):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 7))
    for e in entities:
        pts = np.asarray(e.points)
        if len(pts) >= 2:
            ax.plot(pts[:, 0], pts[:, 1], "-", lw=0.6)
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.3)
    ax.set_xlabel("X, mm")
    ax.set_ylabel("Y, mm")
    ax.set_title(title or "Scan paths")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser(description="STL -> WZA (PySLM)")
    ap.add_argument("stl")
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", required=True,
                    help="шаблон WZA, созданный системой (источник машинных параметров)")
    ap.add_argument("--strategy", default="standard",
                    choices=["standard", "sinusoidal", "island", "stripe"])
    ap.add_argument("--layer-thickness", type=float, default=0.02)
    ap.add_argument("--z", type=float, default=None, help="явная высота среза, мм")
    ap.add_argument("--layer", type=int, default=None, help="индекс слоя (от 0)")
    ap.add_argument("--hatch-distance", type=float, default=0.1)
    ap.add_argument("--hatch-angle", type=float, default=45.0)
    ap.add_argument("--inner-contours", type=int, default=1)
    ap.add_argument("--outer-contours", type=int, default=1)
    ap.add_argument("--power", type=float, default=None)
    ap.add_argument("--speed", type=float, default=None)
    ap.add_argument("--beam", type=float, default=None)
    ap.add_argument("--amplitude", type=float, default=0.5)
    ap.add_argument("--wavelength", type=float, default=2.0)
    ap.add_argument("--offset", default="0,0", metavar="X,Y")
    ap.add_argument("--name", default=None)
    ap.add_argument("--preview", default=None, metavar="PNG")
    args = ap.parse_args(argv)

    mesh = trimesh.load(args.stl, force="mesh")
    part = Part(Path(args.stl).stem)
    part.setGeometry(mesh)
    bb = part.boundingBox
    print(f"STL bbox: {bb}  (размер {bb[3]-bb[0]:.2f} x {bb[4]-bb[1]:.2f} x {bb[5]-bb[2]:.2f} мм)")

    # выбор высоты среза
    if args.z is not None:
        z = args.z
    elif args.layer is not None:
        z = bb[2] + (args.layer + 0.5) * args.layer_thickness
    else:
        z = (bb[2] + bb[5]) / 2.0
    contours = part.getVectorSlice(z)
    if not contours:
        print(f"Пустой срез на z={z:.3f}. Укажите --z/--layer внутри детали.", file=sys.stderr)
        sys.exit(1)
    print(f"Срез z={z:.3f} мм: {len(contours)} контур(ов)")

    h = make_hatcher(args.strategy, args)
    layer = h.hatch(contours)
    if layer is None:
        print("Штриховка не дала геометрии.", file=sys.stderr)
        sys.exit(1)

    ox, oy = (float(v) for v in args.offset.split(","))
    bs = None
    if args.power is not None or args.speed is not None or args.beam is not None:
        bs = geometry.BuildStyle()
        bs.bid = 1
        bs.laserPower = args.power if args.power is not None else 180.0
        bs.laserSpeed = args.speed if args.speed is not None else 1300.0
        bs.laserFocus = args.beam if args.beam is not None else 0.03

    f = export.export_layer(
        layer, args.template, args.out, build_style=bs,
        name=args.name or Path(args.stl).stem,
        layer_thickness=args.layer_thickness,
        layer_name=f"1_{args.layer or 0}",
        offset=(ox, oy),
    )
    n_vec = sum(len(e.points) - 1 for e in f.entities)
    print(f"Записано {args.out}: {len(f.entities)} сущностей, ~{n_vec} векторов, "
          f"power={f.power} Вт, speed={f.speed} мм/с")
    print("ВНИМАНИЕ: фрейминг множества векторов требует проверки в TruTops Print Viewer.")

    if args.preview:
        preview(f.entities, args.preview,
                title=f"{args.strategy} | z={z:.3f} mm | {f.power} W")
        print(f"Превью: {args.preview}")


if __name__ == "__main__":
    main()