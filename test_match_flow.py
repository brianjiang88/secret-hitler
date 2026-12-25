import unittest
from game_state import GameState, PHASE
from player import Player, ROLE
from policies import POLICY

class TestMatchFlow(unittest.TestCase):
    def setUp(self):
        self.game = GameState()

    def test_new_game_starts_in_lobby(self):
        self.assertEqual(self.game.phase, PHASE.LOBBY)

    def test_all_nein_reaches_game_over(self):
        for name in ("Ada", "Ben", "Cam", "Dee", "Eli"):
            self.game.join_player(Player(name))

        self.game.start_game()
        for player_id in self.game.players:
            self.game.role_acknowledgement(player_id)

        while self.game.phase == PHASE.NOMINATION:
            president = self.game.presidential_candidate_id
            nominee = next(pid for pid in self.game.players if pid != president)
            self.game.nominate_chancellor(president, nominee)
            for voter in self.game.players:
                self.game.submit_vote(voter, False)
            print(self.game.phase.name, self.game.election_tracker, self.game.num_liberal, self.game.num_fascist)

        self.assertIn(self.game.phase, (PHASE.ENDGAMELIB, PHASE.ENDGAMEFASC))

    def test_all_ja_enters_legislation(self):
        for name in ("Ada", "Ben", "Cam", "Dee", "Eli"):
            self.game.join_player(Player(name))

        self.game.start_game()
        for player_id in self.game.players:
            self.game.role_acknowledgement(player_id)
        president = self.game.presidential_candidate_id
        nominee = next(pid for pid in self.game.players if pid != president)
        self.game.nominate_chancellor(president, nominee)
        voters = list(self.game.players)
        for voter in voters[:-1]:
            self.game.submit_vote(voter, True)
        self.assertEqual(self.game.phase, PHASE.VOTING)

        self.game.submit_vote(voters[-1], True)
        self.assertEqual(self.game.phase, PHASE.LEGISLATION)

        hand = self.game.president_draws(president)
        self.game.president_proposes_to_chancellor(president, hand[0])
        self.game.chancellor_enacts_policy(nominee, hand[1])

        self.assertEqual(self.game.num_liberal + self.game.num_fascist, 1)
        self.assertCountEqual(self.game.decks.discard_deck, [hand[0], hand[2]])
        self.assertEqual(self.game.phase, PHASE.NOMINATION)
        self.assertEqual(self.game.presidential_candidate_id, (president + 1) % 5)

    def test_accepted_veto_at_tracker_two_triggers_chaos(self):
        game = self.game
        for seat in range(5):
            game.join_player(Player(str(seat)))
        game.start_game()
        for seat in game.players:
            game.role_acknowledgement(seat)

        game.election_tracker = 2
        game.num_fascist = 5
        # Five Fascist policies are on the board. The fourth draw card is for chaos.
        game.decks.policy_deck.clear()
        game.decks.policy_deck.extend([POLICY.LIBERAL] * 3 + [POLICY.FASCIST] * 6
                                      + [POLICY.LIBERAL] * 3)
        president = game.presidential_candidate_id
        nominee = next(seat for seat, player in game.players.items()
                       if seat != president and player.role != ROLE.HITLER)
        game.nominate_chancellor(president, nominee)
        for seat in game.players:
            game.submit_vote(seat, True)
        self.assertEqual(game.election_tracker, 2)

        hand = game.president_draws(president)
        game.president_proposes_to_chancellor(president, hand[0])
        game.chancellor_request_veto(nominee)
        game.president_respond_veto(president, True)

        self.assertEqual(game.num_fascist, 6)
        self.assertEqual(game.election_tracker, 0)
        self.assertEqual(game.phase, PHASE.ENDGAMEFASC)

    def test_special_election_resumes_rotation_once(self):
        game = self.game
        for seat in range(7):
            game.join_player(Player(str(seat)))
        game.start_game()
        # Begin at the executive action granted to seat 0.
        game.phase = PHASE.EXECACTION
        game.num_fascist = 3
        game.presidential_candidate_id = game.last_elected_president_id = 0
        game.last_elected_chancellor_id = 4
        game.presidential_special_election(0, 1)
        self.assertEqual(game.presidential_candidate_id, 1)

        for expected_next in (1, 2):
            game.nominate_chancellor(1, 3)
            for seat in game.players:
                game.submit_vote(seat, False)
            self.assertEqual(game.phase, PHASE.NOMINATION)
            self.assertEqual(game.presidential_candidate_id, expected_next)
            self.assertIsNone(game.resume_rotation_after_id)
