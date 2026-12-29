# Music Requestarr v0.7.6

## Fast genre corrections

Automatic Tagger opens All corrections by default. Each row supports a single Apply action without a repeated confirmation dialog. The high-confidence and all-suggestions buttons create one fixed selection for every matching group across pages in the current tab/search. Approved, already queued and unresolved groups are not silently rewritten; unsupported files are skipped. Explicit approval of a new genre also uses one click. The current backup policy is shown before edits.

High-confidence suggestions prefer a manually learned normalized tag combination, one existing approved genre, or agreeing recognized aliases. If multiple approved genres compete, a strong local album/artist majority or an explicit parent-to-child genre relationship can suggest a medium-confidence choice. Medium suggestions require explicit bulk or manual approval and are not automatically applied to new files by this policy. Conflicting and missing genres without evidence remain reviewable. The optional Remember exact genre choices switch learns the entire normalized combination, not each independent tag component. Existing individual alias rules are preserved. Learn rules are saved on job execution before file changes; file-level errors remain separately visible.

## Simplified library-wide controls

Library Fixes retains the artist/album/song hierarchy and existing categories. The same contextual repair actions can target selected findings or all matching artists, albums or songs, including all matching pages. Normalize Artist sets Artist and Album Artist to the top-level artist folder and removes detected redundant artist lists, sort/credit aliases and artist-specific identifiers. Both the automatic configuration and manual group menu combine artist identity rules; existing mixed automatic settings retain their values until changed. Explicit manual normalization overrides the selected artist identity tags; automatic repairs honor prior manual locks.

Release, release group, recording, track, disc, work, non-artist MusicBrainz IDs and unrelated metadata are preserved by automatic normalization, including the legacy Singles repair path. Prior releases may have removed identifiers; this version does not reconstruct them. Existing stale findings can be refreshed with an incremental preview; a full metadata reread is optional to discover aliases that older scanners did not index.

Duplicates, corrupted audio, low quality and missing artwork remain review-only rather than destructive bulk actions.

## Metadata Editor

Music Stack > Metadata Editor shows indexed files with sortable, searchable columns, pagination, current tag values and multi-selection across pages. Selection can include all matches with exclusions. Check only fields you want to change; checked blank fields explicitly clear a tag. The editor applies a reviewed selection to supported files, with the same signature validation, import guard, permission and backup rules as Library Fixes.

Supported common fields include title, artist, album artist, album, genre (approved list), date, track/disc, composer, comment, grouping, copyright, BPM, language, ISRC and other format-supported fields. Additional fields collapse by default. For an individual file the raw tag inspector supports editing certain existing custom text fields (Vorbis text comments, ID3 TXXX and selected MP4 text atoms). Structured/binary tags, MusicBrainz IDs and genre fields are protected in raw mode; use normal controls for the approved genre. Multi-value or unsupported raw fields are inspect-only. Artwork remains in Artwork Manager. This is an independent native editor, not a full desktop tagger clone or a filename-renaming tool.

## Bulk processing

New fast bulk jobs use 1–4 configurable workers, default 2. Each file gets one verified temporary replacement for all consolidated repairs; moves and per-file legacy mapping updates run serially. The initial import preflight can reuse a very recent successful queue check, but every publication still requires a fresh Lidarr check. A verified unchanged Requestarr replacement can be edited immediately; files externally changed or newly imported still observe the settle delay. Jobs retain progress, throughput, ETA, pause/resume, cancel and failed/unattempted retry. Pause waits for in-flight operations to finish and holds the maintenance worker until resumed or cancelled; process restarts mark interrupted jobs rather than resuming them automatically.

The index is updated immediately after verified edits; one coalesced incremental issue refresh and configured Navidrome scan follow after the queue drains. No permanent tag-only backup is made under the existing None setting, while moves and duplicate quarantine still use full backups. Actual speed depends on disk throughput, file sizes, ACLs, import queue and service latency. Old queued jobs remain valid but use the original serial mode unless created with the new fast selection.

## Validation

Automated tests use generated silent FLAC and MP3 files, simulated service responses, filesystem/ACL failure tests, real verified metadata writes and worker pause/resume checks. Chromium smoke testing covers desktop and mobile workflows and administrative access. The source release has not been published to GHCR or tested against the live TrueNAS dataset.
