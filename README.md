# Secret Hitler Online

The Flask app runs the game server on Render. The static frontend in `client/`
can be published at `https://brianjiang88.github.io/secret-hitler/` with GitHub
Pages. The frontend calls the Render server at
`https://secret-hitler-yqoq.onrender.com` for lobby and game actions.

## Deploy

1. Deploy the updated `server.py` to Render first. Keep `FLASK_SECRET_KEY` set.
2. In this repository's GitHub **Settings → Pages**, choose **GitHub Actions** as
   the build and deployment source.
3. Push the `client/` directory and `.github/workflows/pages.yml` to `main`.
4. Open `https://brianjiang88.github.io/secret-hitler/` and create a lobby.

The Render URL remains the API endpoint. Player tokens are stored in the
browser's session storage. Before closing the tab, players can save their private rejoin link to resume their seat while the lobby exists. As before,
active lobbies live only in server memory and disappear when Render restarts.

## Check live lobbies

Search the Render service logs for `Lobby created:` to see new lobby codes and
their creation times. To see the current inventory, generate a separate
`LOBBY_ADMIN_PASSWORD` in the Render service environment and deploy. Open
[the lobby inventory](https://secret-hitler-yqoq.onrender.com/admin/lobbies)
and sign in with username `admin` and that password. The JSON lists each
in-memory lobby's code, phase, and player count, including finished games.
