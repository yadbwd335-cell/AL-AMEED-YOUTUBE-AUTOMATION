#!/usr/bin/env python3
"""Technical preflight for rendered LULU BOBO & MIMI videos.

This is NOT an AI child-safety or copyright review and never authorizes publishing.
It checks only media-container/stream properties using ffprobe.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def probe(path: Path) -> dict:
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is not installed")
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--kind", choices=("short", "long"), required=True)
    parser.add_argument("--min-width", type=int, default=720)
    parser.add_argument("--min-height", type=int, default=1280)
    args = parser.parse_args()

    report = {"file": str(args.video), "kind": args.kind,
              "technical_checks": [], "passed": False,
              "publish_authorized": False,
              "notice": "Technical checks only; human review and correct audience designation remain required."}

    if not args.video.is_file():
        report["technical_checks"].append({"check": "file_exists", "passed": False})
        print(json.dumps(report, indent=2))
        return 1

    try:
        data = probe(args.video)
    except Exception as exc:
        report["error"] = str(exc)
        print(json.dumps(report, indent=2))
        return 1

    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration", 0) or 0)

    checks = [
        ("video_stream_present", video is not None),
        ("audio_stream_present", audio is not None),
        ("duration_positive", duration > 0),
    ]
    if video:
        checks.extend([
            ("minimum_width", int(video.get("width", 0)) >= args.min_width),
            ("minimum_height", int(video.get("height", 0)) >= args.min_height),
        ])
    if args.kind == "short":
        checks.append(("short_duration_3_to_180_seconds", 3 <= duration <= 180))
    else:
        checks.append(("long_duration_over_180_seconds", duration > 180))

    report["media"] = {
        "duration_seconds": round(duration, 2),
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "video_codec": video.get("codec_name") if video else None,
        "audio_codec": audio.get("codec_name") if audio else None,
    }
    report["technical_checks"] = [
        {"check": name, "passed": bool(ok)} for name, ok in checks
    ]
    report["passed"] = all(ok for _, ok in checks)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
