# Music Requestarr v0.13.0

## Library maintenance

- Automatic Tagger has a category-level switch for every Library Fixes category. Turning off a category excludes its findings from filters, active issue counts and the health score, and prevents automatic writes for that category. Settings take effect when saved. Detailed detection and automatic repair switches remain available. Essential artist tags are still set when an enabled Singles move requires them, even if the general Metadata category is disabled.
- Exact artist-prefixed or suffixed Singles folder aliases (for example AJR/AJR - singles) are recognized when the file has a Singles album tag or verified single metadata. They are moved to Artist/Singles only with folder correction enabled. Explicit album/EP evidence and ambiguous mixed releases block automatic moves. Unrecognized folders are not assumed to be singles. Collisions never overwrite another track. Empty alias folders are removed after verified moves, using the existing safe cleanup and cover preservation rules.
- No custom album IDs are created. Consistent artist and album artist tags and the existing standard album grouping policy are retained. Recording IDs, dates, artwork and track numbers remain intact unless the user explicitly edits those fields.
- New imports receive priority over queued non-scan backlog where possible. Already running repairs finish normally or can be paused/stopped using existing controls. Settling, import protection, permission checks, retries and the repair window still apply.
- Library Fixes has a quick Artist/Cause switch. Cause groups use the active category and exact repair reason. Filters stay active while switching. Actions apply to the selected cause group, with sample paths, the reason, proposed values and removals. Review-only categories offer review/export/dismissal instead of pretending to repair audio.
- Category counts refresh during repair jobs. The count is based on the current index; a follow-up scan verifies any temporarily provisional counts.
- Automatic Tagger has a recent import summary and searchable repair history, with actual recorded before/after values, source/destination paths and status. Recent import summaries start with files first detected after this release and retain up to 90 days of tracked activity. Historical repair records already in the database remain visible; older records may not contain all historical values.
- Genre memory learns exact unapproved combinations from successful explicit corrections, including earlier cleared genres when their signatures still match. Existing conflicting learned rules are not overwritten by inferred evidence. Strong approved mappings and local context still take priority, unresolved genres can be cleared, and the original values stay available in the existing Genre Manager.

## Listener features

- My Music > Your listening: personal records, monthly taste evolution with proportional genre bars, and a time machine for any available recorded month. Metrics use retained dated plays rather than guessing old dates.
- My Music > Mixes: forgotten favorites (repeated tracks with a known last play more than 60 days ago), historical mixes, unplayed tracks from partly completed albums, and unplayed library discovery. These are separate from regular daily mixes and use the signed-in user's accessible Navidrome library. Save to Navidrome through the existing playlist flow. Unplayed means no known historical play and no nonzero API play count; an incomplete history cannot prove a track has never been heard.
- Profile: choose up to four unlocked mineral achievement collections to pin to the public profile. Only unlocked collections can be pinned. Public visibility respects the user's showcase setting.
- Community: shared favorite artists and genres when both listeners permit taste sharing. No raw per-track histories are exposed by this feature.
- Animated switches, lightweight loading transitions, readable cause groups, compact global maintenance status. Reduced-motion preferences are respected.

## Validation and limits

The application uses local synthetic audio and simulated Navidrome/Lidarr responses for regression tests. Real-library behavior also depends on the deployed services, file formats, filesystem permissions and available history. Review a preview scan after upgrade. No changes to your Navidrome configuration or new metadata fields are required. Routine backups remain controlled by your existing backup policy.
