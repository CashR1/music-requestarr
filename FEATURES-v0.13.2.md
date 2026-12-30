# v0.13.2: Singles recovery

## Classification and repair

- The root artist folder is authoritative. The canonical album and destination are Artist/Singles with Album=Singles and Artist/Album Artist=Artist. No custom file tags are created. Recording IDs, track numbers, dates and audio are not changed by Singles grouping.
- Explicit single release metadata is valid evidence. For releases with no recognized type, a single audio file is a candidate when the title matches the folder name (ignoring a trailing year) and album tag is absent, matches the title, or is already Singles. Track/disc metadata must not imply a larger release. Nested or unreadable folders, conflicting protected types, and known catalog albums or EPs are not inferred to be singles.
- The scanner checks eligible old paths on incremental scans, not merely new imports. Existing wrong tags and misplaced files are independent findings. A failed repair retains pending work and the actual finding until completion.
- Complete repair edits an independent temporary copy, verifies standard tags, then publishes it at the canonical destination. It does not expose a partially edited source if moving fails. Optionally use metadata only and move later. A later pass still identifies the standalone source. Empty source release folders are removed after a successful move when enabled; unrelated contents are retained. Verified source artwork can be archived and preserved.
- Existing destination audio is decoded and compared. Identical verified duplicates are quarantined with a full restorable backup. Different versions retain distinct names. Unverifiable collisions stay visible for review.

## Import and catalog behavior

- Queue protection is optional and off by default. Local settlement, metadata validation, signature and file identity checks remain active even when Lidarr is unavailable. Existing installations switch to this once; admins can enable strict protection again.
- Full scans bound catalog requests to limit load. Scoped artist lookup is repeated during live repair verification when release-group information or provisional one-file evidence is available. Unavailable catalog data does not block normal local repairs.
- Repeat-download prevention remains optional and only modifies a uniquely verified complete Lidarr Single, with matching retained track count and track titles and exact root artist. Existing move histories without a release ID can use explicit single type or recorded standalone-folder evidence plus exact original release title. Albums, EPs and whole artists are not unmonitored. Restore monitoring in Wanted management. Lidarr's file-path reconciliation is separate and may still need a Lidarr rescan.
- Known limitations: a one-track release can be an album, and missing or wrong source metadata can make this ambiguous. The heuristic is configurable and does not indiscriminately move every one-file folder. The 15-minute settlement window stays configurable; filesystem verification reduces, but cannot eliminate, races with external writers.
- Automatic Tagger diagnostics show pending rechecks, unresolved single decisions and monitoring review reasons. New metadata is never written just to mark a Requestarr repair.
