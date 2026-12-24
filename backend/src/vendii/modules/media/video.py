"""Listing video processing: check the file is a real video of at most N seconds, strip its metadata (phones write
the GPS position into it), make a copy every browser plays, and take a poster frame.

Runs ffprobe/ffmpeg on files on disk (never the whole video in memory), so it works the same in the worker, inside the
upload request and in tests. Pure functions over paths: no database, no storage.
"""

from __future__ import annotations

import io
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_SECONDS = 30
# A phone rounds a 30-second clip to 30.03 s or so: the limit is what the seller sees, not the last frame.
TOLERANCE_S = 0.5
# What we keep as is (only the metadata goes): H.264 in MP4/MOV with AAC or MP3 sound, at most 1920 px on the long
# edge. Anything else (HEVC from iPhones, VP9/WebM, 4K) is converted to H.264 720p, which plays everywhere.
COPY_VIDEO = {"h264"}
COPY_AUDIO = {None, "aac", "mp3"}
COPY_CONTAINERS = ("mp4", "mov")
COPY_MAX_EDGE = 1920
OUT_MAX_EDGE = 1280
POSTER_MAX_EDGE = 1280
FFPROBE_TIMEOUT_S = 30
FFMPEG_TIMEOUT_S = 240


class VideoRejected(ValueError):
    """The file can't be a listing video. str(exc) is a short code the uploader shows a message for."""


@dataclass(frozen=True)
class Probe:
    duration_s: float
    width: int
    height: int
    video_codec: str
    audio_codec: str | None
    container: str
    rotation: int = 0

    @property
    def shown_size(self) -> tuple[int, int]:
        """Width and height as the video is watched (a phone filming upright stores it sideways plus a rotation)."""
        return (self.height, self.width) if self.rotation % 180 else (self.width, self.height)


@dataclass(frozen=True)
class ProcessedVideo:
    duration_ms: int
    width: int
    height: int
    video: Path        # MP4 (H.264), metadata stripped, ready to stream (moov first)
    poster: bytes      # WebP frame
    poster_width: int
    poster_height: int
    copied: bool       # True when the picture was kept as sent (no re-encode)


def probe(path: Path) -> Probe:
    try:
        # A fixed argument list (no shell), and the only path is a temp file we named ourselves.
        out = subprocess.run(  # noqa: S603
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],  # noqa: S607
            capture_output=True, timeout=FFPROBE_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired as exc:
        raise VideoRejected("unreadable") from exc
    if out.returncode != 0:
        raise VideoRejected("not_a_video")
    try:
        data = json.loads(out.stdout or b"{}")
    except ValueError as exc:
        raise VideoRejected("not_a_video") from exc
    return parse_probe(data)


def parse_probe(data: dict[str, Any]) -> Probe:
    """ffprobe's JSON → what we need. Separate from probe() so it is testable without ffmpeg."""
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    if video is None:
        raise VideoRejected("not_a_video")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = _float(fmt.get("duration")) or _float(video.get("duration"))
    if not duration or duration <= 0:
        raise VideoRejected("unreadable")
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if width <= 0 or height <= 0:
        raise VideoRejected("unreadable")
    return Probe(duration_s=duration, width=width, height=height, video_codec=str(video.get("codec_name") or ""),
                 audio_codec=str(audio.get("codec_name")) if audio and audio.get("codec_name") else None,
                 container=str(fmt.get("format_name") or ""), rotation=_rotation(video))


def check(p: Probe, max_seconds: int = MAX_SECONDS) -> None:
    if p.duration_s > max_seconds + TOLERANCE_S:
        raise VideoRejected("too_long")


def can_copy(p: Probe) -> bool:
    return (p.video_codec in COPY_VIDEO and p.audio_codec in COPY_AUDIO
            and any(c in p.container.split(",") for c in COPY_CONTAINERS)
            and max(p.width, p.height) <= COPY_MAX_EDGE)


def process(src: Path, workdir: Path, max_seconds: int = MAX_SECONDS) -> ProcessedVideo:
    """src → workdir/video.mp4 + a poster. Raises VideoRejected for anything that isn't a short, readable video."""
    p = probe(src)
    check(p, max_seconds)
    out = workdir / "video.mp4"
    copied = can_copy(p)
    common = ["-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1", "-dn", "-sn",
              "-t", str(max_seconds + TOLERANCE_S), "-movflags", "+faststart"]
    if copied:
        codecs = ["-c", "copy"]
    else:
        scale = (f"scale=w='if(gte(iw,ih),min({OUT_MAX_EDGE},iw),-2)':h='if(gte(iw,ih),-2,min({OUT_MAX_EDGE},ih))',"
                 "format=yuv420p")
        codecs = ["-vf", scale, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-profile:v", "high",
                  "-c:a", "aac", "-b:a", "128k", "-ac", "2"]
    _ffmpeg(["-i", str(src), *common, *codecs, str(out)])
    final = probe(out)
    w, h = final.shown_size
    frame = workdir / "poster.png"
    at = min(1.0, final.duration_s / 3)
    _ffmpeg(["-ss", f"{at:.2f}", "-i", str(out), "-frames:v", "1", "-map_metadata", "-1", str(frame)])
    poster, pw, ph = _poster_webp(frame.read_bytes())
    return ProcessedVideo(duration_ms=round(final.duration_s * 1000), width=w, height=h, video=out,
                          poster=poster, poster_width=pw, poster_height=ph, copied=copied)


def _ffmpeg(args: list[str]) -> None:
    try:
        out = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *args],  # noqa: S603, S607
                             capture_output=True, timeout=FFMPEG_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired as exc:
        raise VideoRejected("unreadable") from exc
    if out.returncode != 0:
        raise VideoRejected("unreadable")


def _poster_webp(png: bytes) -> tuple[bytes, int, int]:
    from PIL import Image

    with Image.open(io.BytesIO(png)) as frame:
        img = frame.convert("RGB")
    img.thumbnail((POSTER_MAX_EDGE, POSTER_MAX_EDGE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=80, method=4)
    return buf.getvalue(), img.width, img.height


def _float(v: object) -> float | None:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _rotation(stream: dict[str, Any]) -> int:
    for sd in stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return int(float(sd["rotation"])) % 360
            except (TypeError, ValueError):
                return 0
    try:
        return int((stream.get("tags") or {}).get("rotate", 0)) % 360
    except (TypeError, ValueError):
        return 0
