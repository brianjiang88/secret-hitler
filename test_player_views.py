import unittest

from game_state import GameState
from player import Player, ROLE


class PlayerViewTests(unittest.TestCase):
    def setUp(self):
        self.game = GameState()
        names = ("Ada", "Ben", "Cam", "Dee", "Eli", "Fay", "Gus")
        self.roster = [{"id": i, "name": name} for i, name in enumerate(names)]
        for name in names:
            self.game.join_player(Player(name))

    def test_lobby_view_contains_only_public_information(self):
        self.assertEqual(self.game.view_for(0), {"phase": "LOBBY", "your_player_id": 0, "players": [dict(p, is_alive=None) for p in self.roster],
             "num_liberal": 0, "num_fascist": 0, "investigated_players": [], "is_host": True, "role": "",
             "last_election_result": None, "election_tracker": 0})

    def test_role_reveal_shares_roster_but_keeps_reveals_personal(self):
        self.game.start_game()
        for role, message in [(ROLE.LIBERAL, "You are a Liberal."), (ROLE.HITLER, "You are Hitler.")]:
            with self.subTest(role=role):
                viewer = next(i for i, p in self.game.players.items() if p.role == role)
                self.assertEqual(
                    self.game.view_for(viewer),
                    {"phase": "ROLE_REVEAL", "your_player_id": viewer, "players": [dict(p, is_alive=True) for p in self.roster],
                     "num_liberal": 0, "num_fascist": 0, "investigated_players": [], "role": message,
                     "is_host": viewer == 0, "last_election_result": None, "election_tracker": 0},
                )

    def test_public_result_changes_only_when_the_final_ballot_arrives(self):
        self.game.start_game()
        players = list(self.game.players)
        for viewer in players:
            self.game.role_acknowledgement(viewer)

        previous_result = None
        for ja_count, next_phase in [(3, "NOMINATION"), (4, "LEGISLATION")]:
            president = self.game.presidential_candidate_id
            nominee = self.game.view_for(president)["eligible_chancellors"][0]
            self.game.nominate_chancellor(president, nominee)
            ballots = [{"player_id": pid, "vote": i < ja_count} for i, pid in enumerate(players)]
            for ballot in ballots[:-1]:
                self.game.submit_vote(ballot["player_id"], ballot["vote"])

            for viewer in players:
                view = self.game.view_for(viewer)
                self.assertEqual(view["phase"], "VOTING")
                self.assertCountEqual(view["voted"], players[:-1])
                self.assertEqual(view["last_election_result"], previous_result)

            final = ballots[-1]
            self.game.submit_vote(final["player_id"], final["vote"])
            previous_result = {
                "presidential_candidate_id": president, "chancellor_nominee_id": nominee,
                "passed": ja_count == 4, "ballots": ballots,
            }
            for viewer in players:
                view = self.game.view_for(viewer)
                self.assertEqual(view["phase"], next_phase)
                self.assertEqual(view["last_election_result"], previous_result)

    def test_unknown_player_cannot_request_a_reveal(self):
        self.game.start_game()
        with self.assertRaises(ValueError):
            self.game.view_for(99)
