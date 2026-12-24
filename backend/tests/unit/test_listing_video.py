"""Listing videos: at most 30 seconds, checked from the file itself; metadata (GPS) stripped; a copy every browser
plays (H.264 MP4, moov first) and a poster frame. The ffmpeg tests skip where ffmpeg isn't installed."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from vendii.modules.media import video

FFMPEG = shutil.which("ffmpeg") and shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")


def probe_json(duration: str | None = "12.5", codec: str = "h264", audio: str | None = "aac", fmt: str = "mov,mp4,m4a",
               width: int = 1920, height: int = 1080, rotation: int | None = None) -> dict:
    v: dict = {"codec_type": "video", "codec_name": codec, "width": width, "height": height}
    if rotation is not None:
        v["side_data_list"] = [{"side_data_type": "Display Matrix", "rotation": rotation}]
    streams = [v] + ([{"codec_type": "audio", "codec_name": audio}] if audio else [])
    return {"streams": streams, "format": {"format_name": fmt, **({"duration": duration} if duration else {})}}


def test_probe_reads_length_size_and_codecs() -> None:
    p = video.parse_probe(probe_json())
    assert (p.duration_s, p.width, p.height, p.video_codec, p.audio_codec) == (12.5, 1920, 1080, "h264", "aac")
    assert video.can_copy(p)


def test_a_phone_filming_upright_is_shown_upright() -> None:
    p = video.parse_probe(probe_json(width=1920, height=1080, rotation=-90))
    assert p.shown_size == (1080, 1920)


def test_thirty_seconds_passes_and_thirty_one_does_not() -> None:
    video.check(video.parse_probe(probe_json(duration="30.04")))   # a phone's "30 s" clip
    with pytest.raises(video.VideoRejected, match="too_long"):
        video.check(video.parse_probe(probe_json(duration="31.0")))
    video.check(video.parse_probe(probe_json(duration="44")), max_seconds=45)   # the owner can raise it


def test_sound_only_or_a_cover_picture_is_not_a_video() -> None:
    with pytest.raises(video.VideoRejected, match="not_a_video"):
        video.parse_probe({"streams": [{"codec_type": "audio", "codec_name": "aac"}], "format": {"duration": "3"}})
    with pytest.raises(video.VideoRejected, match="not_a_video"):   # an MP3's album art is a "video stream"
        video.parse_probe({"streams": [{"codec_type": "video", "codec_name": "mjpeg", "width": 500, "height": 500,
                                        "disposition": {"attached_pic": 1}}], "format": {"duration": "3"}})
    with pytest.raises(video.VideoRejected, match="unreadable"):
        video.parse_probe(probe_json(duration=None))


def test_what_browsers_cant_play_everywhere_is_converted() -> None:
    assert not video.can_copy(video.parse_probe(probe_json(codec="hevc")))          # iPhone default
    assert not video.can_copy(video.parse_probe(probe_json(codec="vp9", fmt="matroska,webm")))
    assert not video.can_copy(video.parse_probe(probe_json(width=3840, height=2160)))   # 4K: too heavy to stream
    assert not video.can_copy(video.parse_probe(probe_json(audio="pcm_s16le")))


def _make(path: Path, *args: str) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(path)], check=True)
    return path


def _tags(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json", str(path)],
                         capture_output=True, check=True).stdout
    return json.loads(out)


@needs_ffmpeg
def test_an_h264_clip_is_kept_but_its_location_is_removed(tmp_path: Path) -> None:
    src = _make(tmp_path / "in.mp4", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25", "-f", "lavfi", "-i", "sine",
                "-t", "3", "-c:v", "libx264", "-c:a", "aac", "-metadata", "location=+41.3275+019.8187/",
                "-metadata", "title=private")
    assert "location" in json.dumps(_tags(src))
    out = video.process(src, tmp_path)
    assert out.copied and (out.width, out.height) == (640, 360) and 2900 <= out.duration_ms <= 3100
    tags = json.dumps(_tags(out.video))
    assert "location" not in tags and "private" not in tags
    assert b"41.3275" not in out.video.read_bytes()
    assert out.poster[:4] == b"RIFF" and out.poster[8:12] == b"WEBP"


@needs_ffmpeg
def test_webm_is_converted_to_mp4(tmp_path: Path) -> None:
    src = _make(tmp_path / "in.webm", "-f", "lavfi", "-i", "testsrc=size=480x640:rate=25", "-t", "2",
                "-c:v", "libvpx-vp9", "-b:v", "200k")
    out = video.process(src, tmp_path)
    assert not out.copied and (out.width, out.height) == (480, 640)
    final = video.probe(out.video)
    assert final.video_codec == "h264" and "mp4" in final.container


@needs_ffmpeg
def test_too_long_and_not_a_video_are_refused(tmp_path: Path) -> None:
    long = _make(tmp_path / "long.mp4", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=5", "-t", "32", "-c:v", "libx264")
    with pytest.raises(video.VideoRejected, match="too_long"):
        video.process(long, tmp_path)
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"\x00\x01not a video" * 5000)
    with pytest.raises(video.VideoRejected, match="not_a_video"):
        video.process(junk, tmp_path)
