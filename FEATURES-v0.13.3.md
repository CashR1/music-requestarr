# v0.13.3: Singles synchronization

## Navidrome

- Automatic and manual verified Singles moves default to two separate stages: tag at the source, wait for a successful Navidrome scan, then relocate the exact same audio bytes and wait for another completed scan.
- Files are grouped into batches, not a scan for every song. Pending work persists in Requestarr's database over restarts. Failures defer movement or retain the file for review.
- The Automatic Tagger's Automation queue displays pending scan stages and the paths of any unresolved old entries.
- With the existing read-only Navidrome history database mounted, the coordinator verifies the updated source path before moving and the new path after moving. Without it, the coordinator still waits for the scan completion marker, but cannot verify exact paths. Navidrome's database is never edited by Requestarr.
- Configure a persistent admin API key as NAVIDROME_SCAN_API_KEY, or keep a valid Requestarr admin's Navidrome session. Both Refresh Navidrome after repair and Synchronize Singles moves with Navidrome must stay on. Otherwise staged moves wait.
- Old grayed-out entries created by earlier versions are not automatically deleted. Use Navidrome's supported missing-file remapping if a replacement is known. Keep Scanner.PurgeMissing set to never to avoid deleting listening history before remapping.
- Identical collision quarantine retains a full verified backup; it can still leave an old entry in Navidrome, because the replacement was already indexed. Review the reported paths. No custom audio tags are added. Existing track identities, dates and track numbers are preserved.

## Lidarr

- Automatically unmonitor verified complete individual singles. This includes previously consolidated tracks where exact artist, canonical tags, unique single release title and complete track titles agree, even when old move history is unavailable.
- Use retained release-group evidence or verified original folder provenance where available. Multiple possible releases, incomplete lists, protected albums/EPs and conflicting IDs are left monitored.
- The protection pass checks up to 24 artists with Singles folders per scheduled cycle using artist-scoped catalog requests. It also checks the matching Lidarr queue scope without blocking other unrelated imports.
- Individual release changes are verified through Lidarr's API. Existing artist monitoring is not modified. Each automatic unmonitor has a restore snapshot in Wanted management. Already unmonitored releases are not changed.
- Lidarr's file availability count may still read 0/24. The unmonitored owned releases no longer count as wanted, while genuine missing singles remain monitored. Requestarr does not fabricate track-file records or edit Lidarr's database.
- If a previously automatically protected file disappears, only restore monitoring after a readable canonical directory, repeated missing observations separated by at least five minutes, no verified matching replacement, no conflicting queue or monitoring snapshot, and zero imported tracks in Lidarr. Restoring manually through Wanted management opts that release out.
- Keep Automatic Tagger, automatic application, Singles detection, and Automatically unmonitor verified owned singles enabled.

## Testing limits

Regression tests use synthetic audio and mocked service responses, including a read-only simulated Navidrome database. No live server changes are performed. The existing no-permanent-backup preference is preserved; take a dataset snapshot before bulk changes.
