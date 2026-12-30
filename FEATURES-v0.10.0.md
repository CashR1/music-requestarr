# Music Requestarr 0.10.0

## Personal music

My Music contains four sections: Overview, Collection, Your listening, and Mixes. Watchlist, Calendar, and Album Journal no longer have their own views. Older saved data and private reviews remain in the database. No new navigation entries were added.

* The overview and listening pages show actual recorded plays, distinct heard tracks, album and artist completion, a year of activity, proportional genre DNA, top tracks/artists/albums, listening eras, and milestone badges.
* Daily, weekly, monthly, and yearly Wrapped views accept any date within the desired period. Empty time periods are explicit; the recap is generated on demand, with estimated listening time calculated from track length rather than real playback duration.
* Daily mixes use genres weighted by reported lifetime play counts and select accessible songs from Navidrome. Favorite-artist and rediscovery mixes appear when eligible data exists. Generate a custom mix by genre and/or exact artist name, and save it to your Navidrome account. No music is downloaded or retagged by these tools.
* Discover retains artist search, bios, real artwork and previously supported licensed image fallbacks. Challenges and new-artist recommendations use imported scrobbles and historical genre/artist taste when available.

## Historical listening setup

On TrueNAS, locate the existing Navidrome app data directory, the host location that Navidrome mounts as /data and which contains navidrome.db. Do not use the music library directory. Add its entire directory to Requestarr's existing YAML as a read-only mount, retaining every existing mount and environment setting:

    environment:
      NAVIDROME_HISTORY_DB: /navidrome-data/navidrome.db
    volumes:
      - /mnt/YOUR_POOL/YOUR_NAVIDROME_DATA:/navidrome-data:ro

These are additions to the corresponding existing blocks, not replacement blocks. Supply the actual host path, and grant Requestarr's existing user read/traverse access to the database directory, SQLite database, and any WAL/SHM files. Never grant write access to Navidrome's database. Mount the same server's data directory as the configured Navidrome URL. SQLite uses a read-only connection with query-only mode; it does not use an immutable view of a running SQLite WAL. A correctly created consistent read-only SQLite backup can be mounted instead if the live database cannot be opened read-only. Do not copy a live .db file without its matching WAL; use SQLite's backup mechanism.

On startup and every three minutes Requestarr imports retained native scrobbles for enabled users, matched by exact Navidrome username and source user ID. An incremental scrobble ID cursor prevents repeat imports. Positive lifetime annotation counts can fill completion totals beyond retained event history. Event recaps never infer dates from lifetime totals. Old Requestarr observations remain a fallback only when there is no imported source for that account; they are not added on top of historical events. The importer retains previously imported events when the source is temporarily unavailable. Imported data is private and stored within the existing Requestarr data volume. Actual date coverage depends on Navidrome's retained history and prior configuration; there is no way to recover dates that were never recorded.

Check Connections > Navidrome listening history for status and the number of matched accounts. Within My Music the source status indicates whether import succeeded, a source is unavailable, or the older fallback is in use. New users are included on the next background sync after their Requestarr account exists. This uses the database schema of recent Navidrome releases (scrobbles, user, media_file and optional annotation). Test on your own installation before relying on historical counts.

## Atlas and interface

The Atlas uses a stable worker-calculated layout, progressive genre-cloud, artist, album and song circles, visible cloud culling, zoom/pan, search, on-demand track detail and reduced-motion settings. It is canvas-based, not a GPU renderer. Genre edges indicate tag relationships, not acoustic distance; sonic edges require the compatible plugin. The catalog still loads in bounded API pages in the background, with a loading status, but no manual node-page switching.

The interface uses shared card, surface, motion and layout styles with distinct Discover, Mixes, Community and Profile accents. Daily mixes use artwork mosaics, community profiles support display name, biography, favorite artist, avatar and banner. Uploaded JPEG, PNG and WebP images are limited to 2 MB and decoded/re-encoded as WebP. They are served only to authenticated permitted users. Profile showcasing, taste comparison and Community Wrapped sharing have explicit privacy controls. Compatibility requires both users to opt in. Community Wrapped is off by default. Existing community requests, clubs, votes, leaderboard and recommendation controls remain available.

## Administrative maintenance

The separate admin library search and service comparison tabs are removed. The metadata editor and file search within existing library tools remain. Empty folders are a compact issue filter in Library Fixes with automatic cleanup on by default, provided tagging/writes/cleanup are enabled. Empty folders and verified leftover artwork use the existing safe cleanup implementation. The obsolete Singles migration instructions are removed from Automatic Tagger; standard grouping and repair rules are unchanged.

Repair jobs try independent filesystem copy-on-write cloning (Linux FICLONE) for temporary copies and use the original safe streaming copy when unsupported. Cloning is not a hardlink; modifying the temporary file does not modify the source. All original permission, import, signature, metadata verification, backup and atomic-publication controls are preserved. Live progress remains in memory between durable initial and final records, reducing unnecessary SQLite writes. Select Eco, Balanced or Fast repair workers. Concurrent file writes are capped at three to preserve the existing consecutive permission-error circuit breaker. Actual throughput depends on your filesystem, NAS disk latency and Lidarr queue checks; no universal speedup is guaranteed.
