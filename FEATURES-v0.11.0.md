# Music Requestarr v0.11.0

## Library repair and automatic tagging

Release classification now checks MusicBrainz release type, exact Lidarr release-group matches when available, the entire source release folder and its audio files. A single-file directory alone does not establish that the track is a standalone single. A verified multi-track single with consistent release evidence is eligible too. Albums, EPs and conflicting or unknown releases are protected rather than flattened. An incorrect Singles tag inside a real release can be restored from a verified catalog title, consistent sibling tags or the album/EP folder name. Already moved album tracks are restored only when matching audited original paths and signatures establish provenance, and no destination collision exists. Otherwise review them manually. This policy applies to the automatic tagger and the manual repair queue.

The standard Singles album continues to use Artist, Album Artist and Album = Singles and the artist's Singles folder. No custom album ID is created. Retired grouping IDs are removable with the existing metadata actions. Tagging retains the existing configurable artist normalization and contributor-removal rules. Track numbers are not reassigned. Empty source folders are cleaned when permitted by the existing cleanup setting, and folders containing other files remain protected.

Unresolved, non-approved genre values are cleared when the configured rule permits it. The original genre combination is now remembered in Requestarr's database, not in new file tags. The genre correction page can show those combinations and apply a learned exact mapping to the original files when the signatures match. Unknown genres already removed by older versions may not be recoverable. The existing approved vocabulary, explicit mappings, artist context and confidence controls remain in force. Existing manual locks and write permissions are respected by automatic resolution.

## Listener interface

- Discover has full-page search, artist request buttons, artist cards with more specific genre evidence, and fewer inappropriate compilation or tribute recommendations.
- My Music includes Overview, Collection, Your listening, Mixes and Music Atlas. The atlas retains the previous zoom, cluster and background-worker layout.
- Daily genre mixes use private listening data. Saving a mix creates or updates a Navidrome playlist owned by the signed-in Navidrome user.
- Listening stories have slide-style navigation, daily/weekly/monthly/yearly periods, downloadable summary images, and playlist creation when matching Navidrome tracks are available.
- Community showcases default to sharing the Wrapped option while respecting existing explicitly disabled preferences and overall community visibility settings. Users can adjust sharing in Profile.
- Achievements and persistent listening-based levels derive from recorded play events, milestones and approved request activity. Historical data comes from the configured read-only Navidrome database when available. Missing historical event dates are never invented.

## Administration and appearance

Administration groups the existing settings, connections and automation rules. Music Stack includes the Library Dashboard. Automatic Tagger settings are grouped by repair category. Contextual repair controls describe what each action changes before the user applies it. The interface uses system fonts, rounded translucent panels, differentiated section colors, soft animation, and reduced-motion support. Existing routes and stored settings are retained.

## Testing and limits

The release includes regression tests for album protection, multi-track Singles, exact-path recovery, remembered genre combinations, privacy, historical listening levels and playlist ownership. Tests use synthetic files and simulated service responses. Actual Navidrome/Lidarr data and TrueNAS storage permissions must be validated in the installation. Large libraries still require real disk I/O for tag writes and full scans. No throughput guarantee is made. Artist portraits depend on available provider matches; Wikipedia/Wikimedia fallback remains available and album-cover or abstract fallbacks may still appear.
