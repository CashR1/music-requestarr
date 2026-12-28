# Music Requestarr 0.6.0 alpha — Music Stack

## Administration sidebar

Persistent desktop sidebar, scrollable mobile menu, listener and administrator sections. Existing discovery, search, accounts, requests, artist profiles, collection, watchlist, calendar, community, inbox, profiles, achievements, themes and integrations are preserved.

## Music Stack

- Reachability checks for Lidarr, Navidrome, Soularr, slskd, ListenBrainz and optional private VPN health endpoint.
- Lidarr version/start time, Navidrome scanning state when returned by its API, slskd retained transfer counts/state summaries, Lidarr queue and history.
- Wanted counts, backup-backed monitoring pauses, file issue counts, storage usage and threshold warning.
- Background daily queue snapshots (optional), storage/library growth and import activity (existing V0.5 dashboards), request state statistics and filtered classified logs/audit.
- Optional Soularr and Music Tagger log mounts; timestamps and recognized progress percentages are shown, not raw credential-bearing logs.
- Service reachability is not container uptime or proof of worker activity. No Docker socket, no remote shell, no service-control API.

## Wanted management

- Read Lidarr Wanted releases with bounded pagination (up to 10,000 records); group by artist and warn at a configurable threshold. Counts are releases, not individual tracks.
- Read Soularr search_attempts.json and failed_imports.json when mounted, distinguish repeated failures, cooldowns, and failed imports. Older versions without these files show unverified, not healthy or failed by assumption.
- Manually set an individual artist to None: disable artist monitoring, future monitoring, and currently monitored releases. No files are removed. Save previous state before API writes and verify changes.
- Manually unmonitor an album without disabling new releases for its artist.
- Restore saved monitoring from the paused list. Partial failures retain the snapshot for review.
- Opt-in automatic album unmonitoring after confirmed repeated failures; defaults off. Up to five per maintenance cycle, never automatically disable entire artists. Skip active request/queue entries. The portal refuses to re-enable an explicitly paused artist through its request worker until monitoring is restored.
- Cooldown label follows configured display interval; set Soularr's real retry interval in its own configuration. The portal does not change Soularr config or infer failures from elapsed time.
- Do not manually restore the same artist in Lidarr and the portal simultaneously. Restore from the portal before changing that artist's monitoring settings elsewhere.

## File issue scanner

- Recursively walk an optional music dataset, skip symbolic links and dot directories, inspect local audio headers/tags using Mutagen, and publish a completed snapshot.
- A missed-single candidate has exactly one audio file in an artist/release folder with no child directories. Non-audio files such as cover.jpg and nfo are ignored. Already consolidated Singles folders are checked for incorrect album tags. Nested or multidisc folders are conservatively excluded from single classification when they contain subdirectories; independently named one-track disc folders can still be candidates.
- One audio file is a heuristic, not proof of a single. An incomplete EP/album can look identical. Review the preview before editing.
- Flag possible duplicate artist/title/duration, unreadable headers, missing album/title/genre tags and folder artist mismatches, and missing embedded/external art. These findings are evidence for review, not proof of corruption or duplication. No automatic deletion.
- Progress by number of files/folders checked and scan elapsed time; no misleading percentage for a scan whose total is not yet known.
- Filter by path/category and paginate. The scan runs in a background thread; previous published results remain available during the next scan.
- Library mount read-only by default. A separate env opt-in and read/write mount are required for repairs.

## Single corrections

- Review one candidate at a time, show current/proposed album, artist, album artist, and target path.
- Set Album=Singles, Artist and Album Artist to top-level artist folder. Remove supported MusicBrainz album/artist grouping identifiers to reduce split albums. Retain other tag fields where the format supports them. Case-specific tag behaviors can differ by format.
- Optionally move the audio to artist/Singles/original filename. No overwrite of an existing file; same-dataset hardlink support necessary for a safe move/undo. Existing empty folders and sidecars remain untouched.
- Supported repair formats: MP3, FLAC, M4A, OGG, OPUS (depending on Mutagen format support). Others are review-only. Actual payload is not re-encoded.
- Verify file size/mtime, single-folder status and tags; skip files modified in the last 10 minutes. Confirm Music Tagger and other writers are paused; default guard blocks writes while Lidarr queue is active/unverifiable. No cross-process locking is available.
- Copy original file bytes to private /data/v6-repair-backups before modifying. Verify tags before publishing. Log a repair record and allow undo if files have not changed since the repair. Backup files are retained until manually archived/deleted after verification. Budget disk space.
- Rescan after changes. Moving files outside Lidarr changes paths and consolidated tags can affect album matching. Review Lidarr's library/manual import afterward and allow Navidrome to scan. The portal does not automatically rescan or modify the database of the player or tagger.
- Non-single issue types are review-only in this release. This is deliberate to avoid unintended mass file changes and misclassified albums.

## Validation

Python regression tests with fake upstream services and a local generated silent FLAC fixture. Node syntax validation. The v0.6 browser smoke script is provided for environments with a working Chromium; test the UI and real service/version contracts on a staging installation before enabling file writes. This is an alpha GitHub-ready source package, not a published container image.
