#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实时手语字母识别：摄像头 / 视频 -> 实时字母文本。

用法:
    python realtime_sign_language.py                    # 默认摄像头 0
    python realtime_sign_language.py --source 1         # 摄像头 1
    python realtime_sign_language.py --source a.mp4     # 视频文件
    python realtime_sign_language.py --help

窗口按键: q / Esc 退出 | r 清空文本 | Backspace 删字 | Space 加空格

模型: model/sign_language_mobilenet_v3_small.pt
输入: 128x128 RGB, float32 [0,1]; 输出: 26 类 logits, labels = A..Z。
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import time
from collections import deque

import cv2
import numpy as np
import torch

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODEL = os.path.join(ROOT, "model", "sign_language_mobilenet_v3_small.pt")
INPUT_SIZE = 128
WINDOW = "Sign Language - Real Time"


def load_model(path: str):
    """Load the TorchScript model. BytesIO avoids Windows C++ fopen trouble
    when the workspace path contains non-ASCII characters."""
    if not os.path.isfile(path):
        raise FileNotFoundError("model not found: %s" % path)
    with open(path, "rb") as f:
        model = torch.jit.load(io.BytesIO(f.read()), map_location="cpu")
    model.eval()
    return model


def preprocess(frame_bgr: np.ndarray) -> torch.Tensor:
    """BGR uint8 frame -> [1,3,128,128] float32 RGB in [0,1].
    The TorchScript module does ImageNet normalisation internally."""
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    rgb = cv2.resize(rgb, (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_LINEAR)
    x = torch.from_numpy(np.ascontiguousarray(rgb)).float().div(255.0)
    return x.permute(2, 0, 1).unsqueeze(0)


def parse_roi(spec: str):
    """'x,y,w,h' as fractions of frame size -> (x, y, w, h) ints at call site."""
    try:
        vals = [float(v) for v in spec.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("--roi must be x,y,w,h fractions, e.g. 0.2,0.1,0.6,0.8")
    if len(vals) != 4 or not all(0.0 <= v <= 1.0 for v in vals) or vals[2] <= 0 or vals[3] <= 0:
        raise argparse.ArgumentTypeError("--roi must be 4 fractions in 0..1")
    return tuple(vals)


def roi_box(frame_shape, roi):
    h, w = frame_shape[:2]
    x = int(round(roi[0] * w)); y = int(round(roi[1] * h))
    rw = int(round(roi[2] * w)); rh = int(round(roi[3] * h))
    x = max(0, min(x, w - 1)); y = max(0, min(y, h - 1))
    rw = max(1, min(rw, w - x)); rh = max(1, min(rh, h - y))
    return x, y, rw, rh


def open_capture(source: str):
    """Open a camera index or a video file. Returns (cap, first_frame, is_camera).

    On Windows the default MSMF backend is flaky on some webcams, so DirectShow
    is tried first for camera indexes and the first successful read is kept.
    """
    try:
        index = int(source)
        is_camera = True
    except ValueError:
        index = None
        is_camera = False

    if is_camera:
        backends = []
        if os.name == "nt":
            backends += [cv2.CAP_DSHOW, cv2.CAP_MSMF]
        backends += [cv2.CAP_ANY]
        for be in backends:
            cap = cv2.VideoCapture(index, be)
            if cap.isOpened():
                ok, first = cap.read()
                if ok and first is not None:
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    return cap, first, True
            cap.release()
        raise RuntimeError("cannot open camera %d (tried backends %s)" % (index, backends))

    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError("cannot open video: %s" % source)
    ok, first = cap.read()
    if not ok or first is None:
        cap.release()
        raise RuntimeError("video has no readable frames: %s" % source)
    return cap, first, False


def build_parser():
    p = argparse.ArgumentParser(
        description="Real-time sign-language alphabet recognition from webcam or video (TorchScript).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("source", nargs="?", default="0",
                   help="camera index or video file path; same as --source")
    p.add_argument("--source", dest="source_opt", default=None,
                   help="camera index or video file path (overrides the positional source)")
    p.add_argument("--model", default=DEFAULT_MODEL, help="TorchScript model path")
    p.add_argument("--threshold", type=float, default=0.55,
                   help="minimum smoothed top-1 probability for a confident sign")
    p.add_argument("--smooth", type=int, default=8,
                   help="probability moving-average window, frames")
    p.add_argument("--hold", type=int, default=8,
                   help="frames a candidate must stay stable before it is committed")
    p.add_argument("--space-after", type=int, default=30,
                   help="no-confident-sign frames before an automatic space is added")
    p.add_argument("--release", type=int, default=15,
                   help="no-sign frames after which the same letter can be committed again")
    p.add_argument("--roi", type=parse_roi, default=None,
                   help="optional hand ROI as x,y,w,h fractions of the frame, e.g. 0.2,0.1,0.6,0.8")
    p.add_argument("--no-display", action="store_true", help="do not open a preview window (headless)")
    p.add_argument("--save", default="", help="optional path: write annotated frames to a video file")
    p.add_argument("--max-frames", type=int, default=0, help="stop after N frames (0 = unlimited)")
    p.add_argument("--print-results", action="store_true", help="print committed letters to stdout")
    p.add_argument("--cpu-threads", type=int, default=4,
                   help="torch intra-op threads (small-batch inference is fastest at ~4)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    src = args.source_opt if args.source_opt is not None else args.source
    if args.cpu_threads > 0:
        torch.set_num_threads(args.cpu_threads)

    model = load_model(args.model)
    labels = [str(v) for v in model.labels]
    with torch.inference_mode():  # warm-up so the first camera frame is fast
        model(torch.zeros(1, 3, INPUT_SIZE, INPUT_SIZE))

    cap, first, is_camera = open_capture(src)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if src_fps <= 0:
        src_fps = 30.0

    writer = None
    if args.save:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or first.shape[1]
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or first.shape[0]
        writer = cv2.VideoWriter(args.save, cv2.VideoWriter_fourcc(*"mp4v"), src_fps, (w, h))
        if not writer.isOpened():
            raise RuntimeError("cannot open video writer: %s" % args.save)

    prob_hist = deque(maxlen=max(1, args.smooth))
    text = ""
    streak_label = -1
    streak = 0
    last_commit = -1
    no_sign = 0

    frames = 0
    fps = 0.0
    t_start = time.perf_counter()

    try:
        while True:
            if first is not None:
                frame = first
                first = None
            else:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break

            frames += 1
            fps = frames / max(1e-6, time.perf_counter() - t_start)
            h, w = frame.shape[:2]
            if args.roi is not None:
                rx, ry, rw, rh = roi_box(frame.shape, args.roi)
                crop = frame[ry:ry + rh, rx:rx + rw]
            else:
                rx = ry = 0; rw = w; rh = h
                crop = frame

            with torch.inference_mode():
                logits = model(preprocess(crop))
                probs = torch.softmax(logits, dim=1)[0].cpu().numpy()
            prob_hist.append(probs)
            avg = np.mean(np.asarray(prob_hist), axis=0)
            top = int(avg.argmax())
            conf = float(avg[top])

            # --- stable-letter state machine ---
            if conf >= args.threshold:
                if top == streak_label:
                    streak += 1
                else:
                    streak_label = top
                    streak = 1
                no_sign = 0
            else:
                streak_label = -1
                streak = 0
                no_sign += 1

            if streak >= args.hold and streak_label != last_commit:
                text += labels[streak_label]
                last_commit = streak_label
                if args.print_results:
                    print("LETTER %s -> %s" % (labels[streak_label], text), flush=True)

            if no_sign >= args.space_after and text and not text.endswith(" "):
                text += " "
                if args.print_results:
                    print("SPACE -> %r" % text, flush=True)

            if no_sign >= args.release:
                last_commit = -1

            # --- draw ---
            if not args.no_display or writer is not None:
                if args.roi is not None:
                    cv2.rectangle(frame, (rx, ry), (rx + rw, ry + rh), (0, 200, 255), 2)

                colour = (0, 230, 0) if conf >= args.threshold else (160, 160, 160)
                cv2.putText(frame, "%s  %.0f%%" % (labels[top], conf * 100),
                            (16, 58), cv2.FONT_HERSHEY_SIMPLEX, 1.5, colour, 3, cv2.LINE_AA)

                order = np.argsort(avg)[-3:][::-1]
                for j, k in enumerate(order):
                    cv2.putText(frame, "%s %.2f" % (labels[int(k)], avg[int(k)]),
                                (16, 92 + 24 * j), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (220, 220, 220), 1, cv2.LINE_AA)

                shown = text[-36:]
                bar = 44
                cv2.putText(frame, "FPS %.1f" % fps, (16, max(24, h - bar - 12)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1, cv2.LINE_AA)
                cv2.rectangle(frame, (0, h - bar), (w, h), (20, 20, 20), -1)
                cv2.putText(frame, "TEXT: " + shown + "_", (12, h - 14),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)

                if writer is not None:
                    writer.write(frame)
                if not args.no_display:
                    cv2.imshow(WINDOW, frame)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), 27):
                        break
                    elif key == ord("r"):
                        text = ""; streak = 0; streak_label = -1; last_commit = -1; no_sign = 0
                    elif key == 8:  # Backspace
                        text = text[:-1]
                    elif key == 32:  # Space
                        text += " "

            if args.max_frames and frames >= args.max_frames:
                break
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if not args.no_display:
            cv2.destroyAllWindows()

    print("frames=%d  text=%r  fps=%.1f" % (frames, text, fps), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
