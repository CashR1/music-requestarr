# v0.13.3

- Persist and batch Singles relocation across two confirmed Navidrome scans.
- Verify source and destination paths with the read-only history database when available; report unresolved ghosts rather than deleting history.
- Use a persistent optional Navidrome admin API key.
- Reconcile already-consolidated singles against scoped Lidarr release and track catalogs, with reversible individual unmonitoring.
- Show staged operations separately from completed moves.

# v0.13.2

- Recover already indexed Singles even when signatures are unchanged and previously lost findings are absent.
- Recognize corroborated one-file release folders with no release type, while protecting known albums, EPs, nested releases, multi-track tags and conflicting catalog evidence.
- Preserve pending repair retries across metadata-only changes; refresh findings after partial repairs.
- Switch existing installations to filesystem-first settlement and verification once on upgrade. Strict Lidarr queue protection remains optional.
- Scope release lookups and repeat-download monitoring to exact Lidarr artists; explain blocked or uncertain decisions.
- Verify source inode, metadata-change time, size and modification time around repair and collision operations.

# v0.13.1

- Resolve confirmed Singles destination collisions by comparing decoded audio, retaining distinct versions and quarantining identical reimports with verified backups.
- Preserve exact release evidence in repair history and protect complete, verified consolidated single releases from Lidarr reacquisition without changing artist or album monitoring.
- Retry prior destination conflicts and retain unrelated genre corrections when a move cannot safely complete.

# v0.13.0

- Category-level issue switches, canonical Singles folder alias support and protected album handling.
- Priority for new imports, repair history, recently imported release summaries and verified exact genre learning.
- Quick artist/cause grouping, cause-scoped actions, specific reasons and live issue counters.
- Time machine, taste evolution, personal records, additional listening mixes and pinned achievement collections.
- Shared listening taste and smoother maintenance UI with global progress.

# v0.12.0

- Scope Lidarr import protection to identified artist folders and independent release-group IDs. Unknown queue scopes defer rather than guess.
- Target incremental scans by affected artists; schedule automatic retries with backoff and run up to three independent artist writes concurrently.
- Allow exact artist and release folder exceptions. Add genre enrichment grace period and re-evaluate remembered combinations when evidence or mappings change.
- Read-only reconciliation of recorded file moves against Lidarr trackfile paths, with live repair and defer status in Automatic Tagger.
- Extend daily, weekly, monthly and yearly Wrapped with 13 slides, period comparisons, timestamped listening rhythms, completion, discoveries, PNG summary and shareable aggregate stories.
- Introduce 15 progressive mineral achievement collections, preserve existing XP and earned badges, and improve library milestone counts using completed filesystem scans.
- Compact repair menu labels with hover/focus descriptions; responsive, animated achievement and story layouts.

# v0.11.0

- Release-aware Singles detection and correction, protection for incomplete albums and EPs, consistent multi-track single handling, audited restoration where possible.
- Remember unresolved genre combinations after clearing tags and expose them for correction and learning.
- Discover search and direct artist requests; improved recommendation filtering and artist genres.
- My Music Atlas, consolidated admin navigation, category-based automatic tagging settings and contextual repair explanations.
- Navidrome playlist creation/update, listening-story presentation, persistent levels and listening achievements, sharing preferences.
- macOS/iOS-inspired panels, system typography, animation and improved responsive layouts.

# v0.10.0

- Read-only historical Navidrome scrobble imports with incremental cursor, private lifetime totals and honest date coverage.
- Consolidated My Music: Overview, Collection, Your listening, Mixes. Generate daily, weekly, monthly and yearly Wrapped recaps.
- Genre-weighted daily mixes, favorite-artist and rediscovery playlists, custom generation, artist listening milestones, Music DNA and listening eras.
- Worker-calculated Atlas with progressively expanded bubbles, visible-node culling and smoother transitions.
- Profile customization (avatar, banner, display name and bio), redesigned achievements, private taste compatibility and opt-in Community Wrapped.
- Empty folders consolidated into Library Fixes, redundant admin navigation removed, retired migration info removed.
- Copy-on-write independent temporary copies where supported; streamed fallback, fewer intermediate database writes, and guarded worker profiles.

# v0.9.0

- Continuous pan/zoom atlas with actual genre, artist, album and song nodes, searchable and accessible via a side inspector. Measured sonic links from compatible Navidrome AudioMuse plugins.
- Consolidated My Music with collection, watchlist, calendar, explore, listening and private journal.
- Distinct-track and album completion, private heatmaps and observed play-count recaps, taste evolution, daily mixes and weekly new-artist discovery.
- Personalized listening goals, shared opt-in challenges, private friend recommendations and improved taste comparison.
- Artist descriptions in search and verified licensed Wikipedia lead-image fallback, improved proportional genre visualization, and smooth accessible transitions.
- No new music tags or changes to library maintenance policies.

# v0.8.0

- Native Music Atlas and new-artist discovery from accessible Navidrome listening samples.
- Private listening summaries and monthly recaps; updated community, showcases and rotating weekly/seasonal challenges.
- Detect conflicting existing regular album release and group IDs by physical folder; preserve valid IDs unless the administrator enables removal of all regular album IDs.
- Guarded empty release folder cleanup after Singles moves; verified archival of recognized leftover cover art.
- Daily library snapshots, change history, admin metadata search, service comparison and live job indicator.
- Fixed Discover layout, responsive views and clearer navigation. No custom audio metadata tags.

# v0.7.8

- Retire custom Requestarr album ID writes; detect and remove existing IDs and conflicting album/release identity fields on confirmed singles.
- Normalize artist and album artist to the exact root artist folder, removing enabled artist aliases, artist IDs and contributor credits across FLAC, MP3, M4A and supported Ogg/Opus tags.
- Separate contributor detection and automatic repair switches. Preserve canonical artist fields and recording identity.
- Move confirmed one-file releases into Artist/Singles without overwriting files, renumbering tracks or touching protected incomplete albums. Preserve existing embedded art and embed a valid sidecar release cover before a move when necessary.
- Consistent scoped bulk and group actions, selectable groups, CSV export, one-click routine repairs and actual move counts.
- Read-only Lidarr path comparison for moved files, forced index refresh and obsolete queued repair cancellation on upgrade.
- Test standard Singles grouping using Navidrome 0.65.0 without custom tags.

# v0.7.7

- Detect and repair split Singles identities independently of album tags and physical folders; preserve original release identifiers, recording identifiers, dates and track/disc numbers.
- Add stable private grouping tags and a one-time Navidrome configuration example, with automatic physical moves independently disabled by default.
- Resolve difficult genres using strong album/artist baselines and optionally clear unresolved invalid tags. Add a per-track Resolve or clear all bulk action and show cleared files under Missing genres.
- Separate individual metadata issue and automatic repair switches; default missing title detection off. Retain normalized canonical artist and album artist while removing enabled artist-specific aliases and IDs.
- One-time read-only metadata index refresh adds release type and grouping evidence; protect likely incomplete albums/EPs and handle prior folder-only dismissals.
- Add real-file regression coverage for FLAC, MP3, M4A, existing Singles, new imports, genre clearing/reassignment and metadata switches.

# v0.7.6

- One-click manual genre corrections; batch high-confidence/all suggested corrections across matching pages, with compact queue summaries.
- Recognize a single approved genre in a mixed tag, prefer exact learned combinations, and show review suggestions for album/artist evidence or a more specific compatible genre.
- Optionally remember confirmed normalized genre combinations; forget them from Genre Manager.
- Contextual bulk actions for the entire filtered library, selected artists, albums, or songs. Normalize Artist combines the two canonical artist fields, redundant artist fields and artist-specific IDs; preserve other MusicBrainz identifiers.
- Dedicated Music Stack Metadata Editor: search, sort, select across pages, edit/clear supported common tags and selected existing custom text tags; observe raw metadata without rewriting unrelated fields.
- Configurable 1–4 concurrent workers for new bulk repair jobs, safe pause/resume/cancel/retry, progress/rate/ETA, initial import preflight caching with fresh checks before publish, one deferred incremental refresh per queue drain.
- Allow consecutive repairs of a verified unchanged Requestarr replacement without the new-import settling delay.
- Preserve prior ACL-safe temporary file publication, write permissions, existing data, backup settings and manual locks for automatic repairs.

# v0.7.5

- Handle a restricted chmod on newly created repair files without dropping capabilities, changing the dataset ACL, or silently ignoring real write/rename failures.
- Check actual temporary-file write and replacement access; record permission differences and repair stages.
- Stop a bulk repair after three consecutive permission failures; preview and retry unresolved unchanged files, without repeating completed repairs.
- Show group-level issue counts and exact current genre values, contextual repair actions, approved-genre choices, selection, and inline issue details.
- Separate moving already-tagged Singles, changing the Singles album tag only, and both operations; recheck singleton folders and destination conflicts.
- Move File Explorer into Music Stack; collapse log sections and embed active repair details and recent tag changes.
- Keep existing user roles, configuration, data volume, write guard and backup policies.

# v0.7.4

- Count complete genre values per track, with disjoint approved, mapped, unknown, multiple and missing groups.
- Confirm genre repairs directly from Automatic Tagger and optionally add a new approved genre. Queue immutable file plans and preserve existing import protection and backup settings.
- Verify the entire written genre value and refresh the index after verified writes.
- Embed live new-file, changed-file, scan, repair and deferred events alongside existing repair history.
- Consolidate Music Stack and System Activity sections into tabbed workspaces; preserve administrator authorization.
- Fix the Settings connection-editor shortcut and maintain mobile compatibility.

# v0.7.3

- 1,094 curated genre aliases in the existing approved vocabulary, normalized spelling, exact matching, local album/artist consensus, cached exact-identity external enrichment, user-defined mapping learning and unmapped-genre reports.
- Separate incorrect, missing and inconsistent genre categories; configurable detection and automatic-fix matrix.
- Artist → album → song drilldown, group-scoped issue selection, complete indexed artist/album metadata editing, and themed confirmations.
- No permanent backup by default for tag-only repairs; optional FLAC comment backup or entire-file backup. Moves/quarantine retain full backups. No-backup edits have no undo.
- Default new-file detection, incremental metadata/index updates, independent optional scheduled full scans, automatic repair window, and pending new-file retries.
- Genre distribution, health score, tagging statistics, and masked optional Last.fm API key.
- Existing data, users, configuration and saved custom mappings preserved. Additive database migration.

# v0.7.2

- Inline Yes, fix / No, dismiss controls with current and proposed tags and explicit single-file move destinations.
- Select all matching issues across pages, with exclusions, batch previews, approved-genre validation, progress, cancellation and reversible backups.
- Separate missed-Singles folder and album-tag findings; multi-file folders require manual review.
- Independently configurable duplicate, quality and missing artwork checks; collapsed full metadata editor.
- Stat-only new-file watcher with incremental scans, retry protection and a coalesced scan after repairs.
- Responsive layout and more informative invalid-response errors. Existing settings and data remain intact.

# v0.7.1

- Resilient, cancellable scanning with live phase progress, permission diagnostics, partial index retention and bounded retry scheduling.
- Expanded administrator metadata editor, approved-genre validation, genre learning, manual overrides, batch singles, duplicate selection and reversible issue dismissal.
- Tagger Activity with before/after values and deferred repair reasons.
- Priority Wanted preview, new-evidence guarding, retry backoff, bulk monitoring changes and conservative slskd protection.
- Central Connections editor, masked API keys including Fanart.tv, background health checks, request pipeline and private backup downloads.
- Responsive operations pages; existing /data schema upgraded additively.

# v0.7.0

- Built-in configurable metadata engine replaces external Music Tagger integration.
- Unified Library Fixes and File Explorer, editable genre rules, job queue, repair previews and reversible backups.
- Persistent artwork manager, provider diagnostics, local embedded covers and manual uploads.
- Default community participation with explicit opt-outs preserved, notification preferences and expanded search.
- Optional timed Wanted cooldown restore, collapsible sidebar and mobile layout.
- See FEATURES-v0.7.md and UPGRADE.md before enabling writes.

# Changelog

## 0.6.1 (alpha)

- Fix inherited wrapping desktop sidebar, contain its vertical scrolling, and hide native page/sidebar scrollbars without disabling scrolling. Responsive menu and theme contrast fixes.
- Preserve already-returned Lidarr image metadata, try multiple approved candidate sources, use cached signed-in Navidrome artwork and labeled exact-release cover fallback. Keep abstract art visible while verifying candidates. Explicit user/admin image preferences honored.
- Exact-name search priority, local catalog fallback, MusicBrainz URL and ID search, ID-based deduplication.
- Add automated regressions for artwork routing and identity, fallback and desktop/mobile sidebar.

## 0.6.0 (alpha)

- Full desktop sidebar and mobile menu; administrator-only Music Stack, Wanted management, Issue center, Singles, System logs and Automation rules.
- Wanted classification from mounted Soularr state, reversible artist monitoring None and single album pauses, opt-in repeated-failure album pausing, snapshots, queue guards and audit.
- Background filesystem scanner for one-track folder candidates, tag problems, missing artwork, duplicate hints and unreadable headers.
- Preview and apply Singles metadata, optional safe file consolidation, backups and undo with explicit write enablement.
- Service health, storage warning, daily queue snapshots, classified log progress, searchable audit and integration history. Existing v0.5 UI and database retained.
- See FEATURES-v0.6.md and UPGRADE.md for requirements and limitations.

## 0.5.0 (alpha)

- Real artist photos, attributed biographies, MusicBrainz facts, artist profile redesign, related-artist network and release-group artwork/availability. Persistent metadata and bounded raster image cache, admin provider switches/tests and image/biography corrections. Keep all 300 original fallback artworks.
- Advanced artist/genre/country/decade/availability searches, underground per-page rankings, historical emerging chart comparisons, daily artist, genre encyclopedia, global keyboard search and personal discovery defaults.
- Bookmarks, follows, in-app release/import notifications, shared picks, unique pending request votes and listening clubs.
- XP/levels, 16 additional persistent achievements, rarity tiers, profile titles, opt-in showcases and taste compatibility, monthly/quarterly seasons, collective challenges and archived winners.
- Library milestones, daily growth snapshots, separate acquisition counts, six extra themes (15 total), mobile navigation, configurable homepage sections, announcements, and optional daily SQLite backups.
- Original monitoring logic, settings, requests, users, artist art assignments and all prior features preserved by additive schema.
- 37 backend regression/integration tests passed with mocked upstreams (also with pinned requirements). Both V0.4 and V0.5 Chromium smoke tests passed. JavaScript syntax check passes. Live provider and Docker deployment testing still required.

## 0.4.0 (alpha)

- ListenBrainz community charts and similar artists, MusicBrainz genre search and per-page popularity rankings, plus Lidarr name search. No Last.fm.
- Confirmed bulk artist requests and recorded job-state timelines; normal quotas and approvals preserved.
- Optional read-only slskd downloads and transfer progress, library diagnostics and daily storage/growth snapshots, missing releases and sampled import errors.
- User-scoped artist collection and 300-artwork gallery.
- Wrapped-style summaries, genre taste map, separate request and discovery streaks, 26 persistent achievements, six recurring challenges and opt-in competition rankings. Listening observations require manual user snapshots; no exact historical minutes or scrobble totals are inferred.
- Reduced-motion-aware transitions and v0.4 frontend cache busting.
- Additive SQLite migration; previous artwork assignments, configuration, requests and community preferences retained.
- 29 backend tests and simulated Chromium DOM smoke tests pass. Direct browser navigation, live upstream services and Docker deployment remain unverified locally.

## 0.3.0 (alpha)

- Random discovery, monitored-release calendar and weekly catalog recommendations based on Navidrome frequent-album genres.
- User-scoped listening summaries, opt-in community leaderboard and request milestones.
- Admin-only acquisition dashboard with real Lidarr history event counts and bounded, classified Soularr log samples.
- Nine preset themes, uploaded logo/favicon, custom login text and artwork, animated ASCII hero and waveform.
- Three-step first-run wizard. Versioned frontend assets and no-store cache headers for JS/CSS prevent stale upgrade interfaces.
- Preserves the original 300 artworks, request worker, service credentials, users and requests. New community preferences table is additive.
- 22 backend tests pass; simulated Chromium DOM flows pass. Live Docker and upstream integration not yet verified.

## 0.2.0 (alpha)

- Waveform branding, favicon, mobile icons and 300 bundled abstract SVG covers with stable artist assignments.
- Artist detail views, community/trending feeds, recent user-scoped Navidrome albums and matched artist links.
- Debounced search, request filtering and batched progress updates, profiles, themes and mobile layouts.
- Configurable server name, logo and accent, optional Cash Royer developer attribution, opt-in GitHub update checker, nonsecret export and audit log.
- Additive SQLite migration, session revocation, existing setup and request worker retained.
- 15 automated tests pass using simulated services. Live Docker and browser integration remain to be verified.

## 0.1.0 (alpha)

- First-run configuration and explicit creation of a dedicated Lidarr metadata profile.
- Navidrome authentication, portal user permissions and persistent sessions.
- Lidarr artist search, approval workflow, discography monitoring, future release monitoring and retry/reconciliation.
- Optional read-only Soularr status check and Lidarr completion counts.
- Responsive ASCII/editorial visual design, Docker Compose, tests and CI.
- Renamed public project to Music Requestarr; added tag-triggered GHCR publishing and published-image TrueNAS Compose example.
