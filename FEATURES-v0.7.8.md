# Music Requestarr v0.7.8

## Artist policy

Artist and Album Artist both equal the first directory under the music root. For example, all tracks under /music/Lil Baby use Lil Baby. Normalize Artist repairs these fields and removes enabled extra aliases, artist MusicBrainz IDs, composer, performer, producer, mixer/remixer, conductor, writer and other contributor metadata. This intentionally discards contributor credits. Use separate detect/auto-fix switches if you want to keep any category. It does not strip canonical Artist or Album Artist, recording IDs, titles, dates, track numbers or embedded artwork.

The advanced editor is for deliberate manual edits; the automatic root-folder rule still takes precedence for artist identity. Manual genre choices remain protected from automatic changes. No track renumbering is performed. Missing title checks remain configurable and off by default.

## Singles policy

A confirmed standalone single is a file already in Artist/Singles, or the only audio file in a direct release folder without nested directories or metadata indicating a multi-track album/EP. The repair writes Album=Singles, Artist and Album Artist equal to the root artist folder. It removes conflicting album IDs, release-group IDs, album-version fields and the retired REQUESTARR_ALBUMID. It never generates a replacement ID. Original dates and recording identifiers are preserved. Genuine multi-track albums retain their existing release IDs to avoid unrelated albums merging. Multi-file or protected release folders outside Singles require review instead of automatically moving their contents.

Repair Singles completely writes standard tags and moves eligible files to Artist/Singles. Metadata-only, folder and conflicting-ID actions are also available. Folder moves require write permission, a stable non-importing source, no destination collision and current verification; no overwrite. Embedded art is preserved, and valid release sidecar art is embedded before moving if necessary. Original non-audio sidecars and folders remain in place. Lidarr tracks individual release files and does not guarantee awareness of moved paths. The move ledger provides a read-only check of exact trackfile paths; it does not change monitoring or automate searches.

## Genres

Approved list, expanded existing genre mappings, learned exact combinations, strong album or artist evidence, and optional genre stripping when unresolved. Choose an approved genre in manual fixes; missing genres are separate. Bulk controls can resolve automatically, apply a strong artist baseline, assign an approved genre or clear unresolved invalid tags. Existing genre mappings and saved manual overrides persist.

## Admin workflow

Library Fixes supports all matching results, selected artist groups, album groups and individual issue selections. The same relevant actions are available at each scope. Review-only findings (duplicates, quality, corrupt audio, artwork) support inspection or export, not blind audio deletion. Routine repairs submit once, with inline totals; destructive duplicate quarantine retains its explicit confirmation. Job Queue reports actual completed/failed/moved counts. Live Tagger Activity shows metadata changes, and existing incremental file watching and independently scheduled full scans remain.

No permanent backup in None mode; the verified temporary file protects the original against a failed edit, not against a successful unwanted edit. Full backup policy is available and quarantine uses a full backup. Retry obsolete jobs only after rescanning and selecting under the new policy. The app does not rewrite all historical tracks merely by upgrading; the first metadata scan refreshes the index and the administrator controls existing library repairs.

## Verification and limits

Use UPGRADE.md for the pilot and Navidrome configuration rollback. Tests use generated silent audio and mock service connections. A real Navidrome 0.65.0 smoke test verifies standard grouping across mixed audio formats and release dates, avoiding custom IDs. TrueNAS ACLs, live credentials, playlist continuity, and Lidarr reconciliation need validation on your server.
