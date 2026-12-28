"""
Кастомные стратегии сканирования (расширение pyslm.hatching).

Точка расширения — метод `generateHatching(paths, hatchSpacing, hatchAngle)`,
возвращающий неклиппованные скан-векторы в формате (2N, 3): каждая пара строк —
отрезок (start, end), третий столбец z — псевдо-порядок для сортировки после
клиппинга. Переопределяя его, можно задавать произвольные траектории.

Пример: SinusoidalHatcher — синусоидальная штриховка (по мотивам
https://lukeparry.uk/custom-scan-strategy-sinusoidal-scanning).
"""
from __future__ import annotations

from typing import List

import numpy as np
from pyslm import hatching


class SinusoidalHatcher(hatching.Hatcher):
    """
    Штриховка синусоидальными кривыми. Каждая «линия» штриховки — синусоида
    вдоль направления сканирования, смещённая на hatchSpacing перпендикулярно.
    Кривая аппроксимируется короткими отрезками (которые машина и сканирует).

    :param amplitude: амплитуда синусоиды, мм
    :param wavelength: длина волны, мм
    :param samples_per_wave: число отрезков на одну длину волны
    """

    def __init__(self, amplitude: float = 0.5, wavelength: float = 2.0,
                 samples_per_wave: int = 24, **kwargs):
        super().__init__(**kwargs)
        self.amplitude = float(amplitude)
        self.wavelength = float(wavelength)
        self.samples_per_wave = int(samples_per_wave)

    def generateHatching(self, paths: List[np.ndarray], hatchSpacing: float,
                         hatchAngle: float = 90.0) -> np.ndarray:
        theta = np.radians(hatchAngle)
        bbox = self.boundaryBoundingBox(paths)
        centre = np.mean(bbox.reshape(2, 2), axis=0)
        diag = bbox[2:] - centre
        radius = float(np.sqrt(diag.dot(diag)))

        # шаг вдоль синусоиды
        step = self.wavelength / max(2, self.samples_per_wave)
        t = np.arange(-radius, radius + step, step)

        c, s = np.cos(theta), np.sin(theta)
        R = np.array([(c, -s), (s, c)])

        segs = []
        order = 0
        # смещения перпендикулярно направлению сканирования
        for off in np.arange(-radius, radius + hatchSpacing, hatchSpacing):
            perp = off + self.amplitude * np.sin(2 * np.pi * t / self.wavelength)
            pts = np.vstack([t, perp]).T          # (локальные: вдоль, перпенд.)
            pts = pts @ R.T + centre              # поворот + перенос
            for a, b in zip(pts[:-1], pts[1:]):
                segs.append([a[0], a[1], order])
                segs.append([b[0], b[1], order])
                order += 1
        if not segs:
            return np.zeros((0, 3))
        return np.asarray(segs, dtype=np.float64)