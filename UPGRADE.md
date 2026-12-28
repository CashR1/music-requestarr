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
