REWIND IPTV SOURCE — 0.6.7

Windows 10/11, 64-bit Intel or AMD PC. ARM and 32-bit Windows are not targeted.
The full Windows bundle includes Python, Qt and the FFmpeg playback libraries.
The small setup and GitHub source ZIP download them during installation.
You do not need to install Python, VLC or FFmpeg separately. No administrator
access is needed.
The IANA timezone database is included for provider catch-up timezones.

INSTALL FROM SETUP.EXE
Double-click Rewind-IPTV-0.6.7-Setup.exe and choose an installation folder.
Setup downloads the playback libraries and creates Desktop and Start menu
shortcuts. Close a previous Rewind window before running setup.

INSTALL FROM ZIP
1. Right-click the downloaded ZIP and choose Extract All.
2. Open the extracted rewind-iptv-windows folder.
3. Double-click Install Rewind.cmd and wait for "Installation complete".
4. Open Rewind IPTV from your Desktop or Start menu.

The small online installer and GitHub's Code > Download ZIP also work:
extract the entire ZIP and run Install Rewind.cmd. Missing runtime libraries
are downloaded from the pinned official package sources and verified before
installation. This first setup needs internet access and downloads about 130 MB.

The default app folder is %LOCALAPPDATA%\Programs\RewindIPTV.
You can delete the extracted download folder after installation succeeds.
To try it without installation, double-click Start Rewind.vbs in the
extracted folder. Start Rewind.cmd opens the same app with a console.
If Windows has disabled script launching on a managed PC, ask its administrator
about the restriction rather than changing the machine's security settings.

FIRST USE
Click Connect source and choose Xtream Codes for Live TV, Movies and Series,
or M3U playlist for Live TV. Use the same server address and credentials that
work in your existing player. Do not share your password or full playlist URL.
The local demo works offline using a bundled test-pattern video and artwork.

SAVE LOGIN
Leave "Remember my login and connect automatically next time" checked in
Connect source, then connect. Details are saved after a successful connection.
If you are already connected, click Save login in the sidebar. "Login saved"
confirms it; Rewind reconnects automatically next time. Uncheck Remember for
a session without saving. Forget saved source removes the stored login.

FULL SCREEN VIDEO
Click Full screen beside the player, double-click the video, or press F/F11.
Only the video fills the screen. Press Escape or click Exit full screen (Esc)
to return. Space pauses/resumes; the up/down arrows adjust volume. Each
multiview tile also has a Full screen button and keeps its existing stream.

WINDOW LAYOUT
Click Layout to move the sidebar to the right or put the playback controls
or programme guide above the video. Drag the dividers to resize the sidebar
and guide. Rewind remembers your choices. Reset layout restores the defaults.

MOVIES AND SERIES
Select a poster to see the synopsis, cast and rating supplied by your provider.
Click Play movie, or pick a season and episode and then click Play episode.

WATCH HISTORY
Open Watch history to resume a movie or episode where you left off. Start over
plays from the beginning. Completed videos are marked Watched. Rewind saves
progress automatically on this device for the connected account.

FEATURES
Live TV, 72-hour catch-up guide, movies, series with seasons and episodes,
provider posters and channel logos, and 2/4-channel multiview. Your provider
must supply the archive, artwork and enough simultaneous stream connections.
Codec support depends on the included Qt/FFmpeg playback backend.

SAVED DATA AND UPDATES
Settings, guide history and cached images are stored separately at:
  %LOCALAPPDATA%\RewindIPTV\data
Remembered login details are local JSON, not encrypted; protection comes from
your Windows user-folder permissions. Use Forget saved source to remove them.
Your Linux login is not automatically transferred; enter it on Windows.
Close Rewind before an update and run the new Setup.exe. Saved data
and the shortcut location are retained. The previous installed release stays
in the releases folder. No uninstall is needed before an update.

UNINSTALL
Close Rewind and open Settings > Apps > Rewind IPTV > Uninstall. You can also
run Uninstall Rewind.exe from the installation folder. Saved login, guide
history, watch history and cached artwork stay at %LOCALAPPDATA%\RewindIPTV\data.
For an older install without an uninstaller, install this version in the same
folder to add the Windows uninstall entry.

BUILD AND VALIDATION
This ZIP is assembled from the official Python Software Foundation Windows
runtime and official PyPI PySide6 Windows wheels. Package URLs and SHA-256
hashes are recorded in windows-runtime-lock.json and bundle-manifest.json.
The application and installer logic are tested on Linux; native Windows
startup, actual Windows audio/video and .lnk creation still need verification
on a Windows PC. This is an unsigned ZIP distribution, not an MSI installer.

SOURCE AND LICENSES
Application Python source is included in the rewind folder (MIT; see LICENSE).
Python's license is runtime\LICENSE.txt. PySide6, Shiboken and bundled Qt
third-party notices are included in runtime\Lib\site-packages and its
*.dist-info\licenses directories. Qt/PySide are dynamically loaded and may
be replaced with compatible builds. See https://doc.qt.io/qtforpython-6/licenses.html
for licensing/source information. See README.md for provider and feature details.
