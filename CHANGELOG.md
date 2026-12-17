# Changelog

## 0.4.0 (alpha)

- ListenBrainz community charts and similar artists, MusicBrainz genre search and per-page popularity rankings, plus Lidarr name search. No Last.fm.
- Confirmed bulk artist requests and recorded job-state timelines; normal quotas and approvals preserved.
- Optional read-only slskd downloads and transfer progress, library diagnostics and daily storage/growth snapshots, missing releases and sampled import errors.
- User-scoped artist collection and 300-artwork gallery.
- Wrapped-style summaries, genre taste map, separate request and discovery streaks, 26 persistent achievements, six recurring challenges and opt-in competition rankings. Listening observations require manual user snapshots; no exact historical minutes or scrobble totals are inferred.
- Reduced-motion-aware transitions and v0.4 frontend cache busting.
- Additive SQLite migration; previous artwork assignments, configuration, requests and community preferences retained.
- 29 backend tests and simulated Chromium DOM smoke tests pass. Direct browser navigation, live upstream services and Docker deployment remain unverified locally.

## 0.3.0 (alpha)

- Random discovery, monitored-release calendar and weekly catalog recommendations based on Navidrome frequent-album genres.
- User-scoped listening summaries, opt-in community leaderboard and request milestones.
- Admin-only acquisition dashboard with real Lidarr history event counts and bounded, classified Soularr log samples.
- Nine preset themes, uploaded logo/favicon, custom login text and artwork, animated ASCII hero and waveform.
- Three-step first-run wizard. Versioned frontend assets and no-store cache headers for JS/CSS prevent stale upgrade interfaces.
- Preserves the original 300 artworks, request worker, service credentials, users and requests. New community preferences table is additive.
- 22 backend tests pass; simulated Chromium DOM flows pass. Live Docker and upstream integration not yet verified.

## 0.2.0 (alpha)

- Waveform branding, favicon, mobile icons and 300 bundled abstract SVG covers with stable artist assignments.
- Artist detail views, community/trending feeds, recent user-scoped Navidrome albums and matched artist links.
- Debounced search, request filtering and batched progress updates, profiles, themes and mobile layouts.
- Configurable server name, logo and accent, optional Cash Royer developer attribution, opt-in GitHub update checker, nonsecret export and audit log.
- Additive SQLite migration, session revocation, existing setup and request worker retained.
- 15 automated tests pass using simulated services. Live Docker and browser integration remain to be verified.

## 0.1.0 (alpha)

- First-run configuration and explicit creation of a dedicated Lidarr metadata profile.
- Navidrome authentication, portal user permissions and persistent sessions.
- Lidarr artist search, approval workflow, discography monitoring, future release monitoring and retry/reconciliation.
- Optional read-only Soularr status check and Lidarr completion counts.
- Responsive ASCII/editorial visual design, Docker Compose, tests and CI.
- Renamed public project to Music Requestarr; added tag-triggered GHCR publishing and published-image TrueNAS Compose example.
