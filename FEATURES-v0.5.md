# V0.5 feature guide

All 40 selected ideas are represented in this release. Some depend on provider coverage or observed data instead of assumptions.

| # | Feature | Where to find it |
|--:|---|---|
| 1 | Artist profiles, biographies, pictures, facts | Discover > View artist |
| 2 | Album, EP and single cover artwork | Artist > Illustrated discography |
| 3 | Related artist network | Artist > Related artist network |
| 4 | Underground discovery | Explore > Dig deeper > Underground discovery |
| 5 | Emerging artists | Explore > Emerging artists (requires chart observations at least seven days apart) |
| 6 | Artist of the day | Discover (daily local catalog pick) |
| 7 | Bookmarks | Artist > Bookmark artist |
| 8 | Genre encyclopedia | Explore > Genre encyclopedia |
| 9 | Advanced filters | Explore > Advanced search |
| 10 | Collaborative discovery | Discover > Community picks |
| 11 | Request voting | Community > Pending request voting |
| 12 | Follow artists | Artist > Follow releases |
| 13 | Notifications | Inbox (in-app, asynchronous) |
| 14 | Open in Navidrome | Artist > Open in Navidrome (unique match) |
| 15 | Personal watchlist | Watchlist |
| 16 | Release completeness | Artist > Lidarr release availability |
| 17 | Live acquisition overview | Activity; request progress/timeline remain under My requests |
| 18 | Library milestones | Community and Library health |
| 19 | XP and levels | Profile |
| 20 | Seasonal competitions | Community > Seasonal competition |
| 21 | Achievement rarity tiers | Profile > XP and achievements |
| 22 | Unlockable titles | Profile > Personalize your station |
| 23 | Taste compatibility | Community > Listener showcases |
| 24 | Collective discovery challenge | Community > Seasonal competition |
| 25 | User showcase | Profile > Public profile showcase; Community |
| 26 | Hall of fame | Community > Seasonal competition |
| 27 | Listening clubs | Community > Listening clubs |
| 28 | Six additional themes | Profile > Appearance or admin Appearance |
| 29 | Global search | Search button or Ctrl/Cmd+K |
| 30 | Mobile navigation | Menu button on smaller screens |
| 31 | Metadata and raster image cache | Background, cache status under Settings |
| 32 | Corrections | Admin > Artist > Edit metadata |
| 33 | Provider settings | Settings > Artist metadata and station defaults |
| 34 | Daily and manual backup | Settings > Database backups |
| 35 | Improved diagnostics | Activity / Library health / Settings |
| 36 | Announcements | Settings > Server announcement |
| 37 | Homepage sections | Settings defaults and Profile overrides |
| 38 | Discovery defaults | Profile > Personalize your station |
| 39 | Artist image preferences | Profile > Artist images; global provider toggles |
| 40 | Accessibility and motion | Keyboard search, labeled controls, mobile menu, reduced-motion preference |

The artist photo cache and metadata queue populate as you browse. Artist detail gets priority. For supported photos, the app caches actual raster bytes on the data volume. Artwork has a source label and available license/credit; release covers load from Cover Art Archive. Unknown artists keep their original abstract artwork.

No mandatory Last.fm, Spotify or extra service keys. Existing Navidrome settings determine which agents it uses. The app does not acquire or play music directly. Upstream coverage varies. No per-release slskd download percentage is inferred from an unrelated filename. The portal only reports available Lidarr imports and retained transfer status. Community listening stats remain manual user-snapshot observations, not exact track listening minutes.
