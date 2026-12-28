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
