"""Recap fonts and voice where macOS Arial and `say` do not exist (the Docker image, FEAT-024)."""

import subprocess
import wave

import pytest

from app import config, genmedia, recap


def _only(*names):
    return lambda name: f"/usr/bin/{name}" if name in names else None


@pytest.fixture(autouse=True)
def no_paid_tts(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", None)
    monkeypatch.setattr(config, "TTS_PROVIDER", "auto")


def _fake_espeak(calls, real_run=subprocess.run):
    """Stands in for espeak-ng (writes its 22 kHz wav); ffmpeg still runs for real."""
    def run(cmd, **kw):
        if cmd[0] != "espeak-ng":
            return real_run(cmd, **kw)
        calls.append(cmd)
        with wave.open(cmd[cmd.index("-w") + 1], "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x01\x00" * 22050)
        return subprocess.CompletedProcess(cmd, 0)
    return run


@pytest.mark.parametrize("language,voice", [("es", "es-419"), ("en", "en-us")])
def test_speak_uses_espeak_when_say_is_missing(tmp_path, monkeypatch, language, voice):
    calls = []
    monkeypatch.setattr(genmedia.shutil, "which", _only("espeak-ng"))
    monkeypatch.setattr(genmedia.subprocess, "run", _fake_espeak(calls))
    out = tmp_path / "intro.wav"
    seconds, desc = genmedia.speak("-5% hola", out, language)
    assert desc == f"espeak-ng ({voice})" and genmedia.tts_engine() == "espeak-ng"
    cmd = calls[0]
    assert cmd[cmd.index("-v") + 1] == voice and cmd[cmd.index("-s") + 1] == str(genmedia.SAY_RATE)
    assert cmd[-2:] == ["--", "-5% hola"]                       # text is never read as an option
    with wave.open(str(out), "rb") as w:
        assert w.getframerate() == 44100
    assert seconds == pytest.approx(1.0, abs=0.05)


def test_say_wins_over_espeak_and_no_engine_is_reported_as_synthetic(tmp_path, monkeypatch):
    monkeypatch.setattr(genmedia.shutil, "which", _only("say", "espeak-ng"))
    assert genmedia.tts_engine() == "say"
    monkeypatch.setattr(genmedia.shutil, "which", _only())
    assert "synthetic fallback" in genmedia.speak("hola", tmp_path / "a.wav", "es")[1]


def test_font_falls_back_to_liberation_sans(monkeypatch):
    tried = []

    def truetype(path, size):
        tried.append(path)
        if "liberation" not in path:
            raise OSError(path)
        return path

    monkeypatch.setattr(recap.ImageFont, "truetype", truetype)
    assert recap._font(20, bold=True).endswith("LiberationSans-Bold.ttf")
    assert recap._font(20).endswith("LiberationSans-Regular.ttf")
    assert tried[0].endswith("Arial Bold.ttf")                  # macOS Arial is still tried first
