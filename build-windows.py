"""Assemble the x64 Windows ZIP on Linux or Windows from official packages."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path


def verified_download(item, directory):
    path = directory / item["filename"]
    if not path.exists():
        print("Downloading", path.name, flush=True)
        temporary = path.with_suffix(path.suffix + ".part")
        urllib.request.urlretrieve(item["url"], temporary)
        temporary.replace(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
        raise ValueError("Package checksum mismatch: " + path.name)
    return path


def unpack(archive, destination, prefix=""):
    with zipfile.ZipFile(archive) as package:
        for entry in package.infolist():
            if not entry.filename.startswith(prefix) or entry.is_dir():
                continue
            relative = Path(entry.filename[len(prefix):])
            target = (destination / relative).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise ValueError("Invalid package path")
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(entry) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


def build(root, downloads, output):
    from rewind import __version__
    lock = json.loads((root / "windows-runtime-lock.json").read_text())
    downloads.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rewind-windows-") as temporary:
        bundle = Path(temporary) / "rewind-iptv-windows"
        bundle.mkdir()
        runtime = bundle / "runtime"
        unpack(verified_download(lock["python"], downloads), runtime, "tools/")
        site_packages = runtime / "Lib/site-packages"
        for wheel in lock["wheels"]:
            unpack(verified_download(wheel, downloads), site_packages)
        # Development/linker objects are not runtime dependencies and can exceed
        # Windows' ordinary extraction path limits inside a user's profile.
        for path in site_packages.rglob("*"):
            if path.is_file() and path.suffix.lower() in {".obj", ".lib", ".pdb"}:
                path.unlink()
        # Standard installed-style Python layout, without inheriting PYTHONPATH,
        # a system Python installation, registry paths or user site-packages.
        (runtime / "python313._pth").write_text(".\nLib\nDLLs\nLib/site-packages\nimport site\n", encoding="ascii")
        for path in (root / "rewind").glob("*.py"):
            target = bundle / "rewind" / path.name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(path, target)
        (bundle / "assets").mkdir()
        for pattern in ("*.svg", "*.ico"):
            for path in (root / "assets").glob(pattern):
                shutil.copyfile(path, bundle / "assets" / path.name)
        # A bundled sample makes --demo work without a separate FFmpeg install.
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "testsrc2=size=960x540:rate=24",
                        "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100",
                        "-t", "12", "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart",
                        str(bundle / "assets/demo.mp4")], check=True)
        for name in ("Start Rewind.cmd", "Start Rewind.vbs", "Install Rewind.cmd",
                     "windows-bootstrap.py", "windows-shortcuts.ps1", "README-WINDOWS.txt",
                     "README.md", "requirements.txt", "requirements-windows.txt", "LICENSE", "windows-runtime-lock.json"):
            content = (root / name).read_bytes()
            if name.endswith((".cmd", ".vbs", ".ps1", ".txt")):
                content = content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            (bundle / name).write_bytes(content)
        manifest = {"version": __version__, "platform": "Windows x64", "packages": lock,
                    "sha256": {str(p.relative_to(bundle)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted(bundle.rglob("*")) if p.is_file()}}
        (bundle / "bundle-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print("Compressing Windows bundle...", flush=True)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    archive.write(path, str(path.relative_to(bundle.parent)))
        with zipfile.ZipFile(output) as archive:
            if archive.testzip() is not None:
                raise ValueError("ZIP integrity check failed")
        print(f"Created and verified {output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--downloads", type=Path, default=Path(".windows-downloads"))
    parser.add_argument("--output", type=Path, default=Path("rewind-iptv-windows.zip"))
    args = parser.parse_args()
    build(Path(__file__).resolve().parent, args.downloads.resolve(), args.output.resolve())
