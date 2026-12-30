from pathlib import Path
from types import SimpleNamespace

from yt_automator.ai_client import AIClient


class FakeFiles:
    def __init__(self):
        self.deleted = False

    def upload(self, *, file):
        assert Path(file).is_file()
        return SimpleNamespace(name="files/test-video", state=SimpleNamespace(name="ACTIVE"))

    def get(self, *, name):
        raise AssertionError("ACTIVE files should not need polling")

    def delete(self, *, name):
        assert name == "files/test-video"
        self.deleted = True


class FakeModels:
    def generate_content(self, *, model, contents, config):
        assert model == "review-model"
        assert len(contents) == 2
        return SimpleNamespace(text=(
            '{"verdict":"clear_for_adult_review","summary":"No material concern detected.",'
            '"issues":[],"confidence":0.91}'
        ))


class FakeClient:
    def __init__(self):
        self.files = FakeFiles()
        self.models = FakeModels()


def test_video_review_is_advisory_and_deletes_temporary_upload(tmp_path):
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"mock video")
    client = FakeClient()
    ai = AIClient("", ("review-model",), client=client)

    result = ai.review_video(video)

    assert result.verdict == "clear_for_adult_review"
    assert result.confidence == 0.91
    assert client.files.deleted is True


def test_video_review_fails_without_client(tmp_path):
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"mock video")
    ai = AIClient("", ("review-model",))

    try:
        ai.review_video(video)
    except Exception as exc:
        assert "Gemini API key" in str(exc)
    else:
        raise AssertionError("Review must fail closed without a configured client")
