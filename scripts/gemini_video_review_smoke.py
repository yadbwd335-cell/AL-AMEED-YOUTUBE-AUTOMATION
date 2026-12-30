"""Manual Gemini video-review integration smoke test; never uploads to YouTube."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from yt_automator.ai_client import AIClient


def main() -> None:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY is not configured in GitHub Actions secrets.")

    video = Path("gemini-review-smoke-test.mp4")
    report = Path("gemini-review-smoke-test.json")
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i",
            "color=c=skyblue:s=640x360:d=6:r=24",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-vf",
            "drawtext=text='AL AMEED GEMINI REVIEW TEST':fontcolor=white:fontsize=28:"
            "x=(w-text_w)/2:y=(h-text_h)/2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-shortest", str(video),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    configured_models = os.environ.get("GEMINI_MODELS") or (
        "gemini-3.5-flash-lite,gemini-3.8-flash,gemini-3.6-flash"
    )
    models = tuple(item.strip() for item in configured_models.split(",") if item.strip())
    reviewer = AIClient(api_key=api_key, models=models)
    result = reviewer.review_video(video)
    report.write_text(
        json.dumps(result.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result.model_dump(), ensure_ascii=False))
    print("Integration smoke test completed. No YouTube API or upload was used.")


if __name__ == "__main__":
    main()
