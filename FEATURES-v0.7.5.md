# Music Requestarr v0.7.5

## TrueNAS repair compatibility

The reproduced failure was not the creation of the temporary audio file: Python's copy2/copystat attempted chmod, and the dataset refused that operation. The shared repair copy helper avoids redundant chmod calls, copies bytes into a new exclusive temporary file, preserves supported timestamps and extended attributes, and handles EPERM/EACCES on chmod of that new file. Actual create, write, metadata save, verification, and publish failures still stop the repair. It does not run as root, widen Docker privileges, or change the dataset ACL. It rejects an obvious broadening of group/other mode bits when chmod is restricted.

A replacement is a new inode and can be owned by Requestarr or inherit ACL entries from its containing directory. Explicit source-file ACLs or ownership are not guaranteed identical. The repair records permission differences and any attributes it could not copy. Test a representative file and verify the repaired file is readable by the other services before mass corrections. If the dataset denies actual file replacement, set the narrow required inherited ACL for the service account; do not strip ACLs, use recursive chmod, or switch the container to root just to bypass this check.

The diagnostic tests temporary create/write/chmod/replace/remove. Passing does not guarantee permission to replace every existing file. A repair uses the original signature and rechecks the import guard before publication. Failed pre-publication operations clean their temporary files and unused backups when safe. No-backup tag repairs remain non-undoable. Moves and duplicate quarantine still retain full backups. Three consecutive permission failures stop a bulk or automatic repair run; new failed bulk jobs can be retried with fresh validation and confirmation. Jobs from earlier versions may not contain retryable plans.

## Library Fixes

Artist and album rows include issue counts and example current genre tags. Expand Issue breakdown to see exact combinations, track counts, suggestions and approved-genre selectors. Apply a genre to only that exact raw-tag group or use the group action for affected tracks. An explicit whole-artist or album edit is available when desired. A local group correction does not change the global alias rule. Full metadata editors remain available for detailed edits.

Fix Group shows relevant operations, including applying safe suggestions, choosing an approved genre, moving already-tagged singles, correcting only the Singles tag, repairing both folder and tags, and metadata-specific actions. Review-only categories stay review-only rather than triggering unsafe mass deletion. Artwork uses validated local covers or cached artist photos when available, with a generic fallback.

For example, the folder Artist/Release/Song.flac with album tag Singles can be moved to Artist/Singles/Song.flac without altering the artist identity. The tag-only action does not move the file. Single detection is based on one audio file in the release folder; multi-track releases, destination conflicts, and changed files require review. Lidarr can expect its own release folder layout, so verify its import/index behavior for moved tracks.

## Live operation and navigation

Music Stack groups health, artwork, and File Explorer. System Activity groups queue, acquisition, and system logs. The log page has collapsible sections for live tagging, repairs/jobs, errors, service events, sync and audit. Automatic Tagger also shows the active/latest repair path, before/after tag values, stage, permission warnings and recent events. The view refreshes periodically; it is not a raw terminal stream. Existing settings, saved genre lists, manual locks, data and role restrictions remain.

## Validation

Automated tests use generated silence files, simulated service responses and a simulated TrueNAS chmod restriction. The browser smoke test exercises desktop/mobile navigation and admin restrictions. Native TrueNAS ACLs and real service integrations still need validation on the target server.
