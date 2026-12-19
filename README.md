# M3U Web Picker

Third-party software, data and artwork credits are available in **Settings → Open Source & Credits**, with a downloadable archive of the installed image's full license and copyright notices. This image includes Debian's GPL-licensed FFmpeg and Comskip builds. See [third-party notices and source-distribution details](docs/THIRD-PARTY-NOTICES.md).

Turn a large IPTV catalog into the channels you actually watch. M3U Web Picker combines a curated M3U/XMLTV lineup, sports event channels, a browser TV guide, DVR, and Roku/Cast playback. It can also build continuous TV and movie channels from an accessible Plex library.

The app runs in Docker on Windows, macOS, and Linux. Start with a [packaged installer](#install-recommended) or the [published Compose configuration](#install-with-docker-compose). Git and a local image build are only needed for development.

## What it does

- **Channels and guide:** load an M3U URL/file or Xtream provider, choose and reorder channels, and combine provider XMLTV with optional public guide sources.
- **Sports Automation:** follow teams and leagues, generate temporary event channels, and try ordered fallback providers when the primary provider has no usable feed.
- **Browser playback:** watch live TV, use Picture-in-Picture, or listen to an audio-only stream. Android phones can hand playback to VLC.
- **DVR:** record a program or series, browse completed recordings, and optionally remove commercials and convert recordings to H.265/MKV.
- **TV devices:** browse the native Roku guide, send playback from the browser to Roku or Google Cast, or use the virtual HDHomeRun interface with compatible clients.
- **Plex custom channels — experimental:** create continuous show channels, movie genre channels, and optional nostalgia commercial breaks from your own media.
- **Movie lighting — experimental:** create named rooms, each with one Roku, several compatible lights, and separate playing and paused brightness settings.
- **VPN — development preview:** import and test a WireGuard profile, relay provider streams through Gluetun, retain an applied configuration, and view VPN power/status/public IP. Packaged installers bundle and supervise the production host helpers. Fresh-machine/reboot and additional-provider acceptance testing remain outstanding; see [VPN development and limitations](docs/VPN-DEVELOPMENT.md).

## Install (recommended)

1. Install and start **Docker Desktop** on Windows/macOS, or **Docker Engine with Compose v2** on Linux. Docker Desktop must use Linux containers.
2. Download the installer for your computer from the [latest release](https://github.com/zschmook/m3u-web-picker/releases/latest):

   | System | Download |
   | --- | --- |
   | Windows | [M3U-Web-Picker-Windows-Setup.exe](https://github.com/zschmook/m3u-web-picker/releases/latest/download/M3U-Web-Picker-Windows-Setup.exe) |
   | macOS | [M3U-Web-Picker-macOS.dmg](https://github.com/zschmook/m3u-web-picker/releases/latest/download/M3U-Web-Picker-macOS.dmg) |
   | Linux | [M3U-Web-Picker-Linux.tar.gz](https://github.com/zschmook/m3u-web-picker/releases/latest/download/M3U-Web-Picker-Linux.tar.gz) |

3. Run the installer. On macOS, open the DMG and Control-click **Install M3U Web Picker → Open**; the package is unsigned. On Linux, extract the archive and run the executable from a terminal; a Python fallback is included.
4. Open [http://localhost:9999](http://localhost:9999) and complete first-run setup.

The installer downloads a published release and pulls its matching Docker image. It detects the host's LAN address, configures persistent storage, and opens setup. You do not need Git, Python, a GitHub login, or a separate host FFmpeg installation. Docker itself must already be installed and running.

For an existing installation, choose **UPGRADE (UP)** to keep settings and recordings. **CLEAN (CL)** requires typing `CLEAN` before deleting saved application data; the separate DVR recording folder is retained. See the [installer documentation](installer/docker/README.md) for install locations and platform details.

## Install with Docker Compose

For a new installation, save [docker-compose.release.yml](https://github.com/zschmook/m3u-web-picker/releases/latest/download/docker-compose.release.yml) in an empty folder. Open a terminal in that folder and run:

```sh
docker compose -f docker-compose.release.yml up -d
```

Open [http://localhost:9999](http://localhost:9999). Compose pulls the image and creates persistent storage automatically.

The public image is **`ghcr.io/zschmook/m3u-web-picker:latest`**. It supports Linux AMD64 and ARM64, including Docker Desktop on Windows and Intel/Apple Silicon Macs. `latest` follows the newest successfully published main release. To pin a release, set `M3U_IMAGE=ghcr.io/zschmook/m3u-web-picker:v33` in `.env`, using the version you want from [Releases](https://github.com/zschmook/m3u-web-picker/releases).

### Docker Desktop

Docker Desktop's Docker Hub search does not list this GitHub-hosted image. A GitHub repository URL cannot be used as an image name. Pull the full registry name from a terminal:

```sh
docker pull ghcr.io/zschmook/m3u-web-picker:latest
```

The image then appears under **Images → Local**. To run it there, choose **Run → Optional settings**, map host port `9999` to container port `9999`, and mount persistent storage at `/app/data`. The installer or Compose configuration is recommended because it also configures DVR and backup storage.

### Network, recording paths, and GPU

For manual Compose installs, create `.env` beside the Compose file before starting. You can download the [environment template](https://github.com/zschmook/m3u-web-picker/releases/latest/download/default.env.example) and save it as `.env`, or add only the settings you need:

```dotenv
M3U_LAN_HOST=192.168.1.25
M3U_DVR_DIR=C:/Users/YourName/Videos/M3U-Web-Picker-DVR
```

Replace the sample address and path with your own. On macOS/Linux, use an absolute recording path such as `/home/yourname/Videos/M3U-Web-Picker-DVR`. The packaged installer sets these values for you.

| Setting | Purpose |
| --- | --- |
| `M3U_LAN_HOST` | Docker host's private IPv4 address, required for advertised Roku/Cast/HDHomeRun media URLs. |
| `M3U_HOST_PORT` / `M3U_EXTERNAL_PORT` | Host port and advertised URL port; both default to `9999` and should match. |
| `M3U_DVR_DIR` | Host recording folder; manual Compose defaults to `./runtime/recordings`. |
| `M3U_BACKUP_DIR` | Host backup folder; defaults to `./runtime/backups`. |
| `M3U_IMAGE` | Published image/version; manual Compose defaults to `latest`, while the installer pins its release. |

Reach the app from another LAN device at `http://<your-host-IP>:9999`. Changing the advertised address in **Settings → Network** does not change Docker's port mapping; port or environment changes require recreating the container and interrupt playback.

For NVIDIA acceleration on a supported Windows/Linux host, download [docker-compose.gpu.yml](https://github.com/zschmook/m3u-web-picker/releases/latest/download/docker-compose.gpu.yml) beside the release Compose file, then use both files:

```sh
docker compose -f docker-compose.release.yml -f docker-compose.gpu.yml up -d
```

The installer requests NVIDIA passthrough when `nvidia-smi` is available. Docker GPU passthrough is not supported on macOS; FFmpeg uses CPU fallback there.

Port `80` is optional. Only add [docker-compose.discovery.yml](https://github.com/zschmook/m3u-web-picker/releases/latest/download/docker-compose.discovery.yml) if an HDHomeRun client requires bare-IP HTTP discovery and that port is free. Normal setup and browser access use port `9999`.

## First-run setup

A fresh application-data volume opens the setup wizard. Existing configured installations keep their saved state and skip it.

1. **Choose a provider:** enter a direct M3U URL or an Xtream base URL with its username and password. The built-in free public demo lets you try the app without an IPTV subscription.
2. **Choose channels:** search/filter the catalog, select channels to keep, arrange their order, and save. **Hide SD / Low Bandwidth Channels** can reduce the catalog.
3. **Choose optional sports rules:** select teams/leagues and, if wanted, API-SPORTS schedule support.
4. **Set the Master Update schedule:** this refreshes provider, guide, and sports data automatically. **Update Now** on Overview runs it immediately.

For Xtream, use the server/base address, such as `https://provider.example:8080`, and put credentials in their separate fields. The app constructs the API, playlist, and XMLTV endpoints. It imports live TV rather than the provider's VOD/series library.

To change providers later, open **Providers → Load Primary**. A local `.m3u`/`.m3u8` file can also be used through **Use File as Primary**. Sports fallback providers are configured separately and do not populate the normal Channels catalog. Provider credentials and saved settings live in persistent runtime storage.

## Playlists and guide URLs

Use the app's **Outputs** controls to copy complete URLs for your host. The main endpoints are:

| Output | Path | Playback / encoding |
| --- | --- | --- |
| Curated M3U lineup | `/playlist/channels.m3u` | FFmpeg when enabled; GPU or CPU according to Settings |
| Unencoded M3U fallback | `/playlist/channels.direct.m3u` | Original provider streams; bypasses Picker's IPTV encoding and GPU processing |
| Combined XMLTV guide | `/epg/epg.xml` | Guide data |
| Sports XMLTV guide | `/epg/sports.xml` | Guide data |
| Browser TV Guide | `/guide` | Browse and play channels |
| Current Roku app ZIP | `/roku/app.zip` | Download the TV app |

For example, a LAN client's combined guide URL is `http://<your-host-IP>:9999/epg/epg.xml`. Provider XMLTV remains authoritative; additional public country feeds fill uncovered guide windows.

**Settings → Encoding** controls FFmpeg encoding for provider channels and is disabled by default. When enabled, `/playlist/channels.m3u` routes those channels through Picker's FFmpeg encoder using the selected working GPU encoder or CPU fallback. With encoding disabled, it uses the original provider streams. Enabling encoding runs a hardware check and requires a performance acknowledgement.

`/playlist/channels.direct.m3u` always bypasses that IPTV encoding, even when it is enabled for the normal playlist. Use it when you want provider channels without Picker's encoding or GPU processing. Plex/custom channels are included in both playlists and still use their own playback processing; this URL does not disable FFmpeg throughout the app.

The Docker image includes FFmpeg and Comskip. Browser, Roku, Cast, custom-channel, and DVR features use FFmpeg as needed even when global IPTV encoding is disabled. Browser fragmented MP4, MPEG-TS clients, and HLS clients use separate output sessions, so different client types may consume separate provider connections for the same channel.

## TV Guide, phones, and devices

The TV Guide provides a scrolling schedule, channel/program search, day navigation, playback, and DVR controls. Current programs offer **Play now** or **Listen**; future programs can be scheduled for recording. Listen mode requires FFmpeg, which is included in the Docker image; it removes video on the server and sends audio to the browser. **Pop out** uses Picture-in-Picture where supported.

Android phones show **Play on this phone → VLC / Browser**. Install VLC to use the app handoff; for locked-screen audio, enable **Play videos in background** in VLC settings. If it does not open, choose **Browser** and press Play again.

Use **Settings → Devices → Discover Rokus** to find and save playback targets, or **Add by IP address** when automatic discovery is unavailable. Use the TV Guide's **Stream → Roku / Cast** controls to send a channel to a TV. Multiple Roku devices can be saved, and Devices shows their saved count and remote playback status. Receivers must be able to reach the Picker host's advertised LAN address.

Remote phone access currently requires Tailscale. The Guide can be installed as a PWA from its HTTPS address. Do not expose M3U Web Picker directly to the internet: it does not provide a hardened public login boundary. A remote phone sending playback to a Roku acts as the controller; the Roku receives video from Picker on the home network.

## Android app

**M3U TV** brings the programme guide, channel logos, and sports badges to Android 6.0 or newer.

1. Download the [M3U TV APK](https://github.com/zschmook/m3u-web-picker/releases/download/v54/M3U-TV-0.2.1.apk). You can also find it under **Settings → Overview → Outputs → Android APK Download**.
2. Open the APK on your Android device. If Android prompts you, allow app installs for the browser or file manager you opened it from, then tap **Install**.
3. Open **M3U TV**. Enter the same-network address of your Picker server, such as `http://192.168.1.10:9999`, and tap **Connect**.

Tap a channel to watch live full screen. Tap a programme to see its details, or swipe across the guide to browse upcoming shows. Tap the video to bring up **Guide**, or use Android Back to return to the schedule. See the [Android app guide](android-tv/README.md) for more details and build instructions.

## Roku app

The included Roku developer app has a TV guide with category tabs, program details, direct playback, and movie pause/resume controls. It can browse IPTV, sports, and Plex custom channels; it also remains compatible with playback sent from the web guide.

Download the current app from **`http://<your-host-IP>:9999/roku/app.zip`** after configuring `M3U_LAN_HOST`. The ZIP is generated from the installed app and includes your server address. It is sideloaded through Roku developer mode, rather than installed from the Roku Channel Store.

1. From Roku's home screen, press **Home ×3, Up ×2, Right, Left, Right, Left, Right**.
2. Choose **Enable installer and restart**, accept the developer agreement, and set a developer password.
3. From a computer on the same LAN, open the Roku's IP address in a browser. Sign in as `rokudev` with that password.
4. Upload the downloaded ZIP through the Development Application Installer. **Do not extract it.**

Roku allows one sideloaded developer application at a time, so this replaces any existing sideloaded app. If remote control is blocked, check Roku's **Control by mobile apps** setting. See the [user guide](docs/USER-GUIDE.md) for further LAN troubleshooting.

## Plex custom channels

Open **Settings → Custom Channels**, click **Sign in with Plex**, and complete sign-in in the Plex window. Choose an authorized server and click **Connect server**. Picker saves the connection without asking you to copy a token. Signing in and listing servers work before either channel option is enabled; they do not scan libraries or create channels. **Discover Plex Servers** and **Manual Plex connection** remain available as a URL/token fallback. Enable the experimental TV or movie catalog to refresh those libraries and choose which shows become channels. Show channels can run in episode order or shuffled order, with season limits. Optional commercials use clips imported from your own MP4 collection.

Movie channels include genre mixes, Hallmark, Film Noir, and **Just Released**, which uses the five newest movie release dates. They play without commercials and shuffle without repeats until a channel's pool is exhausted. Custom channels join the existing playlists and XMLTV guide. For Plex movies, **Restart Movie**, **Pause Movie**, and **Back to Live** switch between playback from the beginning and the shared channel schedule.

## Movie lighting

In **Settings → Movie Lighting**, create a named room, choose its Roku, and check all the lights in that room. **Discover HOs** finds compatible TP-Link Kasa lights on the configured local network; **Refresh Light Names** updates already known lights. Roku discovery also updates the Roku choices immediately. Discovery reads device identities and names; it does not turn lights on or change their brightness. Each Roku and light belongs to one room, preventing overlapping assignments. Existing single-light settings appear as **Room 1**.

Set playing brightness, paused brightness, and fade time separately for each room, then **Save Room**. During movie playback, its Roku controls the selected light group. Pausing or returning to the guide uses paused brightness; exiting restores each light's original state. Light-group changes take effect on the next movie. Install the current ZIP from **Download Roku App** to enable group control; earlier Roku app versions continue controlling the first light. This experimental integration supports identified local dimmable Kasa bulbs.

## Sports Automation

Follow teams, leagues, conferences, or broad sports. Automation matches provider channels and XMLTV, then publishes temporary event channels with stable league numbering. Saved manual channels remain separate from generated sports feeds.

Hockey includes **AHL, ECHL, SPHL, and FPHL** league and team subscriptions, with official 2026–27 team names and bundled logos. FloSports labels containing two known teams can identify a league even without its abbreviation. These leagues use provider/XMLTV matching; no additional schedule API key is required.

League artwork is bundled for the major leagues and many named competitions, including shared NCAA and Olympic marks. The picker displays these icons without fetching images from outside services; entries without verified artwork keep their letter fallback.

Ordered fallback providers are tried when the primary provider has no usable sports feed. With optional [API-SPORTS](https://api-sports.io/) schedules enabled, covered selections automatically appear in the API dataset list. MLB, NFL, NCAA Football, NBA, NHL, AHL, ECHL, SPHL and FPHL are mapped directly; cached basketball, hockey and volleyball league catalogues expand coverage for matching competitions. Refresh API schedules fetches schedules and cross-references provider streams before rebuilding channels. Competitions without API coverage retain provider/XMLTV matching. Sports Updates and Master Updates refresh the generated lineup, with a postgame grace period to accommodate games that run long.

Get an API key through the [API-SPORTS signup/dashboard](https://dashboard.api-football.com/).

## DVR, storage, and backups

Open **DVR** in the guide for **Upcoming & Status** or the completed-recording **Library**. Record individual programs or series, then play saved recordings through the browser. The red DVR badge counts recordings in progress.

**Settings → DVR** controls when completed recordings are processed: immediately, during application updates, or manually with **Process Recordings Now**. Optional Comskip detection runs before H.265/MKV conversion. Failed detection/cutting keeps the recording uncut; failed conversion preserves the original capture. Processing prefers NVIDIA NVENC where available and can retry with CPU encoding.

The optional **Plex folder** exports converted recordings into show/season folders with episode names. These are ordinary MKVs usable by other media servers too. In Docker, the destination must be inside the mounted DVR folder, such as `C:/Users/YourName/Videos/M3U-Web-Picker-DVR/PLEX`.

| Storage | Container location | Default host location |
| --- | --- | --- |
| Settings, providers, channel selections, schedules | `/app/data` | Persistent `m3u-picker-data` volume in Compose project `m3u-picker` |
| DVR captures and converted recordings | `/recordings` | Installer: user's Videos/M3U-Web-Picker-DVR folder (Movies on macOS); manual Compose: `./runtime/recordings` |
| Backups | `/backups` | `./runtime/backups`, or `M3U_BACKUP_DIR` |
| Imported commercial clips | `/commercials` | Persistent `m3u-picker-commercials` volume |

Container replacement preserves these mounts. `docker compose down` retains named volumes; **`down -v` deletes them** and must not be used for a normal update.

Optional **Jellyfin cache cleanup** runs only after a successful Master Update. It requires an explicit `M3U_JELLYFIN_CACHE_DIR` mount and acknowledgement in Settings. The configured path is trusted: verify that it is only Jellyfin's cache, because a wrong path/mount can recursively delete unrelated files.

## Updating

**Installer users:** run the installer again and choose **UPGRADE (UP)**. It downloads the latest release and pulls its matching image before stopping the existing installation.

**Manual Compose users:** run these commands from the same installation folder:

```sh
docker compose -f docker-compose.release.yml pull
docker compose -f docker-compose.release.yml up -d
```

Keep any GPU/discovery override files in both commands. If `.env` pins `M3U_IMAGE` to a numbered version, change it to the desired release first; pulling does not change a pinned version.

An update replaces the running container and briefly interrupts playback/recording sessions. Keep the same project, `.env`, volumes, and recording paths. For an existing source install, use the release Compose file from the existing checkout directory to retain its project and relative runtime paths.

For logs with the release configuration:

```sh
docker compose -f docker-compose.release.yml logs --tail 100
```

Every push to `main` reserves the next numbered tag and draft release, builds AMD64/ARM64 images, runs container tests, and verifies anonymous image access. Successful runs publish the release and update `latest` when their commit is still the current main head. Windows/macOS/Linux installer packaging then runs against that exact tag. Retrying a release workflow reuses its tag; installer downloads may appear shortly after the image and Compose files.

## Development and source builds

Use a source checkout when changing the app. The root `docker-compose.yml` builds locally; `docker-compose.release.yml` pulls the published image.

```sh
git clone https://github.com/zschmook/m3u-web-picker.git
cd m3u-web-picker
```

Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell, or `cp .env.example .env` on macOS/Linux), set the host address and storage paths, then build:

```sh
docker compose up -d --build
```

For source updates, run `git pull --ff-only origin main` followed by the same build command. Preserve GPU/discovery overrides and application data. Source setup helpers remain available in [scripts/docker-setup.sh](scripts/docker-setup.sh) and [scripts/docker-windows.sh](scripts/docker-windows.sh); they update/build the checkout rather than install the published image.

The [Compose folder](compose/) contains the isolated development and setup stacks for port `9998` and the optional HDHomeRun discovery override. See [standalone wizard development](docs/STANDALONE-SETUP-WIZARD.md) and the [VPN preview](docs/VPN-DEVELOPMENT.md) for launch commands.

Run the full Python suite in a separate test image, which adds pinned development dependencies to the application and its FFmpeg tools:

```sh
docker build -t m3u-web-picker-tests-base .
docker run --rm --network none --entrypoint python m3u-web-picker-tests-base -m unittest tests.test_third_party_notices
docker build -f Dockerfile.test --build-arg APP_IMAGE=m3u-web-picker-tests-base -t m3u-web-picker-tests .
docker run --rm --network none m3u-web-picker-tests
```

Runtime license-inventory checks run against the unmodified application image; the remaining Python tests run in the test image, so test-only packages are kept out of the product inventory.

For the browser and Roku behavior checks, install the pinned development tools with Node.js 22 or newer:

```sh
npm ci --ignore-scripts
npm test
npm run check:roku
```

The portable test runner includes the Roku interpreter tests. The separate `tests/vpn_settings.test.cjs` browser fixture requires Playwright and a local Chrome installation; it is not part of `npm test`.

More documentation: [User guide](docs/USER-GUIDE.md), [installer packaging](installer/docker/README.md), and [project documentation](docs/README.md).
