# Security

This is an alpha intended for small trusted self-hosted communities. Do not publish the first-run setup page. Use a random setup token, HTTPS, secure cookies, a private upstream network, and manual request approval by default. The database contains sensitive service credentials. Keep it out of public repositories and secure its backups.

Please report security issues privately to the repository maintainer (for example, via GitHub private vulnerability reporting if enabled). Avoid posting API keys, session cookies, passwords or raw database dumps. The application is not security-audited; use it only with appropriate network and account controls.

V0.2 keeps per-session reusable Subsonic tokens in process memory only. The tokens are never included in exports, logs or the database. Use trusted upstream services and HTTPS where appropriate. Community views expose requested artist names and counts to authenticated listeners. GitHub update checks are opt-in. The nonsecret export contains private usernames and request history; protect it.
