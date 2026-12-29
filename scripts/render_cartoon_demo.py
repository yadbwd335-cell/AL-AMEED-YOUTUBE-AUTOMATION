"""Render a small original 2D character-animation proof of concept (no API keys)."""
from __future__ import annotations

import argparse
import asyncio
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

import edge_tts
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 720, 1280, 24
LINES = [
    ("Lulu", "en-US-AnaNeural", "Hello, friends! I'm Lulu. Let's play together!", 0),
    ("Bobo", "en-US-GuyNeural", "Great idea, Lulu! We can build a colorful tower.", 1),
    ("Mimi", "en-US-JennyNeural", "Sharing the blocks makes playtime more fun!", 2),
    ("Lulu", "en-US-AnaNeural", "Take turns, help each other, and have fun!", 0),
]
COLORS = {
    "Lulu": ((255, 154, 190), (203, 77, 130), (255, 224, 238)),
    "Bobo": ((106, 180, 239), (47, 103, 170), (220, 241, 255)),
    "Mimi": ((255, 211, 91), (199, 143, 31), (255, 243, 192)),
}


def run(args: list[str]) -> None:
    subprocess.run(args, check=True, capture_output=True, text=True)


def duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"):
        if Path(name).exists():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default()


def character(draw: ImageDraw.ImageDraw, name: str, cx: int, floor: int,
              t: float, speaking: bool, index: int) -> None:
    primary, outline, belly = COLORS[name]
    bob = int(10 * math.sin(t * 5.2 + index * 1.7))
    y = floor + bob
    swing = math.sin(t * 5.0 + index) * 24
    # Soft oval shadow and feet.
    draw.ellipse((cx - 78, floor + 3, cx + 78, floor + 27), fill=(70, 110, 91))
    draw.ellipse((cx - 65, y - 35, cx - 5, y + 5), fill=outline)
    draw.ellipse((cx + 5, y - 35, cx + 65, y + 5), fill=outline)
    # Body, belly, and waving arms.
    draw.ellipse((cx - 74, y - 205, cx + 74, y - 30), fill=primary, outline=outline, width=6)
    draw.ellipse((cx - 46, y - 156, cx + 46, y - 48), fill=belly)
    for side in (-1, 1):
        ax = cx + side * 70
        ay = y - 160 + int(swing * side)
        draw.line((ax, y - 150, ax + side * 37, ay - 10), fill=outline, width=23)
        draw.ellipse((ax + side * 24 - 14, ay - 25, ax + side * 52 + 14, ay + 5),
                     fill=primary, outline=outline, width=4)
    # Head and species-specific ears/tuft.
    if name == "Lulu":
        draw.ellipse((cx - 63, y - 350, cx - 17, y - 220), fill=primary, outline=outline, width=5)
        draw.ellipse((cx + 17, y - 350, cx + 63, y - 220), fill=primary, outline=outline, width=5)
        draw.ellipse((cx - 50, y - 337, cx - 29, y - 240), fill=belly)
        draw.ellipse((cx + 29, y - 337, cx + 50, y - 240), fill=belly)
    elif name == "Bobo":
        draw.ellipse((cx - 93, y - 305, cx - 35, y - 245), fill=outline)
        draw.ellipse((cx + 35, y - 305, cx + 93, y - 245), fill=outline)
        draw.ellipse((cx - 79, y - 291, cx - 49, y - 260), fill=belly)
        draw.ellipse((cx + 49, y - 291, cx + 79, y - 260), fill=belly)
    else:
        draw.polygon([(cx - 24, y - 285), (cx - 5, y - 333), (cx + 8, y - 285),
                      (cx + 23, y - 325), (cx + 34, y - 275)], fill=outline)
    draw.ellipse((cx - 91, y - 292, cx + 91, y - 190), fill=primary, outline=outline, width=6)
    # Eyes blink briefly; mouth changes only for the speaking character.
    blink = math.sin(t * 2.1 + index) > 0.995
    for ex in (cx - 32, cx + 32):
        if blink:
            draw.line((ex - 9, y - 247, ex + 9, y - 247), fill=outline, width=5)
        else:
            draw.ellipse((ex - 9, y - 258, ex + 9, y - 235), fill=(35, 45, 60))
            draw.ellipse((ex - 4, y - 254, ex + 2, y - 246), fill="white")
    draw.ellipse((cx - 51, y - 225, cx - 30, y - 214), fill=(245, 119, 143))
    draw.ellipse((cx + 30, y - 225, cx + 51, y - 214), fill=(245, 119, 143))
    if speaking and int(t * 8) % 2 == 0:
        draw.ellipse((cx - 15, y - 225, cx + 15, y - 195), fill=(105, 35, 56))
        draw.ellipse((cx - 7, y - 219, cx + 7, y - 207), fill=(255, 170, 180))
    else:
        draw.arc((cx - 18, y - 228, cx + 18, y - 198), 10, 170, fill=outline, width=5)


def draw_frame(t: float, active: int, subtitle: str, frame_path: Path) -> None:
    image = Image.new("RGB", (WIDTH, HEIGHT), (157, 219, 249))
    d = ImageDraw.Draw(image)
    # Moving sky, clouds, distant hills and a bright play meadow.
    shift = int((t * 18) % 900)
    for x in (-120 + shift, 280 + shift, 680 + shift):
        d.ellipse((x - 70, 135, x + 90, 205), fill=(245, 251, 255))
        d.ellipse((x - 25, 110, x + 55, 195), fill=(245, 251, 255))
    d.ellipse((-180, 780, 430, 1160), fill=(126, 205, 139))
    d.ellipse((280, 750, 950, 1160), fill=(100, 190, 125))
    d.rectangle((0, 990, WIDTH, HEIGHT), fill=(91, 177, 111))
    for i in range(12):
        x = (i * 83 - int(t * 24)) % WIDTH
        d.ellipse((x, 1040 + (i % 3) * 37, x + 9, 1049 + (i % 3) * 37), fill=(255, 235, 132))
    # Three original, simple mascot designs.
    for i, name in enumerate(("Lulu", "Bobo", "Mimi")):
        character(d, name, (145, 360, 575)[i], 1000, t, active == i, i)
    # Bright, readable subtitle panel.
    d.rounded_rectangle((35, 1090, 685, 1220), radius=28, fill=(255, 255, 255), outline=(35, 75, 95), width=4)
    f = font(27)
    words = subtitle.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if d.textbbox((0, 0), candidate, font=f)[2] > 590 and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    for j, line in enumerate(lines[:2]):
        box = d.textbbox((0, 0), line, font=f)
        d.text(((WIDTH - (box[2] - box[0])) / 2, 1120 + j * 40), line, font=f, fill=(25, 45, 65))
    image.save(frame_path, quality=92)


async def speak(text: str, voice: str, output: Path) -> None:
    await edge_tts.Communicate(text, voice).save(str(output))


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a short animated cartoon demo.")
    parser.add_argument("--output", default="output/cartoon-demo.mp4")
    args = parser.parse_args()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise SystemExit("FFmpeg and ffprobe are required")
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ameed-cartoon-") as temp:
        work = Path(temp)
        audio_paths: list[Path] = []
        for i, (_, voice, words, _) in enumerate(LINES):
            clip = work / f"line_{i:02d}.mp3"
            asyncio.run(speak(words, voice, clip))
            audio_paths.append(clip)
        concat = work / "audio.txt"
        concat.write_text("".join(f"file '{p.as_posix()}'\n" for p in audio_paths), encoding="utf-8")
        narration = work / "narration.mp3"
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c:a", "libmp3lame", str(narration)])
        segments = [duration(p) for p in audio_paths]
        starts, elapsed = [], 0.0
        for length in segments:
            starts.append(elapsed)
            elapsed += length
        frames = work / "frames"
        frames.mkdir()
        total = math.ceil((elapsed + 0.4) * FPS)
        for n in range(total):
            t = n / FPS
            active = next((i for i, start in enumerate(starts)
                           if start <= t < start + segments[i]), -1)
            speaker = LINES[active][3] if active >= 0 else -1
            line = LINES[active][2] if active >= 0 else "LULU • BOBO • MIMI"
            draw_frame(t, speaker, line, frames / f"frame_{n:05d}.png")
        run(["ffmpeg", "-y", "-framerate", str(FPS), "-i", str(frames / "frame_%05d.png"),
             "-i", str(narration), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest",
             "-movflags", "+faststart", str(output.resolve())])
    print(f"Rendered: {output} ({duration(output):.1f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
