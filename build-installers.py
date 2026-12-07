"""Build the Linux and Windows installers for Rewind IPTV."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from rewind import __version__
from rewind.install import release_files
from rewind.startup import DEBIAN_PACKAGES


ROOT = Path(__file__).resolve().parent


def copy_file(source, destination, mode=0o644):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(mode)


def build_deb(output):
    with tempfile.TemporaryDirectory(prefix="rewind-deb-") as directory:
        package = Path(directory)
        app = package / "usr/share/rewind-iptv"
        for file in release_files(ROOT):
            relative = file.relative_to(ROOT)
            copy_file(file, app / relative, 0o755 if file.suffix == ".sh" else 0o644)
        builder_files = ROOT / "packaging/linux"
        copy_file(builder_files / "rewind-iptv", package / "usr/bin/rewind-iptv", 0o755)
        desktop_id = "io.github.CptEmergency.RewindIPTV"
        copy_file(builder_files / f"{desktop_id}.desktop", package / f"usr/share/applications/{desktop_id}.desktop")
        copy_file(ROOT / "assets/rewind.svg", package / f"usr/share/icons/hicolor/scalable/apps/{desktop_id}.svg")
        copy_file(ROOT / "LICENSE", package / "usr/share/doc/rewind-iptv/copyright")
        dependencies = ["python3 (>= 3.10)", "python3-venv", "libc6 (>= 2.34)", "ca-certificates",
                        "zenity", "libpulse0", "libfontconfig1", "libglib2.0-0t64 | libglib2.0-0"]
        dependencies += sorted(set(DEBIAN_PACKAGES.values()))
        control = package / "DEBIAN/control"
        control.parent.mkdir()
        control.write_text(
            f"Package: rewind-iptv\nVersion: {__version__}\nArchitecture: amd64\n"
            "Maintainer: Rewind IPTV <CptEmergency@users.noreply.github.com>\n"
            "Section: video\nPriority: optional\n"
            f"Depends: {', '.join(dependencies)}\n"
            "Description: Desktop player for live TV, movies and series\n"
            " Rewind IPTV plays IPTV sources with provider catch-up and watch history.\n"
            " The playback libraries are downloaded on the first launch.\n",
            encoding="utf-8",
        )
        control.chmod(0o644)
        package.chmod(0o755)
        for directory in package.rglob("*"):
            if directory.is_dir():
                directory.chmod(0o755)
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(package), str(output)], check=True)


def build_linux_setup(output):
    with output.open("wb") as setup:
        setup.write((ROOT / "packaging/linux/setup.sh").read_bytes())
        with tarfile.open(fileobj=setup, mode="w:gz") as payload:
            for source in release_files(ROOT):
                payload.add(source, arcname=source.relative_to(ROOT))
    output.chmod(0o755)


def unpack_windows_setup(bundle, folder):
    prefix = "rewind-iptv-windows-online/"
    with zipfile.ZipFile(bundle) as archive:
        manifest = json.loads(archive.read(prefix + "bundle-manifest.json"))
        if manifest["version"] != __version__:
            raise ValueError("The Windows setup ZIP must match this release's app version.")
        for name in archive.namelist():
            relative = PurePosixPath(name.removeprefix(prefix))
            if not name.startswith(prefix) or relative.is_absolute() or ".." in relative.parts or "\\" in name:
                raise ValueError("Unexpected path in the Windows setup ZIP.")
            if name.endswith("/"):
                continue
            content = archive.read(name)
            if relative.as_posix() != "bundle-manifest.json":
                expected = manifest["sha256"].get(relative.as_posix())
                if hashlib.sha256(content).hexdigest() != expected:
                    raise ValueError(f"Windows setup ZIP verification failed for {relative}")
            target = folder / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        missing = [name for name in manifest["sha256"] if not name.startswith("runtime/") and not (folder / name).is_file()]
        if missing:
            raise ValueError(f"Incomplete Windows setup ZIP: {missing[0]}")


def build_exe(bundle, output, compiler):
    with tempfile.TemporaryDirectory(prefix="rewind-exe-") as directory:
        payload = Path(directory) / "payload"
        unpack_windows_setup(bundle, payload)
        subprocess.run([compiler, f"-DVERSION={__version__}", f"-DPAYLOAD={payload}", f"-DOUTPUT={output}",
                        str(ROOT / "packaging/windows/setup.nsi")], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    platform = parser.add_subparsers(dest="platform", required=True)
    linux = platform.add_parser("linux", help="Build an amd64 .deb package")
    linux.add_argument("--output", type=Path, default=Path(f"rewind-iptv_{__version__}_amd64.deb"))
    linux_setup = platform.add_parser("linux-setup", help="Build the graphical Linux .run installer")
    linux_setup.add_argument("--output", type=Path, default=Path(f"Rewind-IPTV-{__version__}-Linux-Setup.run"))
    windows = platform.add_parser("windows", help="Build the Windows setup .exe")
    windows.add_argument("--bundle", type=Path, default=ROOT / "downloads/Rewind-IPTV-Windows-Setup.zip")
    windows.add_argument("--output", type=Path, default=Path(f"Rewind-IPTV-{__version__}-Setup.exe"))
    windows.add_argument("--makensis", default="makensis")
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.platform == "linux":
        build_deb(output)
    elif args.platform == "linux-setup":
        build_linux_setup(output)
    else:
        build_exe(args.bundle, output, args.makensis)
    print(f"Built {output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
