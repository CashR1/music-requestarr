# v0.13.1: Singles reimports and occupied destinations

When a confirmed single has an existing same-name file in Artist/Singles, Requestarr checks both files without overwriting either. The comparison uses FFmpeg to hash the entire decoded PCM stream with the same sample rate and channel count. It does not assume equal filenames, durations or encoded file sizes mean equal audio.

* Identical audio: keep the existing Singles track, verify a full restorable quarantine backup of the redundant imported source, then remove the redundant source from the music library.
* Different decoded audio: retain both recordings, with a stable alternate filename for the imported copy. A repeated import of that exact alternate is quarantined instead of creating another copy.
* Unverifiable audio or unexpected destination tags: leave both files in place and report a review/retry reason. Safe independent genre corrections can still run.
* Normal Singles tagging and empty-folder cleanup apply after a successful consolidation. Unknown sidecar files or unsafe paths still prevent folder removal. No custom music metadata ID is written; no track numbering changes are required.
* The Singles collision policy works independently of the general duplicate detection category. Disable it in Automatic Tagger > Singles if you prefer manual review.

## Lidarr repeat-download protection

Physical moves can make Lidarr regard monitored releases as missing. Requestarr now checks previously verified Singles moves, including recorded release-group evidence, against the current Lidarr catalog. It changes monitoring only for a confirmed single release whose exact release group, artist folder, verified destination files, track count and track titles agree. It does not change monitoring for entire artists, normal albums, EPs, partial releases, unknown IDs or ambiguous evidence. Current import/request protection remains active. Existing reconciled track locations and signatures are checked before the monitoring change.

This is an automatic protection step, not a modification of Lidarr's database or download paths. It runs with Automatic Tagger enabled and auto-apply enabled. When Requestarr unmonitors a release, it records the original monitoring state in Wanted management so you can restore it. Restoring through Wanted management also opts that release out of future automatic pauses. Disable the protection setting to stop new automatic changes; this does not undo earlier monitoring changes. If no usable release identity remains in old repair records, Requestarr leaves monitoring alone.

The upgrade makes old destination-exists auto-retries eligible again. Repair history and System Activity identify quarantined copies, alternates, and monitoring protection events. Quarantine stores full source backups in the existing /data repair-backups directory, even when ordinary metadata backups are disabled. Free space is checked before removing a source.
