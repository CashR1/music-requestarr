# Music Requestarr v0.7.2

## Library Fixes

Each issue now shows the current value, proposed value and the target folder when a move is proposed. Use Yes, fix or No, dismiss without opening the full editor. Use Edit details when a manual edit or duplicate comparison is needed. Edit all metadata starts collapsed.

Select a category, optionally filter by text, and select individual checkboxes, the current page, or all matching issues across every page. You can exclude individual issues from the selection. Confirm the bulk preview (eligible files, skipped issues, estimated backup size and available backup storage). Compatible changes for the same file are grouped. Uncertain genres need an approved selection; conflicting proposals and unsafe or unrepairable issues are skipped. Duplicates, low quality, missing artwork and corrupt file findings are not blindly repaired or deleted in bulk. Dismissed issues can be restored. Only admins may use these routes.

## Missed singles

- An isolated audio file in a one-file release folder outside Artist/Singles is a candidate. If its album tag is not Singles, both folder and tag need correction; if tagged Singles already, only the folder needs correction.
- A file in Artist/Singles with another album tag needs a metadata correction.
- A file marked Singles outside that folder within a multi-file or nested release is a review-only finding.
- One file in a release folder is a heuristic, not proof of a single. Check intentional one-track albums and incomplete imports before bulk approval. Folder consolidation can be disabled in the batch preview. The existing collision checks, active-import guard, source file signatures and backups still apply.

## Optional scans and new files

In Automatic Tagger or Library Fixes, independently switch suspected duplicate, low quality and missing artwork checks on or off. Disabled categories no longer appear in active counts; re-enable and scan to see refreshed findings. Saved choices remain in effect after upgrades.

Enable the Automatic Tagger and Watch new and changed files. A lightweight path and file signature check runs approximately every 60 seconds, after a previous scan/job finishes. It schedules an incremental scan when it detects new, modified, deleted or newly inaccessible files. It does not reopen every unchanged audio file for metadata. Scheduled scanning remains a separate option. Scan failure backoff prevents tight retry loops. Edits can wait for a stable import. Automatically applying safe fixes is a separate opt-in, and a preview never writes audio files.

## Safety

Bulk previews expire after 15 minutes and are tied to the admin session identity. Confirmed jobs run in the background with progress, cancellation between files, and a bounded error summary. File signatures are rechecked before applying changes. Existing byte-for-byte repair backups and undo remain available. Large batches can consume substantial /data space and defer while imports are active. One incremental refresh is coalesced after a sequence of repairs. No new container, mount, API key or environment option is needed.

Local automated tests use synthetic audio and simulated services. Actual TrueNAS deployment and upstream integrations remain unverified.
