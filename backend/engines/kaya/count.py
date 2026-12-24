"""Counts things that look alike. The person draws a box round one bag, brick or pipe end, and this finds the others.

Plain pattern matching (normalised cross-correlation) at several sizes. It works for things of one kind seen from one side.
It cannot see what is hidden behind the front row, so the person gives the number of rows deep.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

SIDE = 1000


def alike(im: Image.Image, box: tuple[float, float, float, float], most: int = 1500) -> list[dict]:
    """`box` in photo pixels. Every place that looks like it, with a score from 0 to 1."""
    if min(box[2] - box[0], box[3] - box[1]) < 14:
        raise ValueError("One item is too small in this photo to count well. Take the photo closer, or use Measure.")
    k = min(1.0, SIDE / max(im.size), 60 / max(1.0, min(box[2] - box[0], box[3] - box[1])))
    small = im.convert("L").resize((max(8, round(im.width * k)), max(8, round(im.height * k))), Image.Resampling.LANCZOS)
    a = np.asarray(small, np.float64) / 255
    x0, y0, x1, y1 = (int(round(v * k)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(a.shape[1], x1), min(a.shape[0], y1)
    if x1 - x0 < 6 or y1 - y0 < 6:
        raise ValueError("Draw a larger box round one item, or take the photo closer")
    one = small.crop((x0, y0, x1, y1))
    if np.asarray(one, np.float64).std() < 2:
        raise ValueError("That box has no detail to match. Draw it round one whole item.")
    shape = (a.shape[0] * 2, a.shape[1] * 2)
    f, f2 = np.fft.rfft2(a, shape), np.fft.rfft2(a * a, shape)
    found: list[tuple[float, float, float, float, float]] = []
    for s in (0.75, 0.87, 1.0, 1.15, 1.32):
        w, h = round((x1 - x0) * s), round((y1 - y0) * s)
        if min(w, h) < 6 or w >= a.shape[1] or h >= a.shape[0]:
            continue
        t = np.asarray(one.resize((w, h), Image.Resampling.BICUBIC), np.float64) / 255
        t = t - t.mean()
        n = w * h
        flat = np.conj(np.fft.rfft2(np.ones((h, w)), shape))
        cut = (slice(0, a.shape[0] - h + 1), slice(0, a.shape[1] - w + 1))
        top = np.fft.irfft2(f * np.conj(np.fft.rfft2(t, shape)), shape)[cut]
        mean, sq = np.fft.irfft2(f * flat, shape)[cut], np.fft.irfft2(f2 * flat, shape)[cut]
        score = top / np.sqrt(np.maximum(sq - mean * mean / n, 1e-4 * n) * (t * t).sum())
        ys, xs = np.nonzero(score > 0.35)
        order = np.argsort(-score[ys, xs])[:20000]
        found += [(float(score[ys[i], xs[i]]), xs[i] + w / 2, ys[i] + h / 2, w, h) for i in order]
    found.sort(reverse=True)
    keep: list[tuple[float, float, float, float, float]] = []
    cell, grid = max(4.0, min(x1 - x0, y1 - y0) * 1.32), {}
    for c in found:
        gx, gy = int(c[1] // cell), int(c[2] // cell)
        reach = int(max(x1 - x0, y1 - y0) * 1.32 // cell) + 1
        near = (o for i in range(gx - reach, gx + reach + 1) for j in range(gy - reach, gy + reach + 1) for o in grid.get((i, j), ()))
        if any(abs(c[1] - o[1]) < 0.62 * (c[3] + o[3]) / 2 and abs(c[2] - o[2]) < 0.62 * (c[4] + o[4]) / 2 for o in near):
            continue
        keep.append(c)
        grid.setdefault((gx, gy), []).append(c)
        if len(keep) >= most:
            break
    return [{"x": round(float(c[1] / k), 1), "y": round(float(c[2] / k), 1), "score": round(min(1.0, c[0]), 3)} for c in keep]
