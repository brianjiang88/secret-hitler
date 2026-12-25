import os
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {"FLASK_SECRET_KEY": "test-only-signing-key"}):
    import server
from game_state import GameState


class PagesFrontendTests(unittest.TestCase):
    def setUp(self):
        lobby = patch.dict(server.lobbies, {"123456": GameState()}, clear=True)
        lobby.start()
        self.addCleanup(lobby.stop)
        self.client = server.app.test_client()
        self.headers = {"Origin": server.PAGES_ORIGIN}

    def test_pages_client_can_join_and_use_bearer_token(self):
        joined = self.client.post(
            "/lobbies/123456/players", json={"name": "Ada"}, headers=self.headers
        )
        self.assertEqual(joined.status_code, 201)
        token = joined.json["token"]
        guest = server.app.test_client()
        self.assertEqual(guest.get("/lobbies/123456/state").status_code, 401)
        state = guest.get(
            "/lobbies/123456/state",
            headers={**self.headers, "Authorization": f"Bearer {token}"},
        )
        self.assertEqual(state.status_code, 200)
        self.assertEqual(state.json["your_player_id"], 0)

    def test_pages_origin_has_cors_headers(self):
        response = self.client.options(
            "/lobbies/123456/players",
            headers={
                **self.headers,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization, content-type",
            },
        )
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], server.PAGES_ORIGIN)
        self.assertIn("Authorization", response.headers["Access-Control-Allow-Headers"])

    def test_json_lobby_creation_preserves_existing_form_flow(self):
        response = self.client.post("/lobbies", headers={**self.headers, "Accept": "application/json"})
        self.assertEqual(response.status_code, 201)
        self.assertRegex(response.json["lobby_id"], r"^\d{6}$")
        self.assertEqual(self.client.post("/lobbies").status_code, 303)


if __name__ == "__main__":
    unittest.main()
