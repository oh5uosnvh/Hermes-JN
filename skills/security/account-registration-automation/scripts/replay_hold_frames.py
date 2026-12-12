#!/usr/bin/env python3
"""Replay a recorded press-and-hold frame sequence and show where the widget completed.

Why: a timing-sensitive captcha gives you 2-3 operations per registration attempt.
Tuning the release rule against live attempts burns the budget; tuning it against
frames you already saved costs nothing and is repeatable. Save every frame during
the hold (PNG, one file per sample), then iterate the detector here until the
completion frame is identified correctly, and only then touch the live path.

Usage:
    python3 replay_hold_frames.py <frames_dir> [--baseline NAME] [--prefix P]

Expects in <frames_dir>:
    <prefix>000_baseline.png          the pre-press frame (default: first PNG by name)
    <prefix>NNN_t<seconds>.png        sampled frames during the hold

The time in the filename is optional; without it frames are numbered by order.

Outputs a per-frame table (fill / green / blue / frame-to-frame diff) and marks
the completion transition: on a smoothly animating widget the diff sits flat,
then one frame jumps 3-4x as the progress indicator is replaced by the finished
state. That jump is the earliest frame you can know the hold is complete.
"""
import argparse
import glob
import os
import re
import sys

import numpy as np
from PIL import Image

# tunables — keep in sync with the live detector
DIFF_THRESHOLD = 30      # per-pixel max-channel delta that counts as "changed"
SPIKE_ABS = 8.0          # absolute frame-diff floor for a transition
SPIKE_RATIO = 2.5        # vs median of the previous frames
SPIKE_MIN_FILL = 0.45    # must be substantially filled already


def colour_fracs(a):
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    green = float(((g > r + 22) & (g > b + 12) & (g > 70)).mean())
    blue = float(((b > 150) & (b > r + 40) & (g < b - 10)).mean())
    return green, blue


def frame_time(path, fallback):
    m = re.search(r"_t([0-9.]+)\.png$", os.path.basename(path))
    return float(m.group(1)) if m else fallback


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frames_dir")
    ap.add_argument("--baseline", default=None, help="baseline PNG (default: first frame)")
    ap.add_argument("--prefix", default=None, help="only frames starting with this prefix")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.frames_dir, "*.png")))
    if args.prefix:
        files = [f for f in files if os.path.basename(f).startswith(args.prefix)]
    if len(files) < 3:
        print(f"need at least 3 frames in {args.frames_dir}, found {len(files)}")
        return 2

    base_path = args.baseline or files[0]
    base = np.asarray(Image.open(base_path).convert("RGB")).astype(np.int16)
    base_green, base_blue = colour_fracs(base)
    print(f"baseline: {os.path.basename(base_path)} {base.shape[1]}x{base.shape[0]} "
          f"base_green={base_green:.3f} base_blue={base_blue:.3f}\n")

    prev = base
    fill_hist, dp_hist = [], []
    fired = None
    for i, path in enumerate(files):
        cur = np.asarray(Image.open(path).convert("RGB")).astype(np.int16)
        if cur.shape != base.shape:
            print(f"  skip {os.path.basename(path)}: shape {cur.shape} != baseline {base.shape}")
            continue
        fill = float((np.abs(cur - base).max(axis=2) > DIFF_THRESHOLD).mean())
        d_prev = float(np.abs(cur - prev).mean())
        green, blue = colour_fracs(cur)
        fill_hist.append(fill)
        dp_hist.append(d_prev)
        prev = cur

        flag = ""
        if fired is None and len(dp_hist) >= 5 and fill > SPIKE_MIN_FILL:
            recent = sorted(dp_hist[-6:-1])
            med = recent[len(recent) // 2]
            if d_prev > SPIKE_ABS and d_prev > SPIKE_RATIO * max(med, 0.5):
                fired = frame_time(path, i)
                flag = "  <<< COMPLETION TRANSITION"
        print(f"  t={frame_time(path, float(i)):5.2f}  fill={fill:.4f}  green={green:.3f} "
              f"blue={blue:.3f}  d_prev={d_prev:6.2f}{flag}")

    print()
    if fired is None:
        print("no transition detected — the widget never completed in this recording,"
              " or the release happened before it did")
        return 1
    print(f"release on the transition frame, i.e. t≈{fired:.2f}s")
    print("verify: the finished state should be visually distinct (filled bar / checkmark),"
          " and frames after it should be static (d_prev≈0)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
