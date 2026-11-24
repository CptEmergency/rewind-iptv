"""Generate a local test video and schedule. No remote streams or accounts."""

import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from .core import UTC, Channel, Programme, Source


def create_demo(directory: Path):
    video = directory / "demo.mp4"
    bundled = Path(__file__).resolve().parents[1] / "assets/demo.mp4"
    if not video.exists() and bundled.is_file():
        shutil.copyfile(bundled, video)
    if not video.exists():
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise ValueError("Demo video needs FFmpeg. Install it with your Linux package manager, then try again.")
        result = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                                 "testsrc2=size=960x540:rate=24", "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100",
                                 "-t", "12", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                                 "-c:a", "aac", "-movflags", "+faststart", str(video)], capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError("FFmpeg could not generate the demo video.")
    source = Source(kind="demo", address="local-demo")
    channels = [Channel("demo-news", "Rewind News", video.as_uri(), "demo-news", "Demo channels", "xtream", 3, demo=True),
                Channel("demo-nature", "Field & Frame", video.as_uri(), "demo-nature", "Demo channels", "xtream", 7, demo=True),
                Channel("demo-live", "Studio Live", video.as_uri(), "demo-live", "Demo channels", demo=True)]
    for channel in channels:
        channel.logo_url = (Path(__file__).resolve().parents[1] / "assets/rewind.svg").as_uri()
    anchor = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    programmes = []
    titles = ["The Morning Edition", "Around the World", "The Long View", "Evening Stories", "After Hours", "First Light"]
    for channel in channels:
        for hour in range(-96, 48):
            start = anchor + timedelta(hours=hour)
            title = titles[(hour // 2) % len(titles)] if channel.key == "demo-news" else (
                ["Coastal Trails", "Wild Horizons", "Quiet Places", "The Living Planet"][hour % 4]
                if channel.key == "demo-nature" else "Studio Session")
            programmes.append(Programme(channel.epg_id, title, start, start + timedelta(hours=1),
                                        "Demo programme • local test video. Connect your own source for real television."))
    return source, channels, programmes
