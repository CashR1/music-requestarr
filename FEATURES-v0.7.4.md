# Music Requestarr 0.7.4

## Genre correction workspace

Open Automatic Tagger and scroll to Genre distribution & corrections.

- Approved genres: tracks whose entire genre field is exactly one approved value.
- Consolidation needed: single raw tags with a known replacement, including spelling variations and explicit compound aliases.
- Unmapped genres: single raw tags without a reliable mapping.
- Multiple genres: multiple tag values, duplicates, or unrecognized compound strings. Each complete combination is counted once per file; component names do not become separate findings.
- No genre: optional, controlled by the existing Missing genres detection switch.

Choose a target from your saved approved vocabulary, then select Consolidate & fix and confirm the file count. The job uses the actual indexed paths and file signatures, and rewrites the selected genre field to exactly one approved value. Single unapproved tags learn the selected mapping for future imports. Multi-value combinations never teach global component mappings. Add to approved genres adds an eligible single genre to your list and normalizes the matching files when necessary; files already tagged exactly that genre need no write.

Confirmation does not depend on automatic repair settings. Existing file write authorization, import protection, settle time, backup policy and signature verification remain enforced. The job can be partial or failed if files change or cannot be edited; see System Activity / Job Queue. The new rule is saved when the confirmed job starts, even if some file writes fail. Exact approved tags do not appear in a correction group. The report reflects successful writes immediately and a subsequent refresh rebuilds other issue suggestions.

## Tagger Activity

Automatic Tagger now includes the recent activity at the bottom. The live log records new and externally modified files following the initial index, scan summaries, metadata repairs, genre rules and deferred files. It refreshes while the page is open. The event history retains the latest 3,000 events; existing repair history and undo controls remain available. It does not fabricate historical file detections from older releases. A full scan does not log every unchanged file as a new import.

## Navigation

Music Stack contains Overview, Library health and Artwork Manager. System Activity contains Acquisition activity, Job Queue and System logs. The old internal shortcuts still open their associated tabs. Tagger Activity shortcuts jump to the section in Automatic Tagger. All administrative pages and new endpoints require an administrator session.

## Upgrade

No new environment variables, volume paths, API keys or privileges are needed. Keep the existing /data and /music mounts. The database adds one event table. Existing configuration, genre mappings, user accounts, history, and backup policy are preserved. The source ZIP is intended for the existing GitHub repository; the container is published by the existing release workflow after tagging v0.7.4.
