import unittest
from collections import deque

from election import Election
from game_state import GameState
from player import Player, ROLE
from policies import Decks, POLICY


class ElectionTests(unittest.TestCase):
    def setUp(self):
        players = {seat: Player(str(seat)) for seat in range(6)}
        for player in players.values():
            player.set_role(ROLE.LIBERAL)
        self.election = Election(players)

    def test_duplicate_ballot_preserves_original_no_vote(self):
        self.election.cast_vote(0, False)
        with self.assertRaises(ValueError):
            self.election.cast_vote(0, True)
        self.assertEqual(self.election.ballots, {0: False})

    def test_tie_fails_only_after_final_vote(self):
        for seat, ballot in enumerate([True, False, True, False, True]):
            self.election.cast_vote(seat, ballot)
        with self.assertRaises(ValueError):
            self.election.voting_result()
        self.election.cast_vote(5, False)
        self.assertIs(self.election.voting_result(), False)

    def test_eliminated_player_cannot_vote_and_is_not_counted(self):
        self.election.players[5].execute()
        with self.assertRaises(ValueError):
            self.election.cast_vote(5, False)
        for seat in range(5):
            self.election.cast_vote(seat, seat < 3)
        self.assertIs(self.election.voting_result(), True)


class DeckTests(unittest.TestCase):
    def test_peek_preserves_the_next_draw_and_its_order(self):
        decks = Decks()
        expected = (POLICY.FASCIST, POLICY.LIBERAL, POLICY.FASCIST)
        decks.policy_deck = deque([*expected, POLICY.LIBERAL])
        self.assertEqual(decks.president_peeks(), expected)
        self.assertEqual(decks.president_draws(), expected)
        self.assertEqual(list(decks.policy_deck), [POLICY.LIBERAL])

    def test_chaos_draw_reshuffles_when_two_cards_remain(self):
        decks = Decks()
        decks.policy_deck = deque([POLICY.LIBERAL, POLICY.FASCIST, POLICY.FASCIST])
        decks.discard_deck = [POLICY.LIBERAL, POLICY.FASCIST]
        self.assertEqual(decks.chaos_draw(), POLICY.LIBERAL)
        self.assertCountEqual(decks.policy_deck, [POLICY.LIBERAL] + [POLICY.FASCIST] * 3)
        self.assertEqual(decks.discard_deck, [])

    def test_chaos_draw_preserves_order_when_three_cards_remain(self):
        decks = Decks()
        remaining = [POLICY.FASCIST, POLICY.LIBERAL, POLICY.FASCIST]
        decks.policy_deck = deque([POLICY.LIBERAL, *remaining])
        decks.discard_deck = [POLICY.LIBERAL]
        self.assertEqual(decks.chaos_draw(), POLICY.LIBERAL)
        self.assertEqual(list(decks.policy_deck), remaining)
        self.assertEqual(decks.discard_deck, [POLICY.LIBERAL])


class RotationTests(unittest.TestCase):
    def test_rotation_from_eliminated_seat_wraps_and_skips_eliminated_successor(self):
        game = GameState()
        for name in ("Ada", "Ben", "Cam", "Dee", "Eli"):
            game.join_player(Player(name))
        game.start_game()
        game.players[4].execute()
        game.players[0].execute()
        self.assertEqual(game.next_president(4), 1)
