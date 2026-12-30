# Music Requestarr 0.8.0

## Metadata and library integrity

The library index now includes regular-release identity fields. With Split albums detection enabled, files in the same root artist/release folder (including disc subfolders) that have the same album title but conflicting release or release-group IDs generate a finding. Selecting a finding expands to the other affected tracks in that folder. It removes actual existing album/release identifiers, including MusicBrainz release/group IDs; it never adds an identifier or removes recording/track IDs, dates, track/disc numbers or embedded artwork. A single valid, consistent album ID remains unless the administrator enables Strip all regular album release IDs. Different release folders and conflicting album titles are not automatically combined. All rules have independent detection/automatic-fix controls. A new import can trigger removal of conflicting IDs from older tracks in its release folder.

Singles continue to use ordinary Artist, Album Artist and Album=Singles, with confirmed standalone files optionally moved into the artist's Singles directory. No Requestarr-specific tag is written. Previously introduced Requestarr IDs remain detectable by the metadata cleanup. Normalization still uses the first folder for Artist and Album Artist and removes enabled redundant artist fields, artist IDs and contributor credits. Ambiguous genres follow the existing approved-genre rules, including clearing unresolved tags if configured. The full metadata editor remains in Music Stack.

### Empty folders

A completed Singles move can remove an empty source release folder immediately when auto cleanup is enabled. A scan discovers older empty release folders; a manual job can clean selected or all matching folders. Scheduled incremental maintenance checks when automatic writes are enabled. The library root, artist folders, Singles folders, symlinks and folders with unknown files or subdirectories are protected. Recognized cover images left by a recorded successful move may be copied, verified and archived in /data/v8-sidecars before the original sidecar is removed. Other sidecars remain untouched. Cleanup never recursively deletes a folder or removes audio. A verified audio move remains complete even if source-folder cleanup has to be deferred. A folder needs to settle before a separate cleanup job; active or unavailable Lidarr import queues defer cleanup when import protection is enabled. Turn off archive cleanup if you prefer to preserve cover-only source folders.

## Listening and discovery

- Music Atlas: real Navidrome genre, artist, album and track nodes. Drill down and navigate back; filter and page nodes, with a list alternative to the visual map. Related artists come from Navidrome agents when configured. The graph represents catalog membership, not acoustic distance.
- New artist recommendations use frequent-album genre tags and, when MusicBrainz IDs are available, ListenBrainz related artists. Filter by genre, country and decade; dismiss, save or open recommendations. Excludes artists already present in the accessible Navidrome library or Lidarr catalog and previously requested/dismissed artists. A private history provides restore controls. The decade filter represents artist formation/birth period, not a release date. Providers receive public artist IDs or genre query terms, not user names or listening counts.
- Listening dashboard: XP and level, sampled genre distribution and artists, recently/frequently played albums, rediscovery (frequent albums not in recent sample), and monthly recap of stored snapshots. This is not a full track-by-track scrobble history, exact listening time, or lifetime play count. A fresh session is needed after a server restart.
- Community: public showcases and achievements, opt-in genre compatibility, recent request activity, weekly and quarterly challenges, private preferences, and the existing clubs, voting and seasonal competition tools. Community participation and showcases are enabled by default for new accounts; existing opt-outs remain. Taste sharing remains optional.
- Fixed Discover page with search, recommendations and shortcuts. Existing personal image and discovery preferences remain available. User dashboard-layout editing is removed.

## Administration

- Library dashboard: daily library snapshots, current songs, artist/release folder counts, file sizes, genre and issue trends, completed repair counts, and changes. History starts in this version; the first successful scan provides the baseline. Only clean scans record snapshots. Prior data remains intact.
- Search indexed paths, metadata and issues separately from general artist search, with a link into the file editor.
- Service comparison: compare artist names and indexed file counts with Lidarr track-file counts and the presence/album counts returned by Navidrome. This is read-only and name-based; Navidrome album counts are not track counts. The existing moved-file tool supplies exact Lidarr path checks.
- Live active maintenance indicator and existing detailed job queue, logs, tagger activity, permissions and connection tools.
- Responsive layout with refined Discover, artist, Atlas, listening, community and administration surfaces.

## Validation and limitations

The automated tests use temporary databases, synthetic silent audio files and simulated service endpoints. They confirm real tag changes, grouping cleanup, folder protection, permission separation and user-scoped results. External services and the production library require a local pilot. The local Chromium launcher is present but the real browser executable is unavailable in the build environment; JavaScript syntax is checked, not a full browser rendering test.
