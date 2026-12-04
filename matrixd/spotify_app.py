"""The Spotify app every Matrix signs in with, unless its own app is set in the web UI.

Only the client ID is needed: the login uses PKCE, which has no client secret, so this
ID may be public. The app stays in Spotify's development mode; its owner adds each
person's Spotify e-mail under "User Management" in the developer dashboard, and adds
each Matrix's address (https://<name>.local/callback) under "Redirect URIs".
"""

CLIENT_ID = ""  # paste the Client ID of your Spotify app here
