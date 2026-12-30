"""Tests for the technical video preflight (no real media or network needed)."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "review_video_quality.py"
SPEC = importlib.util.spec_from_file_location("review_video_quality", SCRIPT)
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)


def run_check(monkeypatch, tmp_path, capsys, kind, probe_data=None, exists=True):
    video_path = tmp_path / "sample.mp4"
    if exists:
        video_path.write_bytes(b"test")
    if probe_data is not None:
        monkeypatch.setattr(review, "probe", lambda _path: probe_data)
    monkeypatch.setattr("sys.argv", ["review_video_quality.py", str(video_path), "--kind", kind])
    code = review.main()
    import json
    report = json.loads(capsys.readouterr().out)
    return code, report


def media(duration=30, audio=True, video=True, width=720, height=1280):
    streams = []
    if video:
        streams.append({"codec_type": "video", "width": width, "height": height, "codec_name": "h264"})
    if audio:
        streams.append({"codec_type": "audio", "codec_name": "aac"})
    return {"streams": streams, "format": {"duration": str(duration)}}


def test_missing_file_fails(monkeypatch, tmp_path, capsys):
    code, report = run_check(monkeypatch, tmp_path, capsys, "short", exists=False)
    assert code == 1
    assert report["passed"] is False
    assert report["publish_authorized"] is False


def test_valid_short_passes_technical_checks(monkeypatch, tmp_path, capsys):
    code, report = run_check(monkeypatch, tmp_path, capsys, "short", media())
    assert code == 0
    assert report["passed"] is True
    assert report["publish_authorized"] is False


def test_short_over_three_minutes_fails(monkeypatch, tmp_path, capsys):
    code, report = run_check(monkeypatch, tmp_path, capsys, "short", media(duration=181))
    assert code == 1
    assert report["passed"] is False


def test_missing_audio_fails(monkeypatch, tmp_path, capsys):
    code, report = run_check(monkeypatch, tmp_path, capsys, "short", media(audio=False))
    assert code == 1
    assert report["passed"] is False


def test_low_resolution_fails(monkeypatch, tmp_path, capsys):
    code, report = run_check(monkeypatch, tmp_path, capsys, "short", media(width=640))
    assert code == 1
    assert report["passed"] is False
