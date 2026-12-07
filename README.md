# Rewind IPTV

A native Linux and Windows desktop IPTV player with built-in video playback, channel search,
Movies, Series, provider posters and channel logos, two/four-channel multiview,
and a programme guide that goes back
**72 hours**. This is a separate Python/Qt
application, not a Linux build of Lume. No subscriptions, streams or provider
accounts are included.

## Downloads

- **Windows 10/11, 64-bit Intel or AMD.** Double-click the setup file and follow
  the prompts to choose an installation folder. Setup downloads about 130 MB
  of verified playback libraries and creates Desktop and Start menu shortcuts.
  [Windows setup EXE](downloads/Rewind-IPTV-0.6.6-Setup.exe)
- **Linux Mint 21+, Ubuntu 22.04+ and Debian 12+, 64-bit Intel or AMD.**
  Use the Linux setup to choose a folder or open the DEB to install through
  your package manager. [Linux setup](downloads/Rewind-IPTV-0.6.6-Linux-Setup.run) ·
  [Linux DEB](downloads/rewind-iptv_0.6.6_amd64.deb)

ZIP downloads are also available. On Windows, extract the ZIP and double-click
**Install Rewind.cmd**. On Linux, extract the ZIP and run `bash install.sh` in
the extracted folder. [Windows ZIP](downloads/Rewind-IPTV-Windows-Setup.zip?raw=true) ·
[Linux ZIP](downloads/rewind-iptv-0.6.6-linux.zip)

These builds include saved login, video-only full screen, catch-up, movies,
series, provider artwork and multiview. Close the app before an update; saved
accounts and guide history are retained. Windows playback still needs native
verification. The PowerShell setup's extraction and checksum checks are tested
on Linux.

If you used GitHub's **Code → Download ZIP** instead, extract the whole source
ZIP and run **Install Rewind.cmd** on Windows. The installer now downloads the
runtime when it is missing; a separate Python installation is not required.
Keep the extracted `rewind` and `assets` folders beside the installer.

## Start on Windows

Use the **Setup.exe** above for a guided installation. Close the app before an
update and run the new setup. Setup uses your Windows account without requiring
administrator access. The setup remembers your chosen folder for updates. To
remove the app, use **Settings → Apps → Rewind IPTV → Uninstall** or open
**Uninstall Rewind.exe** from its install folder. Your saved login and watch
history are kept.

If you used GitHub's **Code -> Download ZIP**, extract the entire archive and
run **Install Rewind.cmd** in the extracted repository folder. It downloads and
checks the pinned runtime automatically when needed, then creates shortcuts.
The [small installer](downloads/Rewind-IPTV-Windows-Setup.zip?raw=true) follows
the same setup process. Internet access is needed for the first installation.

Use the Windows x64 ZIP on Windows 10/11. Extract it completely and double-click
**Install Rewind.cmd** to install for your user and create Desktop and Start menu
shortcuts. Python, Qt and playback libraries are bundled. **Start Rewind.vbs**
runs directly from the extracted folder; **Start Rewind.cmd** opens a console.
See **README-WINDOWS.txt** in that bundle for updates and uninstall instructions.
Windows data is stored in `%LOCALAPPDATA%\RewindIPTV\data`; saved Linux settings
are not transferred automatically. The Windows ZIP is assembled on Linux;
native Windows playback and shortcuts require a check on a Windows PC.

To rebuild the bundle from the verified package lock, with FFmpeg available:

```sh
python3 build-windows.py --output rewind-iptv-windows.zip
```

To also make the small Windows installer (requires FFmpeg to generate its demo):

```sh
python3 build-windows-online.py --bundle rewind-iptv-windows.zip --output Rewind-IPTV-Windows-Setup.zip
```

Build the setup EXE from the small Windows ZIP with NSIS (`makensis`):

```sh
python3 build-installers.py windows --bundle Rewind-IPTV-Windows-Setup.zip
```

## Start on Linux

### Choose an installation folder

With Zenity installed, open a terminal in the directory where you saved the
installer and run:

```sh
bash Rewind-IPTV-0.6.6-Linux-Setup.run
```

Use the default location or browse for a folder. Setup shows the final path
before copying anything. Open **Rewind IPTV** in Applications after setup.
To remove it, choose **Uninstall Rewind IPTV** in Applications. Your saved login
and watch history are kept. To rebuild this installer, run
`python3 build-installers.py linux-setup`.

### System package installation

Double-click the `.deb` and choose **Install Package**. If your file manager
opens an archive preview, choose **Open with** and select your package installer.
Open **Rewind IPTV (System)** from Applications after installing. It uses the
same data folder as the ZIP installation and reuses its playback libraries if
available. The separate menu name lets you identify the package-managed copy.

The terminal equivalent is `sudo apt install ./rewind-iptv_0.6.6_amd64.deb`.
Use your package manager to remove this installation.
To rebuild the package locally, run `python3 build-installers.py linux` with
`dpkg-deb` available.

### Permanent installation and Desktop shortcut

After extracting this version, close the player and run this from the extracted
`rewind-iptv` folder:

```sh
bash install.sh
```

This installs the application under `~/.local/opt/rewind-iptv`, prepares a pinned
Python/Qt runtime, and creates **Rewind IPTV** shortcuts on your Desktop and in
the Applications menu. It uses no administrator privileges. The initial setup
may download the Qt packages; later launches reuse the installed runtime. Your
existing remembered source and SQLite guide history stay in their existing
data directory and are not copied into the installed application.

If your file manager asks, right-click the Desktop shortcut and choose
**Allow Launching**. Once installed, the application no longer depends on the
folder you extracted in Downloads or on the Desktop. To update, extract a new
release and run `bash install.sh` again. Startup checks complete before the
installer switches the `current` release link; the previous code release is
retained. Failed runtime checks keep the previous release active.

The release is a Python/Qt application installed on your machine, rather than
an AppImage containing a bundled interpreter. It uses the Python and Linux
libraries on that machine. To check the active installed version:

```sh
bash ~/.local/opt/rewind-iptv/launch.sh --version
```

Advanced options: `bash install.sh --no-desktop` creates only the folder/menu
entries, and `--desktop-dir /path/to/Desktop` chooses a custom Desktop location.
`--prefix /absolute/install/path` changes the permanent installation directory.

Use **Uninstall Rewind IPTV** from Applications to remove a copy installed with
`install.sh`. Saved account settings and guide history stay in the data directory.

### Run from the extracted folder

Requires Python **3.10 or newer**, an internet connection for the first launch,
and a Linux graphical desktop. Tested on Linux x86_64 with Qt 6.12 and FFmpeg.

On Ubuntu/Debian, install the runtime prerequisites:

```sh
sudo apt update
sudo apt install python3 python3-venv ffmpeg libxcb-cursor0 libxkbcommon-x11-0 libegl1 libgl1
```

Extract the download, open a terminal inside `rewind-iptv`, and run:

```sh
chmod +x launch.sh
./launch.sh --demo
```

The launcher creates a private Python environment in `.venv` and installs the two
Qt packages from `requirements.txt`. First launch downloads those packages;
subsequent launches reuse them. Demo mode generates a 12-second video with FFmpeg
and four days of sample schedules. **The demo is a test pattern, not live TV or
a recording of a broadcast.** FFmpeg is only needed to generate that demo; Qt
provides the actual player backend.

The launcher checks both pinned Qt package versions and imports before starting.
Incomplete or mismatched runtimes are repaired with the pinned requirements.
When available, Zenity or KDialog shows setup errors for launches without a
terminal. `./launch.sh --version` and `--help` work without installing Qt.

Start normally with `./launch.sh`. Choose **Connect source**, then enter either:

- **Xtream Codes:** server address, username and password. The app loads the live
  channel list, provider timezone and XMLTV guide automatically.
- **M3U playlist:** a complete playlist URL. The app discovers a guide from
  `x-tvg-url` or `url-tvg` in the playlist header, or you can supply an XMLTV URL.

For an M3U link, click **Connect source → M3U playlist**, paste the entire URL,
leave **Remember my login and connect automatically next time** checked,
then click **Connect**. Clear it to connect for this session only.
The saved source opens automatically on the next normal start. Launch without
`--demo` to restore it. If your provider supplies a separate XMLTV guide URL,
enter it in the guide address field when connecting.

### Clickable start shortcut

Once the app is installed and working, run this once from its folder:

```sh
bash install-shortcut.sh
```

This creates **Start Rewind.desktop** in the app folder and a **Rewind IPTV**
entry in your Applications menu. The shortcut opens your player normally, so
it restores a remembered source rather than loading the demo. Some file
managers require right-clicking the shortcut and selecting **Allow Launching**.
If your file manager opens `.desktop` files as text, launch **Rewind IPTV** from
the Applications menu instead. No administrator privileges are needed.

To add a Desktop shortcut for this extracted-folder mode, use
`bash install-shortcut.sh --desktop`. Permanent installation above is preferable
when you want to remove or move the downloaded folder later.

If you move the extracted app folder, rerun `install-shortcut.sh` there to update
the paths. To remove the shortcuts, delete `Start Rewind.desktop` and
`$XDG_DATA_HOME/applications/rewind-iptv.desktop` (normally
`~/.local/share/applications/rewind-iptv.desktop`).

Double-click a channel or click **Watch live** to watch it. Select a date in the
guide, select an available programme, then click **Watch replay**. Pause with
Space and use the scrubber to seek in replays. Click **Expand video** to hide
the sidebar and guide while keeping the app window and playback controls.
Choose **Restore layout** to bring them back. Click **Full screen**, double-click
the video, or press F/F11 to show only the video. Press Escape or click **Exit
full screen (Esc)** to return to the previous windowed view. Space toggles pause
in full screen, and the up/down arrow keys adjust volume. Search and category
filters are in the sidebar;
typing F or a space in a search field does not trigger playback shortcuts.

Use **Layout** to move the sidebar to the right, or put the playback controls
or programme guide above the video. Drag the dividers next to the sidebar and
guide to resize them. Rewind remembers the layout. **Reset layout** restores
the default arrangement.

## How three-day catch-up works

The guide offers Today, Yesterday, and the previous two dates. On the oldest
date, only programmes within the last **72 hours** are replayable. Explicit
provider archive depths are respected: a channel declaring one day will still
have a one-day playback window. The default for a catch-up enabled channel whose
provider omits its archive depth is three days, configurable up to 14 days when
connecting a source. A channel without catch-up support stays live only.

Click the playback bar or drag its handle to jump within a replay. The readout
shows the local broadcast time and the elapsed time in the programme as you
drag. On release, Rewind requests the selected part of the provider archive.
Xtream archive requests start at the beginning of the selected minute.

Playback requests recordings from your provider. The app cannot manufacture
missing recordings or extend a provider's retention. XMLTV feeds often omit old
listings; the app keeps previously downloaded guide history for up to 14 days
across refreshes and restarts. If an older day is empty on first use, use
**Fetch channel history** with an Xtream source to request its channel schedule.
Some providers do not support that API; in that case the guide needs historical
listings in the XMLTV feed or time to accumulate them locally.

Supported catch-up URL formats:

- Xtream `/timeshift/…`, including provider timezone conversion.
- M3U `xc` using the Xtream account embedded in the live channel URL.
- Flussonic (`flussonic`, `flussonic-hls`, `fs`), using `index.m3u8` or `mpegts` URLs.
- M3U `append`, `default` and `shift` templates with `{utc}`, `{utcend}`, `{start}`,
  `{end}`, `{lutc}`, `{duration}` and `{offset}` placeholders. Durations are seconds
  in templates and rounded-up minutes in Xtream paths. Unsupported templates
  report an error rather than sending a malformed archive request.

## Movies and Series

Connect with **Xtream Codes** and click **Movies** or **Series** in the sidebar.
These libraries are fetched on demand, using the same account and session as
Live TV. You do not need to enter your credentials again. M3U sources continue
to support Live TV; importing on-demand titles from M3U is not implemented.

Movie and series libraries have a poster grid, search, category filters, Reload
and paged browsing (100 titles per page). The catalog is cached in memory for
the current connection. Reload fetches it again from the provider.

Select a poster to see the title's synopsis, cast and rating, where your
provider supplies them. Click **Play movie** for a film. For a series, choose
a season and episode, then click **Play episode**. Movies and episodes use the normal player, with pause,
volume, seeking and fullscreen. **Back to Movies/Series** returns to the library
and stops playback. Choosing another section also stops the hidden player.

Container extensions and episode ids come from the provider. When a movie's
list entry omits its format, the app asks the movie-details endpoint before
playing it. Proprietary formats and unsupported codecs still depend on Qt's
FFmpeg backend.

### Watch history and resume

Open **Watch history** in the sidebar to find recently played movies and series
episodes. Choose **Resume** to return to your saved position or **Start over** to
begin again. The selected title and episode pages offer the same actions. When a
video reaches the end, it is marked **Watched** and **Play again** starts it from
the beginning.

Rewind saves the position every five seconds during playback and when you pause,
switch away, or close the app. The history belongs to the connected account and
stays on the device in `watch-history.sqlite3` in the Rewind data folder. It
records title and episode identifiers, progress and viewing dates. Resuming
requires a stream that supports seeking and a title still available in the
provider's library.

## Posters and channel logos

The app displays artwork supplied by your provider: Xtream movie and series
posters (`stream_icon`, `cover` and related fields), live-channel logos, and
M3U `tvg-logo` links. Relative links are supported. Channels show logo thumbnails,
including in multiview. The library shows large poster tiles and the selected
title has a larger cover next to its details. No extra account or API key is
needed. Titles without usable image links keep a placeholder; the app does not
search another service for matching artwork.

Images load and decode in the background as rows become visible. The private,
account-specific cache stores normalized PNG images under
`~/.local/share/rewind-iptv/artwork` with hashed filenames, a 128 MiB disk limit
and a 32 MiB memory limit. Cached images refresh after 30 days; failed links
back off for five minutes. Provider-hosted pictures can use the existing login
session; unrelated image hosts do not receive provider cookies.

You can remove the `artwork` folder with the app closed to clear cached images
without losing your source settings or programme guide. The local demo includes
sample posters and logos to preview the layout.

## Multiview

Click **Multiview** and choose a **2-channel** or **4-channel** layout. Then:

1. Choose a live channel in the sidebar.
2. Click a tile's slot button to select that slot.
3. Click **Add selected channel to slot …**.
4. Repeat for the other slots. Use **Listen** to choose the one audible tile.

Each tile has **Full screen** to expand just that tile without adding a provider
connection or changing which tile has audio. Escape returns to the grid.
Each tile has Stop; **Stop all** releases all streams. Reducing the layout from
four to two stops the hidden tiles. Leaving Multiview or closing the app also
stops every tile and clears its media source. The single player stops before
entering Multiview, so it does not consume a hidden fifth connection.

Each playing tile needs one simultaneous stream connection from your provider.
The UI displays the account's reported `max_connections` allowance and prevents
opening additional tiles beyond it. If no allowance is supplied, availability
depends on what the provider accepts. Other devices using the account can
consume some of that allowance. A four-tile layout does not grant four streams
to an account that only permits one or two.

The demo also includes sample movies, series episodes and multiview. Every demo
title and tile plays the same locally generated test pattern, not TV content.

Only HTTP(S) playlist and stream sources are supported in this first version.
DRM, recording, Stalker/MAG portals, proprietary catch-up formats and custom HTTP
header authentication are not implemented.

## Local settings

### Linux playback compatibility and support reports

Version 0.6.1 uses software video decoding by default on Linux to avoid unstable
hardware decoder/driver paths. This can increase CPU usage, especially with
several HD multiview tiles. Use `./launch.sh --hardware-decoding` to request
automatic hardware decoding again, or `./launch.sh --safe-playback` to also
request software graphics while troubleshooting.

Streams that cannot load within 20 seconds, or stop making playback progress
for 30 seconds, are released. The player shows **Retry** so you can try again or
switch channels. Teardown is deferred until the backend's error callback has
returned. A failed multiview slot frees its connection allowance.

On Linux, the launcher records each session's exit code/signal and a small
playback summary in the private data directory. It retains the latest report
and at most five sessions' progress/native Python stacks. It does not save raw
provider/FFmpeg stderr, account details, media URLs or programme titles. Nothing
is uploaded automatically. To print the report after an unexpected closure:

```sh
~/.local/opt/rewind-iptv/launch.sh --diagnostics
```

The JSON summary is at `~/.local/share/rewind-iptv/diagnostics/latest-report.json`
(or under your configured data directory). Native stack files are private and
may include local installation paths. This report distinguishes a native signal
from a normal exit; it cannot by itself establish why a graphics driver failed
or whether a SIGKILL was caused by the Linux out-of-memory killer.

### Saved accounts and guide

**Remember my login and connect automatically next time** is checked by default
in the connection dialog. Details are saved only after a successful connection.
Uncheck it for a session without saving, or click **Save login** in the sidebar
after connecting. **Login saved** confirms success. Saved accounts reconnect
automatically on normal startup, and the connection dialog prefills the latest
account details with the password masked. A failed connection leaves previously
saved details intact. Remembered source details, including credentials, are stored as JSON
with mode `0600` in a `0700` data directory on Linux. Windows uses your user
profile's inherited folder permissions. This is permission protection, not
encryption. **Forget saved source** removes them. No provider credentials are
needed to try the demo or run the tests.

Guide history is stored separately in SQLite. The default data directory is
`$XDG_DATA_HOME/rewind-iptv`, or `~/.local/share/rewind-iptv` when unset. To use an
isolated directory, run `./launch.sh --data-dir /path/to/data`. Delete that
directory to clear the guide history and remembered source completely.

## Tests

Core tests use only the Python standard library:

```sh
python3 -m unittest tests.test_core -v
```

After the first launch installs Qt, run the complete suite:

```sh
.venv/bin/python -m unittest discover -s tests -v
```

The UI tests use Qt's offscreen platform. They generate video locally, decode
real frames, exercise pause/seek/volume/fullscreen controls and channel search,
and use a local HTTP test provider to check Xtream login, XMLTV ingestion,
archived-schedule fetching and MPEG-TS catch-up playback over HTTP. FFmpeg is
required for these tests. To test under an existing X11 display instead, set
`QT_QPA_PLATFORM=xcb` and the appropriate `DISPLAY`.

## Troubleshooting

- **Pasted username contains surrounding spaces:** version 0.1.4 removes
  leading/trailing whitespace from Xtream usernames, including restored saved
  settings. This matches Lume's login form. Whitespace inside a username is
  retained; passwords are preserved exactly. A username containing only
  whitespace is rejected before contacting the provider.
- **Lume accepts your credentials but Rewind does not:** version 0.1.3 matches
  Lume's exact catalog User-Agent (`VLC/3.0.20 LibVLC/3.0.20`), maintains
  in-memory session cookies across login, categories, channels, guide and history
  requests, and serializes those requests for each source. It also accepts
  Xtream lists encoded as objects and preserves provider-specific query
  parameters. Error messages identify whether login or channel loading failed.
  In Rewind, choose **Xtream Codes** and copy the same server address (including
  scheme and port), username and password used in Lume. Stop playback in Lume
  during the test so the two players do not compete for the account's active
  stream allowance. Matching these request features does not reproduce Apple's
  entire URLSession network stack or establish the provider's rejection reason.
- **HTTP 512 but VLC works:** 512 has no standard HTTP meaning; the server or
  an intermediary supplies it. Version 0.1.2 uses a conventional VLC User-Agent
  for playlist, Xtream API and XMLTV downloads because some providers reject
  unfamiliar client names. This addresses that specific compatibility case;
  it does not establish what a particular provider means by 512. Video playback
  still uses Qt Multimedia's own network stack and request headers.
- **Nothing happens after Connect:** version 0.1.1 shows an indeterminate loading
  bar under Connect source, the connected channel count, and a visible error
  dialog if the source fails. The initial window also fits the screen height so
  status messages stay visible on laptops. HTTP errors, refused accounts,
  timeouts and wrong playlist/API response types have separate messages; these
  messages omit credentials. M3U downloads can be up to 128 MB and gzip-compressed
  playlists are accepted. Xtream server addresses pasted with `player_api.php`,
  `get.php` or `xmltv.php` are normalized before API requests.
- **Qt xcb plugin cannot load:** install the X11 packages listed above. Wayland
  users can also try `QT_QPA_PLATFORM=wayland ./launch.sh`.
  The launcher now checks the xcb plugin's native dependencies before starting
  the window. If libraries are missing, it lists them and provides an
  Ubuntu/Debian install command instead of letting Qt abort. Python packages
  do not need reinstalling. Run `sudo apt update` first if your package manager
  cannot locate a package.
- **Audio:** the launcher uses the PulseAudio backend, including PipeWire's
  PulseAudio compatibility service. Ensure your desktop audio service is running.
  You can override it with `QT_AUDIO_BACKEND=pipewire` if your Qt installation and
  distribution provide that backend.
- **Playback fails:** check that the provider supports the recording, that the
  account is not already using its connection allowance, and that its codecs
  are supported by Qt's FFmpeg backend. Test **Watch live** separately.
- **Guide refresh fails:** previously imported history remains available. Check
  the XMLTV address and try refreshing again.

## License

Application source: MIT, see `LICENSE`. Qt for Python / PySide6 and its bundled
Qt/FFmpeg libraries have their own licenses. Dependencies are downloaded from
PyPI, not bundled in this source archive. Their license notices are included in
the installed packages. See [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html).
