# Music Requestarr v0.13.3

**Native metadata engine and artwork manager.** Read [V0.13 features and limits](FEATURES-v0.13.0.md) and [upgrade instructions](UPGRADE.md) before deployment. Incremental watching defaults on; preview scanning works with a read-only music mount. Tag-only repairs default to no permanent backup; see the backup policy. Stop the old Music Tagger before enabling writes.

## Overview

**A self-hosted music request and library maintenance portal for Navidrome, Lidarr and Soularr.**

Search for an artist, request the entire eligible discography, and keep future releases monitored. Listeners use their existing Navidrome accounts; administrators control access, quotas and approvals. The interface uses system typography, rounded glass-inspired panels, configurable accents, animated discovery and listening experiences, and locally generated abstract artwork fallbacks.

**Status:** v0.13.3 alpha. See [V0.13.0 features](FEATURES-v0.13.0.md) and [upgrade instructions](UPGRADE.md). Tested against simulated service responses; live integration testing is needed before public production use. This project is not affiliated with Navidrome, Lidarr or Soularr.

![v0.1 Discover screen with demonstration data](docs/discover.png)

[First-run setup preview](docs/setup.png)


## What's new in v0.13.3

Scan-gated Singles relocation and recovery of verified owned singles in Lidarr. See [feature notes](FEATURES-v0.13.3.md).

## What's new in v0.13.2

Filesystem-first Singles recovery, corroborated standalone folders, durable repair retries and scoped Lidarr verification. See [feature notes](FEATURES-v0.13.2.md).

## What's new in v0.13.1

Verified Singles reimport collision handling, distinct audio preservation, and reversible Lidarr monitoring protection for fully consolidated, exact single releases. See [feature notes](FEATURES-v0.13.1.md).

## What's new in v0.13.0

Automatic Tagger now offers category switches for every issue type, recognizes artist-prefixed Singles folders, prioritizes new imports between jobs and shows searchable repair history and import summaries. Library Fixes has quick Artist/Cause grouping and live counts. My Music adds historical mixes and personal records; profiles support pinned achievements and Community shows shared listening taste with mutual opt-in. See [full feature notes](FEATURES-v0.13.0.md) and [upgrade steps](UPGRADE.md).

## What's new in v0.8.0

Interactive Music Atlas, personalized new-artist discovery and private listening recaps, redesigned community and fixed Discover layout, split regular album repair, empty release folder cleanup, library snapshots, separate administrative search and service comparisons. See [full feature notes](FEATURES-v0.8.0.md).

## What's new in v0.7.8

Standard Singles metadata and physical Artist/Singles folders. Remove prior Requestarr album IDs and conflicting release identity fields from consolidated singles. Normalize artist and album artist from the top-level artist folder; independently clean redundant artist fields, artist IDs, composers, performers and other contributor credits. Shared contextual group and bulk actions, selectable artist/album groups, one-click repair queues, verified writes and read-only Lidarr move reconciliation. See [the migration instructions](UPGRADE.md) before running a bulk repair.

## What's new in v0.7.6

One-click genre correction batches and exact learned genre combinations, library-wide contextual actions, unified artist identity normalization preserving non-artist MusicBrainz IDs, format-aware Metadata Editor in Music Stack, bounded concurrent repair workers, pause/resume and live progress. See [V0.7.6 features and limits](FEATURES-v0.7.6.md).

## What's new in v0.7.5

TrueNAS ACL-compatible repairs, contextual artist and album group actions, exact genre breakdowns, retry failed repairs, live tagging diagnostics and File Explorer inside Music Stack. See [V0.7.5 features and limits](FEATURES-v0.7.5.md).

## What's new in v0.7.4

Exact genre groups with immediate confirmed file repairs, approval of new genres, embedded live tagger logs, and consolidated administration pages. See [V0.7.4 features](FEATURES-v0.7.4.md).

## What's new in v0.7.3

Grouped artist/album/song fixes, 1,094 genre aliases, background genre evidence, independent issue and auto-fix switches, optional backup policies, automatic incremental scanning and separately scheduled full scans. See [V0.7.3 features](FEATURES-v0.7.3.md).

## What's new in v0.6.1

- Fixed a legacy flex-wrap rule that pushed the sidebar navigation off screen. Desktop and mobile menus scroll independently without native scrollbar chrome. Current selection/toast contrast and progress/meter styling match the theme.
- Use verified Lidarr search-result artwork immediately rather than starting a separate duplicate lookup. Try local cover paths and approved remote artwork hosts, then exact linked Wikimedia artwork, signed-in Navidrome artist/album artwork, an exact artist-associated Cover Art Archive release cover and finally the original abstract artwork. Album-cover fallbacks are labeled, and the existing generated design remains visible until an image loads.
- Search ranks exact artist names first, includes matching local catalog artists, removes duplicate IDs without merging same-name artists, and accepts direct MusicBrainz artist URLs/UUIDs.
- Artwork retrieval and availability remain dependent on each source. The test suite uses simulated sources; live server access and provider coverage are not guaranteed.

[Upgrade from v0.6.0](UPGRADE.md).

## What's new in v0.6.0

The administration sidebar now includes Music Stack, Wanted management, Issue center, Music Tagger / Singles, Library health, System activity, System logs and Automation rules. Artist monitoring can be set to None and restored using a saved snapshot. Optional music and Soularr data mounts enable file diagnostics and evidence-based wanted management. Single corrections require preview, confirmation, a write-enabled mount, and a byte-for-byte backup. See [V0.6 features and safety notes](FEATURES-v0.6.md) and [upgrade instructions](UPGRADE.md).

## What's new in v0.5.0

### Artist profiles and discovery

- Real artist artwork and biographies, using Lidarr first, then exact MusicBrainz identity links to Wikidata/Wikipedia and Wikimedia Commons. Navidrome can provide signed-in, user-scoped fallback biographies and covers. No Last.fm API key or direct Last.fm requests are added. Navidrome itself may use whatever agents the administrator configured.
- Artist metadata and photo attribution, country, life dates, members, genres, illustrated release groups, a related-artist network, and direct Navidrome links. MusicBrainz release groups are matched to eligible Lidarr release groups by ID, never by title alone. Untracked releases are explicitly labeled.
- Your original 300 abstract artworks and their deterministic assignments remain unchanged. Users can choose real photos with abstract fallback or abstract artwork only.
- Background, persistent metadata caching: visible artists are queued, profile views receive priority, facts cache for seven days (shorter for failures), and raster image bytes cache in /data/v5-images. Supported external artist image hosts are allowlisted; no arbitrary server-side URL proxying. Release covers are loaded from Cover Art Archive by release-group ID. Not every underground artist has an image, linked biography or cover.
- Artist of the day, genre encyclopedia (local genre coverage, co-occurring tags and linked Wikipedia summary when available), advanced genre/country/formation-decade/library filters, underground results sorted by lower positive ListenBrainz counts within the current page, and emerging artists from locally recorded monthly chart comparisons. Emerging data needs observations at least seven days apart; charts are not global popularity guarantees.
- Global artist search (Ctrl/Cmd+K), shared recommendations, personal bookmarks and follow lists. The artist network is based on ListenBrainz similar-artist relationships.

### Community and library

- Separate pending request votes: one vote per user per job. Voting does not approve a request or bypass quotas.
- In-app notifications for followed artists' newly indexed releases and Lidarr complete imports. Untracked follows use a bounded MusicBrainz release-group sample, where enabled. No email/push integration. A background poll checks a bounded batch every five minutes; exact timing and completeness depend on the number of followed/monitored artists and provider data. Initial historical imports are summarized rather than sent as a flood.
- XP, levels, 16 additional achievements with fixed rarity tiers, unlockable titles, and optional public profiles displaying favorites, achievements and aggregate XP. The original 26 achievements remain.
- Monthly and quarterly UTC seasons, collective discovery challenges, archived top-three winners (only current opt-ins displayed), and opt-in genre-set compatibility. Scores use auditable request activity, discovery days, and observed album count deltas. They are not full scrobble histories. Level XP is derived rather than irreversible; deleting listening snapshots or changes to monitored status can reduce it.
- Listening clubs with join/leave, shared artist recommendations and owner/admin removal. No public chat or user credential access.
- Library milestones and daily background snapshots, including indexed artist/album counts and imported track files. Acquisition pipeline overview with separate Lidarr queue, Soularr failed imports and slskd retained-transfer counts. No false per-file matching across services.

### Appearance and administration

- Six more themes (15 total), responsive mobile menu, persistent discovery defaults, user homepage section controls, optional server-wide announcements, keyboard search and reduced-motion preference.
- Admin metadata provider switches and connection tests, cache status, per-artist biography/photo override, attribution text and refresh/reset.
- Private online SQLite backups under /data/backups, one per UTC day, 14 retained; manual backup in Settings. Backups are NOT encrypted by the app and contain credentials. Back up this volume externally too.
- All database changes are additive. Existing setup, request worker, volume, user sessions, quotas, artwork, profiles, branding, and configuration stay in place. No new mandatory service, credentials or storage directory is necessary.

## Introduced in v0.4.0

- Explore: ListenBrainz sitewide monthly artist charts and related artists, MusicBrainz genre search, optional ranking of genre-result pages by ListenBrainz all-time listens, and local Lidarr artist-name search. No Last.fm integration or additional public metadata API key required. Artist IDs without a valid MusicBrainz identifier are excluded. External discovery is enabled by default and can be disabled by an administrator. Results are cached in memory for an hour; requests to each provider are spaced at least 1.1 seconds apart. Only public artist IDs, genre queries and chart parameters are sent, not usernames, Navidrome credentials or listening histories.
- Select up to ten artists across Explore results and confirm a bulk request. Existing quotas, approval rules, lookup validation and deduplication apply individually; partial success is reported.
- Request timelines: migration records the last known state for existing requests; future state changes are recorded by SQLite triggers. Each listener sees only their own requests; admins can inspect all jobs.
- Optional read-only slskd integration under Settings: enter the private Web UI base URL (typically port 5030 or a mapped Gluetun port) and a read-only API key. Activity displays retained downloads, exact reported bytes and percentages, and reported average speed. No peer usernames or full paths are returned. No transfer actions, credentials, or media directory mounts are required. See [slskd configuration](https://github.com/slskd/slskd/blob/master/docs/config.md) for API-key setup. The key remains on the server and is excluded from exports.
- Admin Library health: indexed artist and album totals, track file counts and reported storage bytes, monitored missing releases, Soularr failed-import counts, recent Lidarr error events and repeated errors within the sampled history. The first 50 missing releases and at most 40 recent history events are shown; disk free space and complete format distribution are not available. V0.5 also records daily growth in the background; dates before snapshots cannot be reconstructed.
- Artist collection from each user's own Navidrome library, searchable and paginated, plus a gallery of all 300 unchanged abstract artwork assets. Artists without a MusicBrainz ID cannot be linked to Lidarr automatically.
- Wrapped-style monthly/yearly request summaries, observed play-count increases, a genre taste map, 26 persistent achievements and six recurring UTC community challenges. Request and discovery streaks are separate. A discovery day is counted once when an external discovery query returns results; no query text is saved. Competition participation is separately opt-in, and only aggregate scores are shared.
- In Profile, use **Sync my listening snapshot** to capture up to 50 frequent albums from your own Navidrome account. At least two comparable snapshots within the same period are required to calculate an observed increase. Only albums present in consecutive snapshots are compared; new albums' historical counts, counter resets, and cross-period intervals are not treated as new plays. This is not an exact full listening history, track count or minutes listened. Users can clear snapshots and related achievements. Snapshots are manual and are not collected when the user is logged out.
- Reduced-motion-aware transitions and retained v0.3 cache busting, themes, developer attribution and all original request functions.

Provider references: [ListenBrainz statistics](https://listenbrainz.readthedocs.io/en/latest/users/api/statistics.html), [LB radio](https://listenbrainz.readthedocs.io/en/latest/users/api/core.html), [artist popularity](https://listenbrainz.readthedocs.io/en/latest/users/api/popularity.html), [MusicBrainz search](https://musicbrainz.org/doc/MusicBrainz_API/Search/ArtistSearch).

## Introduced in v0.3.0

- Random artist discovery and a 30/60/90-day monitored-release calendar.
- Weekly suggestions from the existing Lidarr catalog, ranked by genres of the signed-in listener’s frequent Navidrome albums.
- Personal frequently and recently played albums, request achievements and an opt-in community leaderboard.
- Admin-only activity: Lidarr history, daily/weekly/monthly import-event counts, Soularr Web UI status and classified samples from its SSE log stream.
- Nine preset themes, uploaded raster logo/favicon, custom login welcome text and background artwork. Animated ASCII hero and loading waveform respect reduced-motion settings.
- Three-step setup wizard and versioned JS/CSS with no-store caching to prevent stale interfaces.
- Additive schema migration retains all existing data and the 300 original artwork assignments.

## Introduced in v0.2.0

- Waveform favicon, mobile icons and installable online web app. HTTPS is required for service worker registration on remote hosts. No authenticated responses are cached for offline use.
- 300 original abstract SVG covers across 20 design families. Each artist receives a stable hash-based assignment; artwork collisions are normal.
- Artist detail pages, release counts and availability from Lidarr, request progress refreshed in batches, community activity and trending artists. Release lists are available after Lidarr has indexed an artist.
- Recent Navidrome albums and artist links using the current listener’s own credentials. Set a browser-accessible Navidrome URL under Appearance. Ambiguous matches are not linked.
- Debounced search, device-local search history, request filters, profile statistics, paper/midnight/blueprint themes and responsive layouts.
- Server name, selectable logo and accent, developer attribution linking to cashroyer.com (admin can hide it globally; users can hide it on their device).
- Service status, retry controls, opt-in GitHub update checks, nonsecret export, audit trail and session revocation. Existing accounts, jobs, sessions and service configuration use the same database.

### Known limits

This is an alpha. Automated tests use simulated service responses. 37 automated backend tests pass. Both v0.4 regression and v0.5 Chromium smoke tests pass using the actual frontend and simulated upstream services; the latter includes a mobile-width page without horizontal overflow. Live Docker and upstream end-to-end tests remain required. Soularr is read-only; progress is Lidarr library completion, not transfer speed. Update checks are opt-in and initiated from Settings. Custom raster logos are supported; themes and accents remain presets. Request history remains capped by the original API, and live progress refreshes in batches of 15. The export contains private user/request history and is not a restorable full backup.

**Activity and discovery limits:** the calendar is limited to monitored Lidarr releases in the selected upcoming date range. Weekly discovery selects from artists already indexed in Lidarr, not from a worldwide recommendation service. Listening statistics use up to 50 frequent albums and 12 recently played albums, not lifetime listening minutes. The acquisition chart counts Lidarr track-import and download-import history events separately (not unique albums), scans at most 1,000 recent events, and labels truncation. Soularr samples up to 512 KiB from its log stream; older log content can prevent the sample from reaching the live tail. Enable `log_to_file` in Soularr for the log view. Activity data is cached for 30 seconds and the dashboard refreshes every 60 seconds while open. Optional read-only slskd integration is available in v0.4. Only opted-in users appear on the leaderboard; the original leaderboard shares usernames and request counts; the separate v0.4 competition also shares opted-in aggregate discovery and sampled play-count scores, not listening histories. Custom logo uploads are resized in the browser to PNG and validated on the server; the browser favicon uses the same upload, while PWA installation icons remain bundled.

See [UPGRADE.md](UPGRADE.md) before replacing an existing container.

## Features

- First-run browser setup, protected by a random bootstrap token and a verified Navidrome administrator login.
- Separate configurable Navidrome, Lidarr and Soularr connections. No server addresses, API keys or usernames are hardcoded.
- Fetch available Lidarr quality profiles, metadata profiles and root folders; optionally create a dedicated official studio discography profile without editing other profiles.
- Navidrome username/password authentication using the Subsonic token protocol. No passwords stored. The portal creates local account profiles for successful sign-ins.
- Artist lookup through Lidarr, local abstract artwork and existing artist identification by MusicBrainz ID.
- Whole-artist requests: albums, EPs and singles; future monitoring enabled. Other eligible release types depend on the chosen Lidarr profile.
- Persistent request state, manual or automatic approvals, per-user quotas, shared artist requests, retry/reconcile controls and account disabling.
- Actual Lidarr release and track-file completion counts on demand. Not a claim of availability in Navidrome or live Soularr transfer progress.
- Read-only Soularr Web UI connectivity, failed-import count and bounded classified log samples. No raw log output, configuration access or file mutations.
- SQLite persistence in one Docker named volume. No music directory mount or Docker socket. The portal never edits music tags, renames, moves or deletes media.

## Requirements

- Docker with Compose, or a TrueNAS SCALE Custom App using Compose YAML.
- A supported modern Navidrome version with direct Subsonic password/token authentication (tested contract is 1.16.1; upgrade older versions, particularly versions before 0.54.1).
- A functioning Lidarr API v1. Target integration: Lidarr 3.1.x. Other releases require testing.
- Soularr configured to poll the same Lidarr instance. For optional diagnostics, enable Soularr's Web UI and expose its port **privately** to the portal. Upstream typically uses 8265; check your mapping. Older Soularr versions without `/api/failed-imports` can still process requests through Lidarr; leave the Soularr URL blank.
- An existing Lidarr quality profile and music root. Quality ordering is determined by your actual profile, not its name.

## Quick start (Docker Compose)

Extract the source or clone your repository, then from the project directory:

```sh
umask 077
printf 'SETUP_TOKEN=%s\nCOOKIE_SECURE=false\nTZ=UTC\n' "$(openssl rand -hex 32)" > .env
docker compose up -d --build
```

Open `http://YOUR_SERVER:19473` on a trusted LAN. Read the setup token locally from `.env`. Do not commit that file or expose the setup page publicly. The image runs without root, with UID/GID 10001. A new named volume is initialized from `/data` in the image.

1. Enter internal Navidrome and Lidarr URLs, the Lidarr API key, and optionally Soularr's private Web UI URL. URLs must be reachable from inside the container; `localhost` refers to the portal itself.
2. Enter a Navidrome administrator username and password; test login. The portal also tests that invalid credentials are rejected during setup. Use direct Navidrome authentication, not a proxy that automatically supplies a user identity.
3. Load Lidarr profiles. Choose a quality profile and root folder. Use **Create discography profile** to create a dedicated profile if desired, or select a compatible one. Creation is an explicit action and requires an administrator. The default created profile allows primary Album, EP, Single, secondary Studio and official releases only. The portal does not edit existing profile definitions.
4. Optionally test Soularr. Leave Lidarr missing-album search unchecked if Soularr is handling searches. Auto-approve defaults off; each user can be trusted individually. The default limit is five artist requests per rolling 24 hours.
5. Finish setup. Sign in with another Navidrome account to test the request/approval flow. In Administration, approve a single artist and inspect its resulting settings in Lidarr before enabling broad auto-approval.

## TrueNAS SCALE / published image

After the repository maintainer publishes a version to GitHub Container Registry and makes the package public, copy `compose.truenas.example.yaml`. Replace `YOUR_GITHUB_USERNAME` with the actual lowercase repository owner, and replace the setup token with a fresh random value (`openssl rand -hex 32`). Do not commit the configured file. Paste the result into Apps > Discover Apps > Custom App > Install via YAML (wording varies by release). Open `http://YOUR_SERVER:19473` to complete setup. No local source directory, SSH, or music storage mount is needed for the basic portal. V0.6 file diagnostics need an optional music mount; failed-attempt classifications need the optional Soularr data mount. If port 19473 is occupied, choose a different host port. The container runs on port 8080.

For upgrades, back up the persistent named volume and edit the image version in the same Custom App, retaining the existing volume. A new app name can create a separate volume. If migrating an old source-built installation, back up and migrate its volume explicitly. See public access and security below.

## Publishing (maintainers)

Push the extracted repository (including hidden `.github` and `.gitignore` files) to a GitHub repository named `music-requestarr`. The CI workflow tests each push. Create a GitHub release/tag such as `v0.13.0` targeting the tested main branch. The included Publish container workflow runs tests and publishes version `0.13.0` and `latest` to `ghcr.io/<lowercase-owner>/music-requestarr`. It uses GitHub Actions' built-in token with package write permission; no personal token is required. The workflow targets amd64 and arm64; successful remote builds are required to verify these platforms. After the first publication, open the package settings and change visibility to Public if necessary (public repository visibility alone does not guarantee public package visibility). Use a pinned version for installations. For future releases, update `VERSION` in `app.py` and the changelog, commit, test, then create a new version tag. Review action versions and consider pinning actions to reviewed commit SHAs before production release. Do not publish real `.env` files, tokens, database backups or private configuration. The older setup screenshot is retained as a reference for the first-run workflow.

## How artist monitoring works

The portal queues an approved request in SQLite. A single worker resolves the MusicBrainz ID in Lidarr, creates the artist (or updates the existing artist's monitored flag, future monitoring and metadata profile), issues a `RefreshArtist` command and waits for completion. It then monitors eligible known Album/EP/Single release groups with `/api/v1/album/monitor`, re-reads the releases, and marks the request monitored only after verification. Existing artists retain their paths, quality profiles and tags. Existing monitored releases outside the requested types are not unmonitored; if you select a broader metadata profile, Lidarr may also monitor additional eligible types. Existing release eligibility and official status depend on Lidarr metadata. Refreshes can take time, and metadata gaps cannot be fixed by the portal. Administrators can retry failed jobs without intentionally duplicating an artist. A crash between external API calls can leave a partial change; retries reconcile by MusicBrainz ID rather than claiming transactional rollback.

Soularr remains the acquisition worker. It discovers missing monitored releases through its own Lidarr polling; this portal does not invoke an undocumented Soularr run-now endpoint. Optional Lidarr search submits a missing-album search only for that artist. Music acquisition depends on authorized sources, actual Soularr configuration, availability, and Lidarr import success. A monitored request is not a completed download. Use content you have permission to acquire and share.

## Public access and security

Finish setup on a trusted LAN **before** exposing the portal. For HTTPS access through a tunnel or reverse proxy, set `COOKIE_SECURE=true` in Compose and redeploy. Then sign in via HTTPS; HTTP access will not retain the secure session cookie. Keep Navidrome/Lidarr/Soularr service endpoints on a trusted network; use HTTPS between hosts if traffic crosses an untrusted network. Do not expose Lidarr or Soularr administration publicly. An optional authentication gateway is useful for a small trusted community.

- Session cookies are HttpOnly, SameSite=Strict and expire after 12 hours; server-side session tokens are hashed. No Navidrome password is persisted. The portal keeps a reusable salted Subsonic token in RAM for each authenticated session; treat process memory as sensitive. After a restart, sign in again to restore library views. Navidrome admin role is refreshed on login; account revocation in Navidrome does not instantly revoke a portal session. Disable the local portal user to revoke sessions immediately.
- Service configuration and the Lidarr API key are stored in a private SQLite volume **without encryption at rest**. Treat the data volume/backups like credentials. No keys are returned by settings API. Do not store actual keys in this repository.
- Non-GET API calls require a custom same-origin header; cross-site browser requests are rejected. No CORS is enabled. Rate limiting is per source IP and user; users behind a proxy can share an IP quota. Use a reverse proxy for additional rate limits and request-body limits. The app does not trust spoofable proxy headers.
- Only administrators can set service URLs. The portal does not follow redirects on service requests. Abstract artwork is bundled locally and assigned deterministically. V0.5 can contact fixed public metadata and supported artwork hosts; admins can disable metadata providers and release covers. The Cover Art Archive is loaded in the browser, so the browser can contact that service directly. 
- The Docker image intentionally runs one worker/one replica. Do not run multiple replicas against the same SQLite volume. This is an alpha, not a security-audited multi-tenant service.
- Changing Lidarr's URL after requests exist is blocked to prevent mixing server identities. Changing active service settings while jobs are processing is also blocked. Back up data before making integration changes.

## Develop and test

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --check static/app.js
# Optional browser smoke tests (install playwright and Chromium separately)
CHROMIUM_PATH=/usr/bin/chromium python tests/browser_smoke_v040.py
CHROMIUM_PATH=/usr/bin/chromium python tests/browser_smoke_v050.py
```

The CI workflow runs the tests, checks JavaScript and builds the Docker image on GitHub Actions. A real deployment smoke test is still required. The repository includes no private server addresses or credentials. Public developer attribution and project links are intentional. If publishing, review the proposed license and replace the copyright holder if desired. See `SECURITY.md` and `CHANGELOG.md`.

## Upstream API references

- [Navidrome Subsonic API](https://navidrome.org/docs/developers/subsonic-api/)
- [Lidarr source](https://github.com/Lidarr/Lidarr), particularly `ArtistController`, `AlbumController`, `MetadataProfileController`, `RefreshArtistCommand`.
- [MusicBrainz API](https://musicbrainz.org/doc/MusicBrainz_API)
- [Wikimedia image metadata](https://www.mediawiki.org/wiki/API:Imageinfo) and [Wikipedia reuse terms](https://en.wikipedia.org/wiki/Wikipedia:Copyrights)
- [Cover Art Archive](https://musicbrainz.org/doc/Cover_Art_Archive/API)
- [Soularr source](https://github.com/mrusse/soularr), specifically `webui/webui.py` (`GET /api/failed-imports`, `GET /stream`).
