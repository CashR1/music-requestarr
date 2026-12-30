# Upgrade to v0.13.3 from v0.13.2

1. Finish active jobs, back up /data and snapshot the music dataset. Keep existing music and Navidrome mounts.
2. Extract the ZIP over your Git checkout, include hidden .github files, commit and push, and create tag v0.13.3. Wait for Publish container to succeed.
3. Change only your container image to ghcr.io/cashr1/music-requestarr:0.13.3.
4. For reliable background synchronization, create a Navidrome admin API key in Players & API keys and set NAVIDROME_SCAN_API_KEY in the Requestarr container environment. Otherwise a valid Requestarr admin's Navidrome session is required.
5. Keep NAVIDROME_HISTORY_DB=/navidrome-data/navidrome.db and the existing read-only mount. If Navidrome maps its library at a path other than /music, set NAVIDROME_MUSIC_ROOT accordingly. Keep Navidrome album grouping as standard metadata and Scanner.PurgeMissing=never.
6. Automatic Tagger: enable Refresh Navidrome after repair, Synchronize Singles moves with Navidrome, and the existing Automatically unmonitor verified owned singles switch. Verify the Automation queue shows healthy scan status and follow any review items. No more direct SQLite edits.
7. Rescan and use Repair Singles completely where needed. The bulk job may finish with files staged; actual moves happen after the first scan. Allow the rotating ownership pass to reach existing artists. Genuine missing singles remain wanted. Old grayed entries are reported for review rather than automatically purged.

See [feature notes](FEATURES-v0.13.3.md).

---

# Upgrade to v0.13.2 from v0.13.1

1. Finish active jobs, back up /data and snapshot the music dataset. Keep space for full backups of quarantined duplicates.
2. Extract this ZIP into your Git checkout, including hidden .github files. Commit and push, and create tag v0.13.2. Wait for the Publish container workflow to succeed.
3. Change your existing image to:

       image: ghcr.io/cashr1/music-requestarr:0.13.2

   Keep all mounts, credentials, and the existing Navidrome configuration.
4. On an existing installation, the migration turns off the strict Lidarr queue requirement once and schedules a full index reconciliation, provided Automatic Tagger is enabled. Other settings remain unchanged. Check the Singles switches, automatic application and folder movement; enable them if you want automatic consolidation.
5. For manual repair, run a full scan and choose Library Fixes > Missed singles > Repair Singles completely. Use the automatic tagger diagnostics for reasons a file stays in review. Unknown releases are not force-moved.
6. See [feature notes](FEATURES-v0.13.2.md). Rebuild any older pending manual repair plans before applying them.

---

# Upgrade to v0.13.1 from v0.13.0

1. Finish active repair jobs. Back up /data, and snapshot your music dataset before bulk repairs. Check that /data has space for full quarantine backups.
2. Extract this ZIP over the Git checkout, including hidden .github files. Commit and push and create the v0.13.1 tag. Wait for the Publish container workflow to succeed.
3. Change only the existing container image to:

       image: ghcr.io/cashr1/music-requestarr:0.13.1

   Keep existing mounts, credentials and Navidrome configuration.
4. In Automatic Tagger > Singles, review the enabled-by-default collision resolution and repeat-download protection switches. The monitoring protection needs automatic tagging enabled. Restore unwanted monitoring changes in Wanted management.
5. Run a full preview scan and choose Library Fixes > Missed singles > Repair Singles completely. Inspect Repair history and System Activity. Unknown/unsafe audio stays in review; distinct audio remains in Singles under alternate filenames.
6. See [feature notes](FEATURES-v0.13.1.md). Draft repair plans made by the prior version need a new selection.

---

# Upgrade to v0.13.0 from v0.12.0

1. Finish active maintenance jobs and back up Requestarr's /data volume. A music dataset snapshot is recommended before bulk tag changes.
2. Extract this ZIP over the Git checkout, including hidden .github files. Commit and push, then create the v0.13.0 tag. Wait for the Publish container workflow to finish.
3. Update only your container image:

       image: ghcr.io/cashr1/music-requestarr:0.13.0

   Keep the current /data, /music and read-only Navidrome history mounts and all existing connection credentials.
4. Open Automatic Tagger. Choose the Library Fixes categories you want enabled and save configuration. Artist-prefixed Singles alias recognition is enabled by default; it is also configurable in Singles settings.
5. Run an incremental Preview scan. Go to Library Fixes > Missed singles; use By cause to inspect the alias findings and apply Repair Singles completely. Do not move review-only album evidence or collision findings without resolving them.
6. Read [feature notes](FEATURES-v0.13.0.md). Review repair history after any bulk job. Old unexecuted repair plans from a prior policy require a new selection. No Navidrome YAML or metadata grouping changes are necessary for this upgrade.

---

# Upgrade to v0.12.0 from v0.11.0

1. Finish active library repair jobs. Back up the existing Requestarr /data volume and, if available, snapshot the music dataset. Keep your existing mounts, credentials, UID/GID and environment.
2. Extract the repository ZIP over your existing Git checkout, including hidden .github files. Commit and push; create a new tag **v0.12.0**. Wait for Publish container to succeed before updating the existing TrueNAS app image to:

       image: ghcr.io/cashr1/music-requestarr:0.12.0

3. Preserve the Navidrome history read-only mount and environment from v0.10+. No Navidrome configuration changes or new music metadata keys are required.
4. Restart the app, verify the version, run one preview scan and confirm library milestone counts. In Automatic Tagger check the queue, existing toggles, genre enrichment wait and worker count. Three automatic workers are the maximum, and same-artist repairs are serialized. Start with two workers on HDD storage.
5. Under Administration > Automation rules, add exceptions only for artist or album folders you want handled differently. The default is to inherit the existing tagging rules. The system does not change Lidarr's paths or monitor settings as part of move reconciliation.
6. Visit My Music > Your listening to generate a period recap. Profile shows your achievement collections. Review your existing privacy preferences before publishing a recap in Community.

Existing databases migrate additively. Do not delete /data. Old unexecuted repair drafts require a fresh preview; the policy has changed. Review the [full feature notes](FEATURES-v0.12.0.md) before enabling automatic writes.

---

# Upgrade to v0.11.0 from v0.10.0

1. Finish active repair jobs and back up the Requestarr /data volume and music library. Keep the existing app name, volume, UID/GID, music mount, connection settings and Navidrome history mount. Stop other taggers writing to the same files.
2. Extract the repository ZIP over your existing checkout, including .github. Commit and push, then create the tag **v0.11.0**. Wait for Publish container to succeed before setting the existing TrueNAS image to:

       image: ghcr.io/cashr1/music-requestarr:0.11.0

3. Restart the app and run a preview scan. Review Missed singles. Choose Repair Singles completely for confirmed releases. Ambiguous releases stay review-only; do not force a move without checking the folder and metadata. Existing albums with incorrect Singles tags can be repaired when verified evidence establishes the proper release. Already moved tracks require matching audit provenance; otherwise review manually.
4. Check your Genre distribution and corrections. New unresolved genre removals retain the original combination in the Requestarr database. Correct a combination to teach the engine; previously cleared tags may not have this history.
5. Verify Administration > Connections and My Music > Your listening, then create a small mix playlist using your own Navidrome account. Review sharing settings under Profile. No new Navidrome grouping setting or custom music tag is required.
6. Enable automatic repair settings only after reviewing the scan. Empty source folders are removed when the configured cleanup permits it. Keep folders that contain remaining files. Do not delete your existing data volume.

See [FEATURES-v0.11.0.md](FEATURES-v0.11.0.md).

---

# Upgrade to v0.10.0 from v0.9.0

1. Finish active repair jobs and back up the existing Requestarr /data volume. Retain the existing application name, UID/GID, music mount, environment and connection settings.
2. Extract the new repository ZIP over the existing Git checkout, including .github. Commit and push, then create the tag **v0.10.0**. Wait for Publish container to pass. Set the existing TrueNAS app image to:

       image: ghcr.io/cashr1/music-requestarr:0.10.0

3. To import historical listening, mount the host directory where Navidrome stores navidrome.db (the same one Navidrome uses as /data) read-only to /navidrome-data. Add NAVIDROME_HISTORY_DB: /navidrome-data/navidrome.db under the existing environment block. Keep all other mounts. The expected directory must be readable to Requestarr, including SQLite WAL/SHM when present. Read the detailed instructions in FEATURES-v0.10.0.md.
4. Restart the existing app. Check Connections > Navidrome listening history, then My Music > Your listening. The worker syncs every three minutes. If the source lacks historical events, no past dates are invented. Sign out and back in if the existing Navidrome session has expired.
5. No changes to Navidrome album grouping, track numbering, existing tag policy, or music metadata are required. Empty folders remain automatic when the current cleanup and write settings permit it.

See [FEATURES-v0.10.0.md](FEATURES-v0.10.0.md).

---

# Upgrade to v0.9.0 from v0.8.0

1. Finish any active tagging and repair jobs. Keep the existing /data volume, mounts, environment and UID/GID. The new private listening tables are additive.
2. Extract the v0.9.0 repository archive over the existing repository, including hidden .github files. Commit and push. Create **v0.9.0** (three version components), wait for Publish container to succeed, then switch the TrueNAS image to:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.9.0
   ```

3. Reload the portal. If necessary, sign out and in again to reconnect the current Navidrome session. My Music consolidates the previous personal pages. Collection and Atlas work with your existing accessible library. Check a few albums first to initialize coverage; use the optional library-wide check in My Music > Your listening for broader completion statistics.
4. Check Connections > AudioMuse-AI sonic connections. The integration uses the existing Navidrome plugin; it does not install another analyzer. If Navidrome does not advertise sonicSimilarity, Atlas still displays genre relationships normally.
5. No Navidrome album grouping changes are required for this upgrade. Keep standard metadata grouping and your existing Automatic Tagger rules. Newly added listening tools never write music tags.

Full details: [FEATURES-v0.9.0.md](FEATURES-v0.9.0.md).

---

# Upgrade to v0.8.0 from v0.7.8

1. Finish active maintenance jobs. Save your existing TrueNAS configuration and persistent /data volume. Keep your installed application name, volume, UID/GID, music and Soularr mounts and connection settings.
2. Extract the v0.8.0 ZIP over your existing repository (preserve .git and include .github). Commit everything, push and publish tag v0.8.0. Wait for GitHub Actions to build the container. Then change only the image line in your existing TrueNAS YAML:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.8.0
   ```

3. Start the updated application. Existing settings and accounts are preserved. Open Automatic Tagger and verify the new switches. Split regular albums and its auto-fix are enabled by default, subject to your master write and repair switches. Removal of all regular-album IDs is OFF by default. Empty folder cleanup and sidecar archival default on. You may disable any of them; cleanups are still constrained to release folders and governed by write access, settling and import protection. A preview or full scan detects issues without writing. To repair older albums, select Split albums in Library Fixes and choose Remove conflicting album IDs, or use the configured Run automatic fixes action.
4. Leave the standard Navidrome grouping expression intact if you already migrated in v0.7.8. It uses the existing release ID first and standard artist/album/album-version fallback otherwise. Do not reintroduce Requestarr ID aliases. If you strip all regular release IDs, shared album titles for one artist can merge if album version is identical; pilot the behavior before a library-wide sweep. Navidrome and Lidarr reindexing and playback history behavior depend on the actual installation. See the previous upgrade instructions below.
5. Open Library Fixes > Empty folders to review historical empty folders. Verify any archived artwork under /data/v8-sidecars. No audio is deleted by the folder cleanup. Tagging and file moves retain the existing backup policy, and tag-only changes without backups cannot be undone.
6. Sign out and in if Navidrome-backed listening or Atlas needs a renewed session. Use Library dashboard after a successful scan to start tracking growth. Keep the old standalone Music Tagger disabled.

---

# Upgrade to v0.7.8 from v0.7.7

1. Finish or cancel existing repairs before upgrading. Extract this ZIP over the existing repository, preserving .git. Commit, push, create tag v0.7.8 and wait for CI/GHCR publishing. Keep the existing TrueNAS YAML, /data volume, /music mount, UID, ACL, API keys and write settings. Update only the image.

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.7.8
   ```

2. Stop the separate legacy Music Tagger if present. Pause other library writers, such as Lidarr rename/metadata operations and Soularr during the initial repair sweep. Requestarr cancels obsolete queued repair plans on its first maintenance startup. Existing history, connections, user data and library settings remain. The next scan rereads metadata with the new index schema, even for unchanged tracks. The upgrade does not automatically rewrite the entire existing collection.
3. In Automatic Tagger, enable library checks for Singles album title, folder placement and conflicting identity. Enable artist and album artist normalization plus redundant aliases, artist IDs and contributor fields. Enable or disable detection and automatic repair independently. Confirm backup policy and music write access. Preview scan first.
4. In Library Fixes > Missed singles, select a single artist with known standalone songs, such as Dogpark, then choose Repair Singles completely. Inspect the actual files and Job Queue. Confirm the existing track opens in the new Artist/Singles location and tags are exactly Album=Singles, Artist=the root folder, Album Artist=the root folder. There must be no Requestarr album ID or conflicting release album/group ID on those songs. Confirm a real multi-track album remains untouched. When satisfied, apply the same action to all matching artists.
5. In Library Fixes > Metadata, run Normalize artist. Run Remove retired Requestarr IDs for any remaining old tags (including those on normal albums). Inspect the issue breakdowns first if you want to retain contributors for a particular library. Routine fixes queue immediately without another confirmation. Tag-only and move repairs without a permanent backup cannot be undone from Requestarr.
6. Once the pilot and migration are complete, remove the stale custom tag alias and prefix from Navidrome. Back up the Navidrome database first. For your previous TOML configuration, change the existing lines to the standard grouping expression:

   ```toml
   PID.Album = 'musicbrainz_albumid|albumartistid,album,albumversion'
   ```

   Remove the line starting with Tags.requestarr_albumid.Aliases. Do not change other configuration or PID.Track. If you had set a per-library grouping override, choose the global setting or remove the old prefix there as well. Restart Navidrome and run a full scan. This exact standard fallback was verified on Navidrome 0.65.0 with mixed date and format singles. Release IDs remain on real albums, which prevents distinct albums of the same title from merging. Track identity, playlist and rating preservation cannot be guaranteed when the music server reindexes changed albums and paths. Check your pilot before proceeding.
7. In Automatic Tagger, view Singles folder moves and use Check Lidarr paths for each pilot artist. This is a read-only comparison, not a Lidarr import or retag. A moved file still recorded at the old release path can become missing in Lidarr. Review Lidarr's track records and rescan/reconcile them as appropriate before restarting acquisition. Lidarr tracks individual releases, so its original release-oriented layout can conflict with a consolidated Singles folder.
8. Verify Navidrome artist and album views, then enable the automatic tagger's new-file rules. You can keep manual or scheduled full scans independently disabled. No permanent backup is made under backup policy None, but a temporary verified copy is always used. Quarantine still requires a reversible original-file backup.

See [v0.7.8 features and limits](FEATURES-v0.7.8.md).

## Older release history (not current upgrade instructions)

The instructions below are historical only. Do not follow any older guidance about creating a private Requestarr album ID.

---

# Upgrade from v0.7.5 to v0.7.6

1. Extract the source ZIP over the repository, preserving .git. Commit, push and publish tag v0.7.6. Wait for CI and GHCR publishing.
2. Keep your existing TrueNAS YAML, /data volume, music mount, UID, ACL and credentials. Update only:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.7.6
   ```

3. Run an incremental preview scan after upgrading to refresh old metadata issue counts under the new artist-only ID policy. This reuses unchanged audio metadata. A full scan is optional if you want to detect newly recognized custom artist fields not recorded in the older index.
4. In Automatic Tagger, review Normalize Artist, the optional remembered genre combinations, and concurrent bulk workers (default 2, range 1–4). Apply high-confidence genre corrections or choose a replacement and Apply. Check Job Queue for progress.
5. In Library Fixes, use the Bulk repair action selector, then Apply to all matching artists (or Fix selected). Normalize Artist applies only to matching metadata findings and preserves release/recording IDs. For edits to any indexed file, including clean files, open Music Stack > Metadata Editor.
6. Test representative FLAC and MP3 edits on your actual TrueNAS dataset first. Existing no-backup tag-only policy and ACL-safe copy handling remain. This upgrade cannot restore identifiers removed by older releases without a backup.

Existing queued jobs are retained and can be cancelled from Job Queue; a job interrupted by a restart is still marked interrupted. New fast jobs use the worker setting. No database reset or mount/capability change is required.

---

# Upgrade from v0.7.4 to v0.7.5

1. Extract the source ZIP over your repository, preserving .git. Commit and push, create tag v0.7.5, and wait for CI and GHCR publishing.
2. Preserve the existing TrueNAS configuration, /data volume, music mount, keys, UID and ACL. Change only:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.7.5
   ```

3. Keep the existing write-enabled mount and MUSIC_LIBRARY_WRITE_ENABLED setting for repairs. The new copy routine handles chmod denial on a new temporary file without requiring root, granting extra capabilities, or stripping ACLs.
4. In Automatic Tagger, open permission diagnostics and test a representative affected file. This uses disposable files, not the original audio. Then repair one genre and one already-tagged single. Confirm their resulting paths/tags and read access by Navidrome/Lidarr before running bulk jobs.
5. Select previously failed v0.7.4 findings again using Library Fixes. New failed jobs store a retry selection. The retry preview skips changed or resolved files and must be confirmed.
6. Review the collapsible Live Automatic Tagger and errors sections under System Activity > System logs. File Explorer is in Music Stack.

No full scan or data migration reset is required. A fresh preview scan is optional. Existing tag backup choices remain unchanged. Physical moves and quarantine still require full backups. See FEATURES-v0.7.5.md for ACL and Singles limitations.

---

# Upgrade from v0.7.3 to v0.7.4

1. Extract the new source ZIP over your existing repository, keeping its .git folder. Commit and push, then create release tag v0.7.4. Wait for the GHCR publish workflow.
2. Keep your TrueNAS YAML, existing data volume, music mount, existing service keys and permissions. Update only:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.7.4
   ```

3. Open Automatic Tagger. Your previous indexed tags populate the new genre workspace. Run an incremental preview if your library changed. A full scan is not required.
4. Confirm the exact genre groups you want to repair or approve. Inspect System Activity > Job Queue for results. Existing no-backup or backup policy, write authorization, import protection and per-file safeguards remain in force.
5. New watcher events appear below the Automatic Tagger configuration. Older repair history is preserved. See FEATURES-v0.7.4.md.

---

# Upgrade from v0.7.2 to v0.7.3

1. Preserve your current /data volume. A TrueNAS dataset snapshot is recommended before mass tag edits, especially because tag-only backups default to none in this release.
2. Extract the ZIP over the existing GitHub Desktop repository, retaining .git. Commit and push. Publish release/tag `v0.7.3`; wait for the CI and GHCR publish workflows to finish.
3. Keep the existing TrueNAS YAML, volumes, environment, paths, ports and keys. Update only the image:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.7.3
   ```

   This is a source release, not a prepublished container. The database migration is additive.
4. Under Automatic Tagger, check Enable automatic tagger, Watch new and changed files, and Apply safe metadata rules automatically. Fresh writable installations default to safe automatic new-file tagging; previously saved enable/disable choices are preserved. Scheduled full scans default to off and are independent. Choose a repair time window if desired.
5. Set Backup policy for tag-only repairs. None is the new default; no undo is possible for these edits. The metadata option saves FLAC Vorbis comments; other formats use a full backup. Moves and duplicate quarantine always retain full backups. Existing backups are not deleted or converted.
6. Review the Library Fixes configuration matrix and Genre Manager. The shipped dictionary expands to 1,094 aliases, retaining custom mappings and approved genre choices. Turn on artist metadata and background enrichment if desired; optional Last.fm API key is entered under Settings → Connections. Run a preview scan to rebuild suggestions, then inspect grouped artist/album results.
7. To update existing files, select the relevant issue group and confirm Fix group, or run a manual automatic-fixes job. The automatic watcher focuses on new/changed files, not a mass rewrite of your existing library. Keep Lidarr import protection enabled and use one music tagger only.

See FEATURES-v0.7.3.md for detailed behavior and limitations.

---

# Upgrade from v0.7.1 to v0.7.2

1. Back up your existing Requestarr data volume and snapshot the music dataset. Stop the standalone tagger if it is still running.
2. Extract this source ZIP into your existing GitHub Desktop repository, preserving .git. Commit, push, and publish release tag `v0.7.2`. Wait for CI and GHCR publishing.
3. Keep all existing environment variables, volumes, ports and credentials. Update only the image line:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.7.2
   ```

   The ZIP contains source, not a published container image. Existing data and settings are retained by additive migration.
4. In Automatic Tagger, enable the tagger and Watch new and changed files, then save. Automatic writes remain separately configurable. Disable duplicate, low-quality, and missing artwork checks independently if desired. Run a preview scan.
5. In Library Fixes, select a category and use Yes, fix, No, dismiss, or Select all matching. Confirm the batch preview, especially single-file folders and backup space. Actual repairs still require permission to modify your music dataset, the :rw music mount, and MUSIC_LIBRARY_WRITE_ENABLED: 'true'.
6. Follow job progress and review repair history, failed items, and undo under Tagger Activity. See FEATURES-v0.7.2.md for exact behavior and limits.

---

# Upgrade from v0.7.0 to v0.7.1

1. Back up the existing Requestarr /data volume (including the repair-backups and artwork directories) and take a snapshot of the music dataset. Stop the standalone music tagger before turning on automatic edits.
2. Extract the source ZIP into the existing GitHub Desktop repository, preserving its .git directory. Commit, push, and publish release tag `v0.7.1`. Wait for CI and GHCR to build and publish the image.
3. Keep your existing TrueNAS compose service, named data volume, environment, port, and mounts. Change only the image tag to `ghcr.io/cashr1/music-requestarr:0.7.1`. Retain `MUSIC_LIBRARY_ROOT: /music`. Initial preview scans support `MUSIC_LIBRARY_WRITE_ENABLED: 'false'` and `/mnt/MediaTank/mediatank/music/library:/music:ro`. Your existing settings and keys are retained.
4. Your previously reported library mode `0700 root:root` denies the default container UID/GID 10001 access. In TrueNAS Datasets → Permissions, grant that UID read/traverse access to the root and descendants while preserving existing ACL entries. Check Settings → Connections → Check permissions, and run a preview scan. Writing flags do not fix read permissions. For actual edits, grant modify access, enable the write environment flag and change the mount to `:rw`. Enable automatic apply in Automatic Tagger only after checking the preview and backups.
5. Configure service URL/key updates under Settings → Connections. For Wanted automation mount the actual Soularr data folder read-only at `/soularr-data`, set `SOULARR_DATA_DIR: /soularr-data`, and run Preview automatic pauses. Enable automatic album pauses and cooldown retries only if desired.
6. Run a full preview scan. Inspect progress and any skipped paths. Partial scans keep existing records for inaccessible paths and do not auto-write.

## Restoring a database backup
Use a trusted offline copy of the saved SQLite backup. It includes secrets and private account records. Stop Requestarr completely (and prevent restart) before restoring. Preserve the current /data volume with a snapshot/copy. In the stopped volume replace `requests.sqlite3` using the chosen backup; remove stale `requests.sqlite3-wal` and `requests.sqlite3-shm` from the stopped instance after the snapshot. Keep ownership UID/GID 10001 and mode 0600. Restore the corresponding music dataset and /data repair-backups/artwork files if required. Start Requestarr and verify settings, users, and preview scans before re-enabling writes. A database backup does not restore the audio files. For only automation/genre choices, use the non-secret configuration JSON restore in Automatic Tagger; it disables automatic mutations.

---

Historical installation instructions:

# Upgrade from v0.6.1 to v0.7.0

1. Snapshot the existing Requestarr data volume and music dataset. Keep the same app name, port, existing data volume and environment variables. This release creates additive database tables.
2. Stop/disable the standalone music-tagger container before enabling the native engine. Do not remove its data until the replacement has been verified. The old tagger log mount and TAGGER_LOG_PATH are no longer needed.
3. Extract this source ZIP into your existing GitHub Desktop repository (preserve .git). Commit and push. Publish the release tag `v0.7.0`. Wait until CI and GHCR publishing complete.
4. Change only the image in the existing TrueNAS Custom App YAML:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.7.0
   ```

   The supplied ZIP is source, not a published container image. Keep lidarr, soularr, slskd, and Navidrome configuration. Keep the same existing persistent /data volume. For initial verification, mount your music dataset read-only:

   ```yaml
   environment:
     MUSIC_LIBRARY_ROOT: /music
     MUSIC_LIBRARY_WRITE_ENABLED: "false"
   volumes:
     - /mnt/YOUR_POOL/YOUR_MUSIC_DATASET:/music:ro
   ```

   Merge those entries into the existing YAML, do not replace the whole environment or volumes block. Replace the placeholder path with your actual dataset. Existing V0.6.1 /music and Soularr read-only mounts can stay unchanged. Optional `FANART_API_KEY` enables Fanart.tv; other sources do not need that key.
5. Log in as admin. In Automatic Tagger review the switches, approved genre list and mappings; save. Run Preview scan and review results under Library Fixes, especially one-track folders and uncertain genres. Open Artwork Manager and refresh missing local artists. This queues lookups; it may take a while for a large library.
6. When satisfied and only after you have verified backups, stop all other taggers and change the existing /music mount to :rw and MUSIC_LIBRARY_WRITE_ENABLED to "true". Ensure UID/GID 10001 has narrowly scoped dataset permissions. Start with a single manual repair; check Navidrome and Lidarr records. Undo if necessary. Never enable multiple overlapping taggers.
7. Enable Automatic Tagger for scheduled scanning if desired. Automatic repair and auto-singles consolidation are independent opt-ins. Leave import protection enabled. File edits and metadata backups consume storage. A valid admin Navidrome session permits automatic rescan; use the dashboard rescan button if needed.
8. Community aggregate participation defaults on for users without saved settings; explicit opt-outs remain. Users can opt out through Profile. Detailed taste sharing remains off by default. Only admin can see and access management endpoints.
9. For rollback, use the prior image without deleting /data. Rolling back application code does not reverse changes to music files or Lidarr monitoring. Undo using v0.7 before downgrading, or restore verified snapshots. Retain /data/v7-repair-backups and the database together. Do not expose these private backups.

See FEATURES-v0.7.md for exact functionality and limits.

---

# Upgrade from v0.6.0 to v0.6.1

This is a UI/artwork/search hotfix. No new mounts, services, keys or database migration are required.

1. Back up your existing Music Requestarr data volume. Extract this ZIP over your GitHub Desktop source repository, preserving .git. Commit/push and publish release tag `v0.6.1`. Wait for the image build to finish.
2. Update only the image line in your existing TrueNAS application YAML:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.6.1
   ```

   Keep all existing mounts and environment variables. The archive contains source, not a published image.
3. Reload the portal. New versioned JavaScript/CSS URLs prevent stale assets; if you still see an old version, verify /healthz says 0.6.1 and hard-refresh. Sign in again if your Navidrome token has expired.
4. In Profile check that image style is Real images. Existing provider switches are preserved in Settings. Album-cover fallbacks require MusicBrainz + Cover Art Archive enabled; local Navidrome fallback needs Navidrome enabled. Earlier expired/negative metadata entries will refresh through the existing queue; opening a profile prioritizes it. Some artists will still use their abstract artwork.
5. No global tag or music rewrites occur in this hotfix. Existing Music Stack functionality and file repair opt-in are unchanged.

---

# Upgrade from v0.5.0 to v0.6.0

1. Back up the **existing** Music Requestarr persistent volume and your music dataset (TrueNAS snapshot is recommended). Existing accounts, credentials, request history, preferences and achievements are preserved by additive database tables. Keep the old app name, port and named volume.
2. Extract this archive into your existing GitHub Desktop repository (preserve its .git folder). Commit and push. Verify the Test workflow succeeds and publish tag/release `v0.6.0`. Wait for the Publish container workflow and verify the image exists before redeploying.
3. Edit the existing TrueNAS Custom App YAML. Change the image to:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.6.0
   ```

   Keep all your current configuration, secrets and volume names. The image is not published by this source archive; GHCR publishing occurs when your repository workflow finishes.
4. For new dashboards, add these environment settings to your existing environment block:

   ```yaml
   MUSIC_LIBRARY_ROOT: /music
   MUSIC_LIBRARY_WRITE_ENABLED: "false"
   SOULARR_DATA_DIR: /soularr-data
   TAGGER_LOG_PATH: /tagger-data/tagger.log
   ```

   Append optional bind mounts to the existing service volumes list, replacing the examples with your actual dataset paths (inspect TrueNAS Apps settings or container mounts through the web shell):

   ```yaml
   - /mnt/YOUR_POOL/YOUR_MUSIC_DATASET:/music:ro
   - /mnt/YOUR_POOL/YOUR_SOULARR_DATA:/soularr-data:ro
   - /mnt/YOUR_POOL/YOUR_TAGGER_LOG_DIRECTORY:/tagger-data:ro
   ```

   The music mount must expose Artist/Album/Track folders directly under /music. Soularr data should contain search_attempts.json and (where supported) failed_imports.json and soularr.log. The Music Tagger mount is optional; set TAGGER_LOG_PATH to the actual mounted log filename. Mount these read-only, not the Docker socket. The app container runs as UID/GID 10001 and needs read access; review dataset ACLs rather than granting broad write permission. A private VPN_HEALTH_URL can optionally be configured in the environment. Set TZ to the same timezone as Soularr for accurate cooldown display.
5. Redeploy and sign in again. Open Music Stack, Wanted management, Music Tagger / Singles and Automation rules. First run a read-only scan. Review matches. For each artist pause, verify the intended artist and the saved snapshot. Note that artist None also disables future monitoring. Restore through the dashboard before re-requesting that artist.
6. For **explicit** single repairs, only after making and verifying your dataset backup, change the music bind mount from :ro to :rw and set MUSIC_LIBRARY_WRITE_ENABLED to "true". Ensure the container UID has necessary dataset permissions. Redeploy; open a candidate and preview. Pause Music Tagger and other processes that might modify files, and make sure the Lidarr queue is empty. Confirm one repair, check Navidrome tags and Lidarr's record before more repairs. Physical moves are optional and leave sidecars/original directories untouched. Original backups stay under /data/v6-repair-backups and consume storage. Undo is available while the repaired file is unchanged. Put the mount back in read-only mode when not needed.
7. Set automatic unmonitoring only if desired: it is off by default, uses real failed-attempt evidence and never automatically disables a whole artist. The actual Soularr retry interval remains managed through Soularr config. Daily scan is off by default, daily snapshots on.
8. If the new portal fails, redeploy v0.5.0 without deleting the data volume. **Rolling back the app does not undo any Lidarr monitoring changes or filesystem repairs.** Restore those through v0.6 before downgrading or use your verified dataset/database backups. Keep v0.6 repair backups private.

The optional mounts are not required for the standard request portal. UI, API and log coverage varies by service version. See FEATURES-v0.6.md for exact scope and safeguards.

---

## Older upgrade reference

# Upgrade from v0.4.0 to v0.5.0

1. Keep your current TrueNAS app, name, port and named volume. Do not uninstall the old app or delete the volume.
2. Back up the persistent volume before changing the image. For example, while the old app is running, use the SQLite online backup API through the web shell:

   ```sh
   sudo docker exec music-requestarr python -c 'import sqlite3; s=sqlite3.connect("/data/requests.sqlite3"); d=sqlite3.connect("/data/pre-v050-backup.sqlite3"); s.backup(d); d.close(); s.close()'
   sudo docker cp music-requestarr:/data/pre-v050-backup.sqlite3 "$HOME/music-requestarr-pre-v050.sqlite3"
   sudo chmod 600 "$HOME/music-requestarr-pre-v050.sqlite3"
   ```

   The backup contains service API keys and may contain private listening snapshot data. Keep it private, preferably on another protected storage device. Do not commit it to GitHub.
3. Merge the source archive contents into your existing GitHub Desktop repository, preserving `.git`. Commit and push, confirm the Test workflow succeeds, then publish tag `v0.5.0` targeting main. The tag-triggered Publish container workflow publishes `0.5.0` and `latest` if successful. Confirm the GHCR package remains public.
4. Verify `sudo docker pull ghcr.io/cashr1/music-requestarr:0.5.0` succeeds before editing the existing app. Edit your existing TrueNAS Custom App YAML, changing only the image line:

   ```yaml
   image: ghcr.io/cashr1/music-requestarr:0.5.0
   ```

5. Redeploy. Check `/healthz` for version `0.5.0`, log in again (required to populate the in-memory Navidrome library token), and verify existing requests and settings. Check Administration, search, artist detail, Calendar, Activity, Community, Profile and a new authorized request. Verify existing artwork assignments and settings. Configure your public Navidrome URL and developer credit in Settings > Appearance & branding.
6. In Settings > Discovery and slskd, optionally set the private slskd Web UI URL and a read-only API key. Public ListenBrainz/MusicBrainz discovery is on by default and can be disabled. Test Explore, a bulk selection, the request timeline, Collection and its artwork gallery, Activity, Library health, Profile and Community. Growth snapshots now run in the background. Visit Settings > Artist metadata and station defaults to test the providers and configure images, announcements and backups. Browse artists and allow the background queue some time to populate. The first visit can show abstract artwork. In Profile, choose an image style, profile-sharing options and personal homepage sections. New notifications appear in Inbox. Existing credentials and volume do not need changes. Each user can sync personal listening snapshots and opt into the separate competition; meaningful observed play increases require two comparable snapshots on different days in the same period.
7. If the upgrade fails, change the image tag back to `0.4.0` and redeploy while preserving the same volume. The new tables and triggers are additive; v0.4 ignores the new tables. If restoring a database backup is necessary, stop the app first and restore the backup with proper ownership and permissions, removing stale WAL/SHM files only after all database processes have stopped. Restoring the old backup loses requests made since the backup.

Do not expose an unconfigured setup screen publicly. Use secure cookies with HTTPS. PWA installation is supported on eligible HTTPS browsers; the application requires network access. Live upstream and container integration are not yet verified for this alpha.
