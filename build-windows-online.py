"""Make a small online Windows installer from the verified full Windows bundle."""

import argparse
import hashlib
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path


INSTALLER = r'''@echo off
setlocal DisableDelayedExpansion
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0windows-online-setup.ps1"
if errorlevel 1 goto failed
echo.
echo Installation complete. Open the Rewind IPTV Desktop shortcut.
pause
exit /b 0
:failed
echo.
echo Setup could not finish. Check the error above and your internet connection.
pause
exit /b 1
'''

README = '''REWIND IPTV -- SMALL WINDOWS ONLINE INSTALLER

Windows 10/11, 64-bit Intel or AMD PC.

1. Right-click the ZIP and choose Extract All.
2. Open the extracted rewind-iptv-windows-online folder.
3. Double-click Install Rewind.cmd.
4. Keep the setup window open while it downloads the required libraries.
5. When installation completes, open the Rewind IPTV Desktop shortcut.

This small ZIP downloads about 130 MB from the official Python and PyPI
package servers on first use. Internet access is needed during installation.
Downloaded packages and extracted files are checked against pinned SHA-256
hashes before installation. No separate Python install or administrator
access is required. Setup does not request your provider account details.

Close an existing Rewind app before updating. No uninstall is needed.
Existing saved login, guide history and shortcuts are retained.
Remove the extracted folder after successful installation if desired.

The player includes saved login, video-only full screen, live TV,
72-hour catch-up, movies, series, artwork and multiview.
Click Save login, or leave Remember my login checked when connecting.
Click Full screen or double-click the video; Escape returns.
Use Layout to move the sidebar, playback controls or guide. Drag the
dividers to resize the sidebar and programme guide.
Select a movie or series poster to see its synopsis, cast, rating and
playback options. The details come from your provider.
Open Watch history to resume a movie or episode from your saved position.

Application code matches the full Windows bundle. A compact offline demo
video is included. Actual Windows playback and shortcut creation still
need a check on Windows; setup extraction and verification are tested on Linux.
'''


def windows_text(text):
    return text.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8')


def build(full_bundle, output):
    root = Path(__file__).resolve().parent
    prefix = 'rewind-iptv-windows/'
    with tempfile.TemporaryDirectory(prefix='rewind-online-build-') as temporary:
        folder = Path(temporary) / 'rewind-iptv-windows-online'
        folder.mkdir()
        with zipfile.ZipFile(full_bundle) as package:
            manifest = json.loads(package.read(prefix + 'bundle-manifest.json'))
            for entry in package.infolist():
                if not entry.filename.startswith(prefix) or entry.is_dir():
                    continue
                name = entry.filename[len(prefix):]
                if name.startswith('runtime/'):
                    continue
                target = (folder / name).resolve()
                if not target.is_relative_to(folder):
                    raise ValueError('Invalid bundle path')
                data = package.read(entry)
                if name in manifest['sha256']:
                    assert hashlib.sha256(data).hexdigest() == manifest['sha256'][name], name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        (folder / 'Install Rewind.cmd').write_bytes(windows_text(INSTALLER))
        (folder / 'READ-ME-FIRST.txt').write_bytes(windows_text(README))
        (folder / 'windows-online-setup.ps1').write_bytes(windows_text((root / 'windows-online-setup.ps1').read_text()))
        for name in ('README.md', 'README-WINDOWS.txt'):
            (folder / name).write_bytes(windows_text((root / name).read_text()))
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                        '-i', 'smptebars=size=640x360:rate=24', '-f', 'lavfi', '-i',
                        'sine=frequency=220:sample_rate=44100', '-t', '12', '-c:v', 'libx264',
                        '-preset', 'medium', '-crf', '30', '-pix_fmt', 'yuv420p', '-c:a',
                        'aac', '-b:a', '32k', '-movflags', '+faststart', str(folder / 'assets/demo.mp4')], check=True)
        for path in folder.rglob('*'):
            if path.is_file() and path.name != 'bundle-manifest.json':
                manifest['sha256'][path.relative_to(folder).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        (folder / 'bundle-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as package:
            for path in sorted(folder.rglob('*')):
                if path.is_file():
                    package.write(path, path.relative_to(folder.parent).as_posix())
        with zipfile.ZipFile(output) as package:
            assert package.testzip() is None
        output.with_suffix(output.suffix + '.sha256').write_text(
            hashlib.sha256(output.read_bytes()).hexdigest() + '  ' + output.name + '\n')
        print(f'Created and verified {output}: {output.stat().st_size:,} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('Rewind-IPTV-Windows-Setup.zip'))
    args = parser.parse_args()
    build(args.bundle.resolve(), args.output.resolve())
