# Music Requestarr

**A small request portal for Navidrome, Lidarr and Soularr.**

Search for an artist, request the entire eligible discography, and keep future releases monitored. Listeners use their existing Navidrome accounts; administrators control access, quotas and approvals. The interface uses paper-and-ink styling, an editorial grid, configurable accents, ASCII-inspired styling and 300 locally generated abstract artworks.

**Status:** v0.2.0 alpha. Tested against simulated service responses; live integration testing is needed before public production use. This project is not affiliated with Navidrome, Lidarr or Soularr.

![v0.1 Discover screen with demonstration data](docs/discover.png)

[First-run setup preview](docs/setup.png)


## What's new in v0.2.0

- Waveform favicon, mobile icons and installable online web app. HTTPS is required for service worker registration on remote hosts. No authenticated responses are cached for offline use.
- 300 original abstract SVG covers across 20 design families. Each artist receives a stable hash-based assignment; artwork collisions are normal.
- Artist detail pages, release counts and availability from Lidarr, request progress refreshed in batches, community activity and trending artists. Release lists are available after Lidarr has indexed an artist.
- Recent Navidrome albums and artist links using the current listener’s own credentials. Set a browser-accessible Navidrome URL under Appearance. Ambiguous matches are not linked.
- Debounced search, device-local search history, request filters, profile statistics, paper/midnight/blueprint themes and responsive layouts.
- Server name, selectable logo and accent, developer attribution linking to cashroyer.com (admin can hide it globally; users can hide it on their device).
- Service status, retry controls, opt-in GitHub update checks, nonsecret export, audit trail and session revocation. Existing accounts, jobs, sessions and service configuration use the same database.

### Known limits

This is an alpha. Automated tests use simulated service responses. Live Docker builds and browser end-to-end tests are still required. Soularr is read-only; progress is Lidarr library completion, not transfer speed. Update checks are opt-in and initiated from Settings. Logos and accents are bundled choices rather than arbitrary uploads. Request history remains capped by the original API, and live progress refreshes in batches of 15. The export contains private user/request history and is not a restorable full backup.

See [UPGRADE.md](UPGRADE.md) before replacing an existing container.

## Features

- First-run browser setup, protected by a random bootstrap token and a verified Navidrome administrator login.
- Separate configurable Navidrome, Lidarr and Soularr connections. No server addresses, API keys or usernames are hardcoded.
- Fetch available Lidarr quality profiles, metadata profiles and root folders; optionally create a dedicated official studio discography profile without editing other profiles.
- Navidrome username/password authentication using the Subsonic token protocol. No passwords stored. The portal creates local account profiles for successful sign-ins.
- Artist lookup through Lidarr, optional remote artist art and existing artist identification by MusicBrainz ID.
- Whole-artist requests: albums, EPs and singles; future monitoring enabled. Other eligible release types depend on the chosen Lidarr profile.
- Persistent request state, manual or automatic approvals, per-user quotas, shared artist requests, retry/reconcile controls and account disabling.
- Actual Lidarr release and track-file completion counts on demand. Not a claim of availability in Navidrome or live Soularr transfer progress.
- Read-only Soularr Web UI connectivity and failed-import count; no access to raw logs, configuration or download files.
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

After the repository maintainer publishes a version to GitHub Container Registry and makes the package public, copy `compose.truenas.example.yaml`. Replace `YOUR_GITHUB_USERNAME` with the actual lowercase repository owner, and replace the setup token with a fresh random value (`openssl rand -hex 32`). Do not commit the configured file. Paste the result into Apps > Discover Apps > Custom App > Install via YAML (wording varies by release). Open `http://YOUR_SERVER:19473` to complete setup. No local source directory, SSH, or music storage mount is needed. If port 19473 is occupied, choose a different host port. The container runs on port 8080.

For upgrades, back up the persistent named volume and edit the image version in the same Custom App, retaining the existing volume. A new app name can create a separate volume. If migrating an old source-built installation, back up and migrate its volume explicitly. See public access and security below.

## Publishing (maintainers)

Push the extracted repository (including hidden `.github` and `.gitignore` files) to a GitHub repository named `music-requestarr`. The CI workflow tests each push. Create a GitHub release/tag such as `v0.2.0` targeting the tested main branch. The included Publish container workflow runs tests and publishes version `0.2.0` and `latest` to `ghcr.io/<lowercase-owner>/music-requestarr`. It uses GitHub Actions' built-in token with package write permission; no personal token is required. The workflow targets amd64 and arm64; successful remote builds are required to verify these platforms. After the first publication, open the package settings and change visibility to Public if necessary (public repository visibility alone does not guarantee public package visibility). Use a pinned version for installations. For future releases, update `VERSION` in `app.py` and the changelog, commit, test, then create a new version tag. Review action versions and consider pinning actions to reviewed commit SHAs before production release. Do not publish real `.env` files, tokens, database backups or private configuration. The older setup screenshot is retained as a reference for the first-run workflow.

## How artist monitoring works

The portal queues an approved request in SQLite. A single worker resolves the MusicBrainz ID in Lidarr, creates the artist (or updates the existing artist's monitored flag, future monitoring and metadata profile), issues a `RefreshArtist` command and waits for completion. It then monitors eligible known Album/EP/Single release groups with `/api/v1/album/monitor`, re-reads the releases, and marks the request monitored only after verification. Existing artists retain their paths, quality profiles and tags. Existing monitored releases outside the requested types are not unmonitored; if you select a broader metadata profile, Lidarr may also monitor additional eligible types. Existing release eligibility and official status depend on Lidarr metadata. Refreshes can take time, and metadata gaps cannot be fixed by the portal. Administrators can retry failed jobs without intentionally duplicating an artist. A crash between external API calls can leave a partial change; retries reconcile by MusicBrainz ID rather than claiming transactional rollback.

Soularr remains the acquisition worker. It discovers missing monitored releases through its own Lidarr polling; this portal does not invoke an undocumented Soularr run-now endpoint. Optional Lidarr search submits a missing-album search only for that artist. Music acquisition depends on authorized sources, actual Soularr configuration, availability, and Lidarr import success. A monitored request is not a completed download. Use content you have permission to acquire and share.

## Public access and security

Finish setup on a trusted LAN **before** exposing the portal. For HTTPS access through a tunnel or reverse proxy, set `COOKIE_SECURE=true` in Compose and redeploy. Then sign in via HTTPS; HTTP access will not retain the secure session cookie. Keep Navidrome/Lidarr/Soularr service endpoints on a trusted network; use HTTPS between hosts if traffic crosses an untrusted network. Do not expose Lidarr or Soularr administration publicly. An optional authentication gateway is useful for a small trusted community.

- Session cookies are HttpOnly, SameSite=Strict and expire after 12 hours; server-side session tokens are hashed. No Navidrome password is persisted. V0.2 keeps a reusable salted Subsonic token in RAM for each authenticated session; treat process memory as sensitive. After a restart, sign in again to restore library views. Navidrome admin role is refreshed on login; account revocation in Navidrome does not instantly revoke a portal session. Disable the local portal user to revoke sessions immediately.
- Service configuration and the Lidarr API key are stored in a private SQLite volume **without encryption at rest**. Treat the data volume/backups like credentials. No keys are returned by settings API. Do not store actual keys in this repository.
- Non-GET API calls require a custom same-origin header; cross-site browser requests are rejected. No CORS is enabled. Rate limiting is per source IP and user; users behind a proxy can share an IP quota. Use a reverse proxy for additional rate limits and request-body limits. The app does not trust spoofable proxy headers.
- Only administrators can set service URLs. The portal does not follow redirects on service requests. Artist artwork is bundled locally, assigned deterministically by MusicBrainz ID, and does not contact external artwork hosts. 
- The Docker image intentionally runs one worker/one replica. Do not run multiple replicas against the same SQLite volume. This is an alpha, not a security-audited multi-tenant service.
- Changing Lidarr's URL after requests exist is blocked to prevent mixing server identities. Changing active service settings while jobs are processing is also blocked. Back up data before making integration changes.

## Develop and test

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --check static/app.js
```

The CI workflow runs the tests, checks JavaScript and builds the Docker image on GitHub Actions. A real deployment smoke test is still required. The repository includes no user credentials or personal URLs. If publishing, review the proposed license and replace the copyright holder if desired. See `SECURITY.md` and `CHANGELOG.md`.

## Upstream API references

- [Navidrome Subsonic API](https://navidrome.org/docs/developers/subsonic-api/)
- [Lidarr source](https://github.com/Lidarr/Lidarr), particularly `ArtistController`, `AlbumController`, `MetadataProfileController`, `RefreshArtistCommand`.
- [Soularr source](https://github.com/mrusse/soularr), specifically `webui/webui.py` (`GET /api/failed-imports`).
