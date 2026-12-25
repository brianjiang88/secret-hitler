import os
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {"FLASK_SECRET_KEY": "test-only-signing-key"}):
    import server
from game_state import GameState, PHASE
from player import ROLE


class PlayerRouteTests(unittest.TestCase):
    def setUp(self):
        lobby = patch.dict(server.lobbies, {"test": GameState()}, clear=True)
        lobby.start()
        self.addCleanup(lobby.stop)
        self.client = server.app.test_client()

    def test_admin_lobby_inventory(self):
        with patch.dict(os.environ, {"LOBBY_ADMIN_PASSWORD": ""}):
            self.assertEqual(self.client.get("/admin/lobbies").status_code, 404)
        with patch.dict(os.environ, {"LOBBY_ADMIN_PASSWORD": "test-password"}):
            for auth in (None, ("admin", "incorrect")):
                self.assertEqual(self.client.get("/admin/lobbies", auth=auth).status_code, 401)
            with self.assertLogs(server.app.logger, "INFO") as logs:
                created = self.client.post("/lobbies", headers={"Accept": "application/json"})
            code = created.json["lobby_id"]
            self.assertIn(f"Lobby created: {code}", logs.output[0])
            self.client.post(f"/lobbies/{code}/players", json={"name": "Ada"})
            result = self.client.get("/admin/lobbies", auth=("admin", "test-password"))
            self.assertEqual(result.status_code, 200)
            self.assertTrue(result.cache_control.no_store)
            self.assertIn({"code": code, "phase": "LOBBY", "player_count": 1},
                          result.json["lobbies"])

    def test_new_lobby_has_empty_roster(self):
        response = self.client.get("/lobbies/test/players")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"players": []})

    def test_creation_and_membership_are_isolated_per_lobby(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        first = self.client.post("/lobbies")
        second = self.client.post("/lobbies")
        self.assertEqual((first.status_code, second.status_code), (303, 303))
        a, b = first.location, second.location
        self.assertNotEqual(a, b)
        for path in (a, b):
            self.assertEqual(self.client.get(path).status_code, 200)

        self.assertEqual(self.client.post(a + "players", json={"name": "Ada"}).status_code, 201)
        self.assertEqual(self.client.get(b + "players").get_json()["players"], [])
        self.assertEqual(self.client.get(b + "state").status_code, 401)
        self.assertEqual(self.client.post(b + "players", json={"name": "Cam"}).status_code, 201)
        for path, name in [(a, "Ada"), (b, "Cam")]:
            view = self.client.get(path + "state").get_json()
            self.assertEqual(view["your_player_id"], 0)
            self.assertEqual([player["name"] for player in view["players"]], [name])
        self.assertEqual(self.client.post("/lobbies/missing/start").status_code, 404)

    def test_joined_client_can_read_state_without_sending_an_id(self):
        joined = self.client.post("/lobbies/test/players", json={"name": "Ada"})
        self.assertEqual(joined.status_code, 201)
        response = self.client.get("/lobbies/test/state")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {
            "phase": "LOBBY", "your_player_id": 0, "players": [{"id": 0, "name": "Ada", "is_alive": None}],
            "investigated_players": [], "num_liberal": 0, "num_fascist": 0, "is_host": True, "role": "",
            "last_election_result": None, "election_tracker": 0,
        })

    def test_joining_does_not_authorize_a_different_client(self):
        guest = server.app.test_client()
        joined = self.client.post("/lobbies/test/players", json={"name": "Ada"})
        self.assertEqual(joined.status_code, 201)
        response = guest.get("/lobbies/test/state")
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.get_json())

    def test_duplicate_join_leaves_one_player(self):
        first = self.client.post("/lobbies/test/players", json={"name": "Ada"})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.get_json(), {"name": "Ada"})

        duplicate = self.client.post("/lobbies/test/players", json={"name": " Ada "})
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("error", duplicate.get_json())

        roster = self.client.get("/lobbies/test/players").get_json()
        self.assertEqual(roster["players"], [{"id": 0, "name": "Ada"}])

    def test_two_clients_see_the_same_public_roster(self):
        other_client = server.app.test_client()
        for client, name in [(self.client, "Ada"), (other_client, "Ben")]:
            response = client.post("/lobbies/test/players", json={"name": name})
            self.assertEqual(response.status_code, 201)

        expected = {"players": [{"id": 0, "name": "Ada"}, {"id": 1, "name": "Ben"}]}
        for client in (self.client, other_client):
            self.assertEqual(client.get("/lobbies/test/players").get_json(), expected)

    def test_reused_seat_after_lobby_restart_requires_rejoining(self):
        ada = self.client
        self.assertEqual(ada.post("/lobbies/test/players", json={"name": "Ada"}).status_code, 201)
        self.assertEqual(ada.get("/lobbies/test/state").get_json()["your_player_id"], 0)

        with patch.dict(server.lobbies, {"new": GameState()}, clear=True):
            ben = server.app.test_client()
            self.assertEqual(ben.post("/lobbies/new/players", json={"name": "Ben"}).status_code, 201)
            ben_view = ben.get("/lobbies/new/state")
            self.assertEqual(ben_view.status_code, 200)
            self.assertEqual(ben_view.get_json()["your_player_id"], 0)
            self.assertEqual(ben_view.get_json()["players"][0]["name"], "Ben")
            self.assertEqual(ada.get("/lobbies/new/state").status_code, 401)
            self.assertEqual(ada.post("/lobbies/new/players", json={"name": "Ada"}).status_code, 201)
            self.assertEqual(ada.get("/lobbies/new/state").get_json()["your_player_id"], 1)

    def test_start_requires_enough_players(self):
        clients = [self.client] + [server.app.test_client() for _ in range(4)]
        for client, name in zip(clients, ("Ada", "Ben", "Cam", "Dee")):
            self.assertEqual(client.post("/lobbies/test/players", json={"name": name}).status_code, 201)

        too_early = self.client.post("/lobbies/test/start")
        self.assertEqual(too_early.status_code, 400)
        self.assertIn("error", too_early.get_json())

        self.assertEqual(clients[4].post("/lobbies/test/players", json={"name": "Eli"}).status_code, 201)
        started = self.client.post("/lobbies/test/start")
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.get_json(), {"phase": "ROLE_REVEAL"})
        for seat, client in enumerate(clients):
            view = client.get("/lobbies/test/state").get_json()
            self.assertEqual(view["phase"], "ROLE_REVEAL")
            self.assertEqual(view["your_player_id"], seat)
            self.assertEqual(view["role"], server.lobbies["test"].role_reveal_for(seat))

    def test_only_host_can_start_a_full_five_player_lobby(self):
        clients = [server.app.test_client() for _ in range(5)]
        for seat, client in enumerate(clients):
            self.assertEqual(client.post("/lobbies/test/players", json={"name": str(seat)}).status_code, 201)

        host, other = clients[:2]
        self.assertFalse(other.get("/lobbies/test/state").get_json()["is_host"])
        self.assertEqual(other.post("/lobbies/test/start").status_code, 403)
        self.assertEqual(host.get("/lobbies/test/state").get_json()["phase"], "LOBBY")
        self.assertEqual(host.post("/lobbies/test/start").status_code, 200)
        self.assertEqual(other.get("/lobbies/test/state").get_json()["phase"], "ROLE_REVEAL")

    def test_start_upper_player_limit(self):
        for count, expected in [(10, 200), (11, 400)]:
            with self.subTest(count=count), patch.dict(server.lobbies, {"test": GameState()}, clear=True):
                clients = [server.app.test_client() for _ in range(count)]
                for seat, client in enumerate(clients):
                    self.assertEqual(client.post("/lobbies/test/players", json={"name": str(seat)}).status_code, 201)
                self.assertEqual(clients[0].post("/lobbies/test/start").status_code, expected)


class ElectionRouteTests(unittest.TestCase):
    def setUp(self):
        self.game = GameState()
        lobby = patch.dict(server.lobbies, {"test": self.game}, clear=True)
        lobby.start()
        self.addCleanup(lobby.stop)
        self.clients = [server.app.test_client() for _ in range(5)]
        for seat, client in enumerate(self.clients):
            response = client.post("/lobbies/test/players", json={"name": f"Player {seat}"})
            self.assertEqual(response.status_code, 201)
        self.game.start_game()

    def enter_nomination(self):
        for seat in self.game.players:
            self.game.role_acknowledgement(seat)
        president = self.game.presidential_candidate_id
        return president, (president + 1) % len(self.clients)

    def test_actions_require_a_joined_session(self):
        guest = server.app.test_client()
        for route, body in [("/lobbies/test/acknowledge", {}), ("/lobbies/test/nominate", {"id": 1}), ("/lobbies/test/vote", {"vote": True})]:
            with self.subTest(route=route):
                self.assertEqual(guest.post(route, json=body).status_code, 401)

    def test_acknowledgments_nomination_and_vote_through_http(self):
        for seat, client in enumerate(self.clients):
            self.assertEqual(client.post("/lobbies/test/acknowledge").status_code, 200)
            if seat < 4:
                self.assertEqual(self.game.phase.name, "ROLE_REVEAL")
        self.assertEqual(self.game.phase.name, "NOMINATION")
        president = self.game.presidential_candidate_id
        nominee = (president + 1) % len(self.clients)
        response = self.clients[president].post("/lobbies/test/nominate", json={"id": nominee})
        self.assertEqual(response.status_code, 200)
        for seat, client in enumerate(self.clients):
            self.assertEqual(self.game.phase.name, "VOTING")
            self.assertEqual(client.post("/lobbies/test/vote", json={"vote": seat != 0}).status_code, 200)
        self.assertEqual(self.game.phase.name, "LEGISLATION")
        self.assertEqual(self.game.last_elected_chancellor_id, nominee)

    def test_nonpresident_cannot_nominate(self):
        president, nominee = self.enter_nomination()
        response = self.clients[nominee].post("/lobbies/test/nominate", json={"id": president})
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self.game.chancellor_nominee_id)

    def test_repeat_vote_preserves_original_ballot(self):
        president, nominee = self.enter_nomination()
        self.game.nominate_chancellor(president, nominee)
        client = self.clients[0]
        self.assertEqual(client.post("/lobbies/test/vote", json={"vote": False}).status_code, 200)
        self.assertEqual(client.post("/lobbies/test/vote", json={"vote": True}).status_code, 400)
        self.assertEqual(self.game.current_election.ballots, {0: False})

    def test_invalid_payloads_do_not_change_game(self):
        president, nominee = self.enter_nomination()
        for body in ({}, {"id": True}, []):
            with self.subTest(route="/lobbies/test/nominate", body=body):
                self.assertEqual(self.clients[president].post("/lobbies/test/nominate", json=body).status_code, 400)
                self.assertIsNone(self.game.chancellor_nominee_id)
        self.game.nominate_chancellor(president, nominee)
        for body in ({}, {"vote": "false"}, []):
            with self.subTest(route="/lobbies/test/vote", body=body):
                self.assertEqual(self.clients[0].post("/lobbies/test/vote", json=body).status_code, 400)
                self.assertEqual(self.game.current_election.ballots, {})

    def test_nomination_view_identifies_candidate_and_eligible_players(self):
        for client in self.clients:
            self.assertEqual(client.post("/lobbies/test/acknowledge").status_code, 200)
        views = [client.get("/lobbies/test/state").get_json() for client in self.clients]
        president = views[0]["pres_candidate_id"]
        for seat, view in enumerate(views):
            self.assertEqual(view["phase"], "NOMINATION")
            self.assertEqual(view["your_player_id"], seat)
            self.assertEqual(view["pres_candidate_id"], president)
            if seat == president:
                eligible = [i for i in range(len(views)) if i != president]
                self.assertCountEqual(view["eligible_chancellors"], eligible)
            else:
                self.assertNotIn("eligible_chancellors", view)

    def test_voting_view_shows_participation_for_either_ballot_and_resets(self):
        for client in self.clients:
            self.assertEqual(client.post("/lobbies/test/acknowledge").status_code, 200)
        voter, observer = self.clients[:2]
        for ballot in (False, True):
            president = observer.get("/lobbies/test/state").get_json()["pres_candidate_id"]
            choices = self.clients[president].get("/lobbies/test/state").get_json()["eligible_chancellors"]
            nominee = choices[0]
            response = self.clients[president].post("/lobbies/test/nominate", json={"id": nominee})
            self.assertEqual(response.status_code, 200)
            before = observer.get("/lobbies/test/state").get_json()
            self.assertEqual(before["phase"], "VOTING")
            self.assertEqual(before["pres_candidate_id"], president)
            self.assertEqual(before["chancellor_nominee_id"], nominee)
            self.assertEqual(before["voted"], [])

            self.assertEqual(voter.post("/lobbies/test/vote", json={"vote": ballot}).status_code, 200)
            after = observer.get("/lobbies/test/state").get_json()
            # The observer learns exactly one new fact, the voter's ID.
            self.assertEqual(after, {**before, "voted": [0]})

            # Defeat the nomination so the next election starts with no ballots.
            for client in self.clients[1:]:
                self.assertEqual(client.post("/lobbies/test/vote", json={"vote": False}).status_code, 200)

    def elect_government(self):
        president, nominee = self.enter_nomination()
        self.game.nominate_chancellor(president, nominee)
        for seat in self.game.players:
            self.game.submit_vote(seat, True)
        return self.clients[president], self.clients[nominee], self.clients[(nominee + 1) % 5]

    def test_legislative_routes_require_a_joined_session(self):
        guest = server.app.test_client()
        for route in ("/lobbies/test/legislation/draw", "/lobbies/test/legislation/discard-propose"):
            with self.subTest(route=route):
                self.assertEqual(guest.post(route).status_code, 401)

    def test_president_draws_once_and_hand_is_private(self):
        president, chancellor, observer = self.elect_government()
        for client in self.clients:
            self.assertIs(client.get("/lobbies/test/state").get_json()["has_drawn"], False)
        self.assertEqual(chancellor.post("/lobbies/test/legislation/draw").status_code, 400)
        response = president.post("/lobbies/test/legislation/draw")
        self.assertEqual(response.status_code, 200)
        for client in self.clients:
            self.assertIs(client.get("/lobbies/test/state").get_json()["has_drawn"], True)
        hand = president.get("/lobbies/test/state").get_json()["president_draw"]
        self.assertEqual(len(hand), 3)
        self.assertEqual(president.post("/lobbies/test/legislation/draw").status_code, 400)
        self.assertEqual(president.get("/lobbies/test/state").get_json()["president_draw"], hand)
        self.assertEqual(len(self.game.decks.policy_deck), 14)
        for client in (chancellor, observer):
            self.assertNotIn("president_draw", client.get("/lobbies/test/state").get_json())

    def test_discard_hands_remaining_cards_only_to_chancellor(self):
        president, chancellor, observer = self.elect_government()
        self.assertEqual(president.post("/lobbies/test/legislation/draw").status_code, 200)
        hand = president.get("/lobbies/test/state").get_json()["president_draw"]
        route = "/lobbies/test/legislation/discard-propose"
        body = {"card": hand[0]}
        self.assertEqual(chancellor.post(route, json=body).status_code, 400)
        self.assertEqual(president.post(route, json=body).status_code, 200)
        self.assertEqual(president.post(route, json=body).status_code, 400)
        self.assertEqual([c.name for c in self.game.decks.discard_deck], hand[:1])
        self.assertEqual(chancellor.get("/lobbies/test/state").get_json()["president_proposal"], hand[1:])
        for client in self.clients:
            self.assertIs(client.get("/lobbies/test/state").get_json()["has_drawn"], True)
        for client in (president, observer):
            view = client.get("/lobbies/test/state").get_json()
            self.assertNotIn("president_draw", view)
            self.assertNotIn("president_proposal", view)

    def test_invalid_discard_payload_preserves_hand(self):
        president, _, _ = self.elect_government()
        self.assertEqual(president.post("/lobbies/test/legislation/draw").status_code, 200)
        hand = president.get("/lobbies/test/state").get_json()["president_draw"]
        for body in ({}, [], {"card": 1}, {"card": "UNKNOWN"}):
            with self.subTest(body=body):
                response = president.post("/lobbies/test/legislation/discard-propose", json=body)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(president.get("/lobbies/test/state").get_json()["president_draw"], hand)
                self.assertEqual(self.game.decks.discard_deck, [])

    def test_only_chancellor_can_enact_and_finish_first_round(self):
        for client in self.clients:
            self.assertEqual(client.post("/lobbies/test/acknowledge").status_code, 200)
        president_id = self.clients[0].get("/lobbies/test/state").get_json()["pres_candidate_id"]
        president = self.clients[president_id]
        nominee_id = president.get("/lobbies/test/state").get_json()["eligible_chancellors"][0]
        chancellor = self.clients[nominee_id]
        self.assertEqual(president.post("/lobbies/test/nominate", json={"id": nominee_id}).status_code, 200)
        for client in self.clients:
            self.assertEqual(client.post("/lobbies/test/vote", json={"vote": True}).status_code, 200)

        self.assertEqual(president.post("/lobbies/test/legislation/draw").status_code, 200)
        hand = president.get("/lobbies/test/state").get_json()["president_draw"]
        discard = president.post("/lobbies/test/legislation/discard-propose", json={"card": hand[0]})
        self.assertEqual(discard.status_code, 200)
        proposal = chancellor.get("/lobbies/test/state").get_json()["president_proposal"]
        body = {"card": proposal[0]}
        route = "/lobbies/test/legislation/enact-policy"

        self.assertEqual(president.post(route, json=body).status_code, 400)
        self.assertEqual(chancellor.get("/lobbies/test/state").get_json()["president_proposal"], proposal)
        self.assertEqual(self.game.num_liberal + self.game.num_fascist, 0)

        enacted = chancellor.post(route, json=body)
        self.assertEqual(enacted.status_code, 200)
        self.assertEqual(enacted.get_json()["phase"], "NOMINATION")
        counts = {"LIBERAL": self.game.num_liberal, "FASCIST": self.game.num_fascist}
        self.assertEqual(counts[proposal[0]], 1)
        self.assertEqual(sum(counts.values()), 1)
        self.assertCountEqual([card.name for card in self.game.decks.discard_deck],
                              [hand[0], proposal[1]])
        next_view = chancellor.get("/lobbies/test/state").get_json()
        self.assertEqual(next_view["pres_candidate_id"], (president_id + 1) % len(self.clients))

    def open_veto_proposal(self):
        president, chancellor, observer = self.elect_government()
        # Exercise the HTTP handoff with veto unlocked and a known proposal.
        from policies import POLICY
        self.game.num_fascist = 5
        self.game.decks.policy_deck.clear()
        self.game.decks.policy_deck.extend([POLICY.LIBERAL] * 6 + [POLICY.FASCIST] * 6)
        self.assertEqual(president.post("/lobbies/test/legislation/draw").status_code, 200)
        response = president.post("/lobbies/test/legislation/discard-propose", json={"card": "LIBERAL"})
        self.assertEqual(response.status_code, 200)
        return president, chancellor, observer

    def test_declined_veto_preserves_proposal_for_enactment(self):
        president, chancellor, _ = self.open_veto_proposal()
        proposal = chancellor.get("/lobbies/test/state").get_json()["president_proposal"]
        enact = {"card": proposal[0]}
        self.assertEqual(chancellor.post("/lobbies/test/legislation/request-veto").status_code, 200)
        self.assertEqual(president.get("/lobbies/test/state").get_json()["veto_status"], "PENDING")
        self.assertEqual(chancellor.post("/lobbies/test/legislation/enact-policy", json=enact).status_code, 400)
        response = president.post("/lobbies/test/legislation/respond-veto", json={"accept": False})
        self.assertEqual(response.status_code, 200)
        view = chancellor.get("/lobbies/test/state").get_json()
        self.assertEqual(view["veto_status"], "DECLINED")
        self.assertEqual(view["president_proposal"], proposal)
        self.assertEqual(chancellor.post("/lobbies/test/legislation/request-veto").status_code, 400)
        self.assertEqual(chancellor.post("/lobbies/test/legislation/enact-policy", json=enact).status_code, 200)
        self.assertEqual(self.game.num_liberal, 1)

    def test_accepted_veto_discards_proposal_and_rotates(self):
        president, chancellor, observer = self.open_veto_proposal()
        request_veto = "/lobbies/test/legislation/request-veto"
        respond = "/lobbies/test/legislation/respond-veto"
        previous = self.game.presidential_candidate_id
        self.assertEqual(observer.post(request_veto).status_code, 400)
        self.assertEqual(chancellor.post(request_veto).status_code, 200)
        self.assertEqual(chancellor.post(respond, json={"accept": True}).status_code, 400)
        self.assertEqual(president.post(respond, json={"accept": "false"}).status_code, 400)
        response = president.post(respond, json={"accept": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["phase"], "NOMINATION")
        self.assertEqual(self.game.election_tracker, 1)
        self.assertEqual(self.game.num_liberal, 0)
        self.assertEqual(self.game.num_fascist, 5)
        self.assertEqual([c.name for c in self.game.decks.discard_deck], ["LIBERAL"] * 3)
        self.assertEqual(self.game.presidential_candidate_id, (previous + 1) % 5)


class ExecutiveRouteTests(unittest.TestCase):
    def open_turn(self, seats, policies):
        self.game = GameState()
        lobby = patch.dict(server.lobbies, {"test": self.game}, clear=True)
        lobby.start()
        self.addCleanup(lobby.stop)
        self.clients = [server.app.test_client() for _ in range(seats)]
        for i, client in enumerate(self.clients):
            self.assertEqual(client.post("/lobbies/test/players", json={"name": str(i)}).status_code, 201)
        self.game.start_game()
        self.president = next(i for i, p in self.game.players.items() if p.role == ROLE.LIBERAL)
        self.game.presidential_candidate_id = self.game.last_elected_president_id = self.president
        self.game.num_fascist = policies
        self.game.phase = PHASE.EXECACTION
        return self.clients[self.president]

    def test_peek_returns_cards_to_acting_president(self):
        president = self.open_turn(5, 3)
        observer = self.clients[(self.president + 1) % 5]
        top = [card.name for card in list(self.game.decks.policy_deck)[:3]]
        self.assertEqual(observer.post("/lobbies/test/executive/peek").status_code, 400)
        response = president.post("/lobbies/test/executive/peek")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["cards"], top)

    def test_later_president_cannot_see_an_earlier_peek(self):
        president = self.open_turn(5, 3)
        self.assertEqual(president.post("/lobbies/test/executive/peek").status_code, 200)
        successor = self.game.presidential_candidate_id
        self.game.last_elected_president_id = successor
        self.game.phase = PHASE.EXECACTION
        self.game.num_fascist = 4
        self.assertNotIn("president_peek", self.clients[successor].get("/lobbies/test/state").get_json())

    def investigate_hitler(self):
        president = self.open_turn(7, 2)
        target = next(i for i, p in self.game.players.items() if p.role == ROLE.HITLER)
        response = president.post("/lobbies/test/executive/investigate", json={"id": target})
        self.assertEqual(response.status_code, 200)
        return target, response.get_json()

    def test_investigation_returns_party_to_president(self):
        _, result = self.investigate_hitler()
        self.assertEqual(result.get("party"), "FASCIST")

    def test_public_investigation_history_identifies_target_only(self):
        target, _ = self.investigate_hitler()
        response = self.clients[target].get("/lobbies/test/state")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["investigated_players"], [{"id": target, "name": str(target)}])

    def test_execution_updates_public_alive_status(self):
        president = self.open_turn(5, 4)
        target = next(i for i, p in self.game.players.items() if i != self.president and p.role == ROLE.LIBERAL)
        response = president.post("/lobbies/test/executive/execute", json={"id": target})
        self.assertEqual(response.status_code, 200)
        roster = self.clients[target].get("/lobbies/test/state").get_json()["players"]
        self.assertEqual(roster[target], {"id": target, "name": str(target), "is_alive": False})

    def test_special_election_announces_appointed_candidate(self):
        president = self.open_turn(7, 3)
        target = (self.president + 2) % 7
        response = president.post("/lobbies/test/executive/special-election", json={"id": target})
        self.assertEqual(response.status_code, 200)
        view = self.clients[target].get("/lobbies/test/state").get_json()
        self.assertEqual(view["phase"], "NOMINATION")
        self.assertEqual(view["pres_candidate_id"], target)

    def test_observer_sees_liberal_win_after_execution(self):
        president = self.open_turn(5, 4)
        self.game.num_liberal = 2
        target = next(i for i, p in self.game.players.items() if p.role == ROLE.HITLER)
        self.assertEqual(president.post("/lobbies/test/executive/execute", json={"id": target}).status_code, 200)
        response = self.clients[target].get("/lobbies/test/state")
        self.assertEqual(response.status_code, 200)
        view = response.get_json()
        self.assertEqual((view["phase"], view["winner"]), ("ENDGAMELIB", "LIBERAL"))
        self.assertEqual((view["num_liberal"], view["num_fascist"]), (2, 4))

    def test_fascist_win_is_visible_after_hitler_election(self):
        president = self.open_turn(7, 3)
        target = next(i for i, p in self.game.players.items() if p.role == ROLE.HITLER)
        candidate = next(i for i in self.game.players if i not in (self.president, target))
        self.assertEqual(president.post("/lobbies/test/executive/special-election", json={"id": candidate}).status_code, 200)
        self.assertEqual(self.clients[candidate].post("/lobbies/test/nominate", json={"id": target}).status_code, 200)
        for client in self.clients:
            self.assertEqual(client.post("/lobbies/test/vote", json={"vote": True}).status_code, 200)
        response = president.get("/lobbies/test/state")
        self.assertEqual(response.status_code, 200)
        view = response.get_json()
        self.assertEqual((view["phase"], view["winner"]), ("ENDGAMEFASC", "FASCIST"))
        self.assertEqual((view["num_liberal"], view["num_fascist"]), (0, 3))
