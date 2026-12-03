# M3U Web Picker — User Guide

This guide describes the current application. Docker is the supported runtime.

## 1. Start the application

Install and start Docker Desktop on Windows/macOS, or Docker Engine with Compose v2 on Linux. Download the matching packaged installer:

- `M3U-Web-Picker-Windows-Setup.exe`
- `M3U-Web-Picker-macOS.dmg` (unsigned)
- `M3U-Web-Picker-Linux.tar.gz`

All three packages use the same installer logic and run production on port `9999`. An upgrade preserves saved setup; a clean reinstall explicitly warns before deleting the Docker application-data volume and retains the separate DVR folder.

For a new installation using the published image, download `docker-compose.release.yml` from the latest GitHub release into a folder and run `docker compose -f docker-compose.release.yml up -d` there. This pulls the public `latest` image and keeps application data in the same named volume as the source edition. Docker Desktop's Docker Hub search does not list GitHub-hosted images: use the full image name `ghcr.io/zschmook/m3u-web-picker:latest`. A GitHub source URL is not a Docker image name.

To update, run `docker compose -f docker-compose.release.yml pull` followed by `docker compose -f docker-compose.release.yml up -d` from the same folder. Expect a brief playback interruption while the container is replaced. Never delete the data volume during an upgrade.

For a source-based installation, install Git and run:

```bash
curl -fsSL https://raw.githubusercontent.com/zschmook/m3u-web-picker/main/scripts/docker-setup.sh | sh
```

The source setup script installs or updates the application in `~/m3u-web-picker`, detects the computer's LAN IPv4 address, writes the required `.env` values, and builds the container without deleting existing application data. Existing custom DVR paths are preserved. Set `M3U_PICKER_DIR` first to choose another checkout location.

To start manually from an existing checkout:

```bash
docker compose up -d --build
```

Open `http://localhost:9999`.

The normal Compose stack uses a persistent Docker volume. Rebuilding the container does not erase configured providers, channel selections, sports rules, cached guides, or generated outputs.

On Linux and Windows, the installer requests NVIDIA GPU passthrough when `nvidia-smi` is available. GPU passthrough is not supported for Docker installs on macOS, so FFmpeg uses CPU fallback there.

## 2. First-run setup

A blank normal installation on port 9999 opens the existing in-app setup wizard
automatically. The newer standalone wizard is an isolated port-9998 test and is
documented separately in `docs/STANDALONE-SETUP-WIZARD.md`.

### Primary provider

Enter either:

- an M3U URL; or
- an Xtream server/base URL plus username and password; or
- the built-in free public M3U demo for testing without an IPTV service.

Xtream users should enter the server/base URL only. M3U Web Picker probes the Xtream API and builds playlist/XMLTV URLs internally.

The provider must validate before the wizard continues.

### Automatic update schedule

The Master Update schedule controls the application-wide provider/EPG/sports refresh. The default is 3:00 AM in the configured timezone.

### Manual channels

Choose any normal provider channels that should always remain in the curated lineup. Selecting zero manual channels is allowed when the install is intended mainly for generated sports channels.

**Hide SD / Low Bandwidth Channels** hides low-bandwidth provider entries from the normal catalog and sports-generated feed selection. The same setting remains available on the Channels page after setup.

### Sports Automation

Sports Automation is optional. If enabled, select teams, leagues, conferences, or broad sports to follow.

Team-specific selections can expand to preferred home/away/national feeds. Broad league selections normally generate one best feed per game unless an explicit team rule requires the expanded feed set.

### Sports schedule API

API-SPORTS integration is optional. Enabled selections with coverage automatically appear in the schedule dataset list. MLB, NFL, NCAA Football, NBA, NHL, AHL, ECHL, SPHL and FPHL are mapped directly. The app also checks cached basketball, hockey and volleyball competition catalogues during refresh and uses unambiguous matches with recent season coverage. Normal updates cache catalogue checks for seven days; Refresh API schedules rechecks coverage, fetches the planned schedules, cross-references provider streams and rebuilds sports channels. Overlapping league/team selections share a dataset. Unsupported or ambiguous competitions retain provider/XMLTV matching. The cached-games count includes all retained dates.

### Jellyfin

Jellyfin integration is optional. Cache cleanup requires an explicit risk acknowledgement before it can be enabled or saved.

**Warning:** the cleanup path is trusted as configured. The application verifies that the mounted path exists and is writable, but it cannot prove that the path contains only Jellyfin cache data. A wrong host path or mount can recursively delete unrelated data. Clearing the correct Jellyfin cache may also affect cached information for downloaded movies, downloaded TV shows, and DVR recordings.

If cache cleanup is desired, start the container with the Jellyfin cache directory mounted:

```bash
M3U_JELLYFIN_CACHE_DIR="/absolute/path/to/jellyfin/cache" docker compose up -d --build
```

The wizard validates that the mounted directory exists and is writable before cleanup can be enabled. Manually confirm the host path and container mount before accepting the risk.

## 3. Providers

The primary provider supplies the catalog shown in Channels. Optional fallback providers are used only by Sports Automation when a usable primary sports feed is missing.

Removing/replacing the primary provider is the supported way to change stored primary credentials.

## 4. Channels

The Channels page is the manual/static lineup manager. Search by channel, provider group, or source; add/remove visible channels; and manage saved ordering.

Manual channels are preserved independently from generated sports rows. Sports deduplication must never delete, replace, or suppress a saved manual selection.

The **Hide SD / Low Bandwidth Channels** filter hides low-bandwidth catalog entries while preserving already-saved channels in Saved Channels mode.

## 5. EPG

The EPG page manages additional XMLTV sources and optional public country feeds. Provider guide data remains authoritative; fallback/public guide data fills uncovered windows when possible.

Main combined guide output:

```text
/epg/epg.xml
```

## 6. Sports Automation

Generated sports rows are rebuilt during Sports Updates/Master Updates. Old generated rows are removed when they no longer match the active event window, while manual rows remain untouched.

Replays are disabled by default. When replay handling is enabled, later airings should reuse the logical event/feed identity rather than allocating unrelated duplicate channels.

The normal postgame grace period prevents a channel from disappearing immediately at the scheduled end of a long game.

## 7. Master Update

Master Update refreshes the configured provider/EPG/sports pipeline in the background. The UI remains navigable while the update runs. TV Guide links are disabled while published outputs are being rewritten and unlock when the authoritative worker reports completion.

If an update completes with warnings or failures, use the status details view to see the affected stages.

## 8. Outputs

Normal client URLs are:

| Output | Path | Playback / encoding |
| --- | --- | --- |
| Curated M3U lineup | `/playlist/channels.m3u` | FFmpeg when enabled; GPU or CPU according to Settings |
| Unencoded M3U fallback | `/playlist/channels.direct.m3u` | Original provider streams; bypasses Picker's IPTV encoding and GPU processing |
| Combined XMLTV guide | `/epg/epg.xml` | Guide data |

Use the Outputs button in the UI to copy fully qualified URLs for the current host.

When encoding is enabled under **Settings → Encoding**, `/playlist/channels.m3u` routes provider channels through Picker's FFmpeg encoder using the selected working GPU encoder or CPU fallback. With encoding disabled, it uses the original provider streams.

`/playlist/channels.direct.m3u` always bypasses that IPTV encoding, even when it is enabled for the normal playlist. Use it when you want provider channels without Picker's encoding or GPU processing. Plex/custom channels are included in both playlists and still use their own playback processing; this URL does not disable FFmpeg throughout the app.

Encoding is disabled by default. Enabling it runs a functional hardware check. Supported Docker acceleration can use NVIDIA NVENC, Intel QSV, or VA-API when passed through successfully; otherwise CPU `libx264` fallback requires an explicit performance-risk acknowledgement. Browser fragmented MP4, shared MPEG-TS, and shared HLS are separate sessions, so different client types can open separate FFmpeg processes for the same channel.

## 9. TV Guide and LAN playback

### Live stream monitor

Open **Settings → Streams** to see media currently served by Picker. The tab shows the configured LAN IP, last verified VPN exit IP, internet route, channel, connected client address/player type, delivery type, elapsed time, and transfer rate. Direct relay copies provider bytes through Picker; FFmpeg passthrough remuxes without encoding; FFmpeg encoding processes the media.

CPU and RAM percentages show Picker container usage where Docker exposes its resource counters, with the measurement scope printed below each value. RAM excludes reclaimable inactive file cache. Without container counters, the values cover the Docker host or VM. GPU usage covers the busiest exposed GPU, including other applications using it; it displays **Unavailable** when GPU telemetry is not accessible. CPU needs two samples before its first percentage appears.

**Settings → Open Source & Credits** lists software, data and artwork credits. Expand the installed inventory for exact package versions, full license/copyright notices and source links, or download all bundled notices as a ZIP.

Each stream reports **MB/s** (megabytes per second) and **Mbps** (megabits per second), averaged over the last ten seconds. **Traffic by client** combines the observed connections for each address/player type and shows data served. HLS requests are grouped into stream observations and remain listed for thirty seconds after the last request. Shared addresses and reverse proxies can represent several devices; untrusted forwarded headers are not used to identify viewers.

The monitor is passive and polls only while its tab is visible. It never opens a provider probe. Direct playback outside Picker cannot be observed, and the session counts cover Picker rather than the provider account's total usage. Recent response closures and HLS inactivity stay in bounded memory until the app restarts; a closure alone does not distinguish stopping playback from a network disconnect. Provider URLs and credentials are not returned by the monitor API.

The built-in TV Guide displays the curated lineup and program windows. Provider URLs and credentials remain server-side; browser/Cast/Roku/HDHomeRun playback uses Picker-owned routes.

### In-app DVR

The in-app DVR is disabled by default. Before enabling it, set `M3U_DVR_DIR` in `.env` to a dedicated folder on the Docker host and rebuild/restart the container:

```text
M3U_DVR_DIR=C:/Users/YourName/Videos/M3U-Web-Picker-DVR
```

Then open **Settings → DVR**, enter that exact local host path, validate it, and enable DVR. The application refuses to schedule recordings until the path matches the active Docker bind mount and `/recordings` is writable inside the container.

Select a program in the TV Guide to record that airing or create a series rule for the same title and channel. When guide metadata includes an `SxxEyy` episode number, the DVR records that episode only once and ignores its rebroadcasts. Shows without episode numbers stay anchored near the airtime originally selected so an overnight repeat with the same title is not recorded as another episode. Capture begins with a temporary transport stream on the host-mounted recording folder. Under **Settings → DVR**, choose whether completed recordings are processed immediately, during scheduled or manual application updates, or only through a dedicated manual processing request. Immediate processing uses one worker and queues simultaneous completions in order. Before H.265/MKV conversion begins, every `.ts` is checked to confirm that it is not active or still changing.

When **Remove detected commercials** is enabled, Comskip creates a proposed cut list before FFmpeg performs the H.265 conversion. The app rejects implausibly large cut lists. If detection or cutting fails, it creates an uncut MKV instead and reports the fallback on the DVR recording. H.265 conversion prefers NVIDIA NVENC when GPU passthrough is active and retries safely with CPU `libx265` if NVENC fails. NVENC conversions target 3 Mbps with 4.5 Mbps peak headroom so ordinary 1080p provider recordings remain smaller than their raw transport streams. A failed conversion always leaves the original `.ts` capture in place.

By default, successful MKVs are stored under the DVR folder's `converted/` directory. To hand completed shows to Plex, enter a **Plex folder** in **Settings → DVR**. The current Docker setup requires this folder to be inside the mounted DVR folder, such as `C:/Users/YourName/Videos/M3U-Web-Picker-DVR/PLEX`. Successful recordings then move into show and season folders with Plex-friendly names; an episode described as `S06 E10` becomes `Show Name/Season 06/Show Name.S06E10.mkv`. Raw `.ts` captures and completed files do not share the same folder. Neither temporary nor completed recording data is stored in the container layer.

For LAN playback/discovery, configure the host LAN IPv4 address in `.env`:

```text
M3U_LAN_HOST=192.168.x.x
```

On macOS or Linux:

```bash
./scripts/detect-lan-host.sh --write-env
```

GPU passthrough is not supported yet for Docker installs on macOS. FFmpeg uses CPU fallback even if the Mac has supported graphics hardware.

Rebuild/restart after changing `.env`.

### Browser and Google Cast

With application-wide encoding enabled, the browser player uses server-side FFmpeg and fragmented MP4. With encoding disabled, clients retain the direct-provider path. Selecting a current program and choosing **Listen** requires FFmpeg even when application-wide video encoding is disabled; FFmpeg discards the video and delivers a 128 kbps MP3 stream for headphones or mobile listening. Google Cast uses an HLS relay reachable from the TV over the LAN. The browser remains the controller and Google's normal Cast receiver picker chooses the target device.

M3U Web Picker is not designed for direct public-internet exposure. Use Tailscale for access outside the home. For uninterrupted home-screen relaunch while Listen mode is active, open `/guide` through the Tailscale HTTPS address and install the Guide app itself. Reopening that app focuses its existing Guide window instead of navigating away from the playing session. A home-screen shortcut created from a plain LAN HTTP address cannot guarantee that behavior.

### Roku

Roku devices are discovered over the local network and saved by stable device identity, with serial-number fallback, so a saved target can be reconciled after a DHCP address change. Multiple saved Roku targets are supported.

Roku playback requires the M3U Web Picker developer receiver to be sideloaded on the Roku. The receiver ZIP is kept at:

```text
roku-receiver/dist/m3u-web-picker-roku-receiver.zip
```

To enable Roku developer mode, from the Roku home screen press:

```text
Home
Home
Home
Up
Up
Right
Left
Right
Left
Right
```

Choose **Enable installer and restart**, accept the developer agreement, set a developer password, and let the Roku restart. If required, also allow local-network control under Roku's **Control by mobile apps** setting.

From a computer on the same LAN, open the Roku's IP address in a browser (`http://ROKU-IP`), sign in to the Development Application Installer with username `rokudev` and the developer-mode password, choose **Install with zip**, and upload the ZIP above without extracting it first. Roku allows only one sideloaded developer application at a time.

After installation, use the TV Guide's Roku controls to discover/save a device and send the currently selected channel to it. The Roku pulls the HLS relay from the Picker host, so `M3U_LAN_HOST` must be correct.

### Virtual HDHomeRun / Plex-style tuner clients

Virtual HDHomeRun support presents the same curated manual + generated-sports lineup through tuner-shaped HTTP endpoints. The normal M3U/XMLTV outputs remain the source of truth.

Useful endpoints on the normal `9999` application port are:

```text
/discover.json
/lineup_status.json
/lineup.json
/device.xml
/capability
```

Channel streams resolve through:

```text
/hdhr/stream/<channel-number>
/auto/v<channel-number>
```

The facade advertises two tuners. Discovery uses UDP 65001. The normal Compose stack also publishes the app on host port 80 because some HDHomeRun/Plex/Jellyfin discovery flows follow UDP discovery with a bare-IP HTTP request such as `http://<picker-ip>/discover.json`.

For a client that accepts XMLTV guide data separately, use the same final guide:

```text
http://<picker-lan-ip>:9999/epg/epg.xml
```

## 10. Backups and persistence

Normal state lives in the `m3u-picker-data` Docker volume. Backups default to `./backups` and can be redirected with `M3U_BACKUP_DIR`.

Normal rebuild/update:

```bash
docker compose down
docker compose up -d --build
```

Do **not** use `-v` unless you intentionally want to delete the normal application data volume.

For a normal source update:

```bash
git pull --ff-only origin main
docker compose up -d --build
```

Do not remove the data volume during a normal update.

## 11. Clean setup-wizard tests

To test the newer standalone wizard on port 9998 from Windows PowerShell:

```powershell
Set-Location C:\m3u-web-picker
docker compose --project-directory . -f compose/docker-compose.setup.yml down -v
docker compose --project-directory . -f compose/docker-compose.setup.yml up -d --build setup
```

To test the older in-app onboarding flow in a separate development stack:

```powershell
Set-Location C:\m3u-web-picker
docker compose --project-directory . -f compose/docker-compose.dev.yml down -v
docker compose --project-directory . -f compose/docker-compose.dev.yml up -d --build
```

Both Compose files use isolated named volumes and host port 9998. Do not run
them simultaneously. These are the only documented workflows where `-v` is
expected: it deletes the chosen test stack's disposable data so setup starts
from a genuinely blank database. Never use `-v` for the normal port-9999
installation unless deleting its application data is intentional.

## 12. Troubleshooting

### LAN devices cannot reach the Picker

Set `M3U_LAN_HOST` to the host computer's actual private IPv4 address and rebuild/restart the Compose stack.

### Roku is discovered but playback does not start

Discovery proves that a Roku ECP device is reachable; it does not prove the sideloaded M3U Web Picker receiver is installed. Confirm developer mode is enabled and reinstall the receiver ZIP if needed.

### Jellyfin still shows old artwork

First confirm that the M3U/XMLTV output contains the new event identity/artwork. Jellyfin and web browsers may independently cache images. The optional Jellyfin cache integration can clear the configured cache after a successful Master Update; browser cache is outside the Picker's control.

### Very high generated sports channel numbers

A known classification edge case can put provider events that are detected only as generic `football` or `sports` into fallback 1,000-channel blocks after the full league taxonomy. This can produce numbers around the 200,000 range and duplicate-looking event rows. It is tracked as a low-priority cleanup issue; generated rows are cheap at normal rule counts.

### Update indicators finish slightly out of sync

The authoritative worker state is correct, but two frontend status layers currently touch some of the same update controls. The remaining visual synchronization cleanup is tracked separately.
