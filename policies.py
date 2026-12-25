from enum import Enum
import random
from collections import deque

class POLICY(Enum):
    LIBERAL = 0
    FASCIST = 1

class Decks():

    def __init__(self):
        self.policy_deck = deque([POLICY.LIBERAL for _ in range(6)] + [POLICY.FASCIST for _ in range(11)])
        random.shuffle(self.policy_deck)
        self.discard_deck = []

    def president_draws(self):
        if len(self.policy_deck) < 3:
            self.reshuffle_deck()
            if len(self.policy_deck) < 3:
                raise ValueError("Something went wrong, there aren't enough policy cards left.")
        return self.policy_deck.popleft(), self.policy_deck.popleft(), self.policy_deck.popleft()

    def president_peeks(self): # presidential power if game advances to this stage.
        if len(self.policy_deck) < 3:
            self.reshuffle_deck()
            if len(self.policy_deck) < 3:
                raise ValueError("Something went wrong, there aren't enough policy cards left.")
        return self.policy_deck[0], self.policy_deck[1], self.policy_deck[2]

    def chaos_draw(self):
        if len(self.policy_deck) == 0:
            self.reshuffle_deck()
            if len(self.policy_deck) == 0:
                raise ValueError("Something went wrong, there aren't enough policy cards left.")
        enacted_policy = self.policy_deck.popleft()
        if len(self.policy_deck) < 3:
            self.reshuffle_deck()
        return enacted_policy
    
    def president_discards(self, card):
        self.discard_deck.append(card)

    def chancellor_discards(self, *cards): # either 1 or 2 depending on veto power
        for card in cards:
            self.discard_deck.append(card)

    def reshuffle_deck(self):
        for card in self.discard_deck:
            self.policy_deck.append(card)
        random.shuffle(self.policy_deck)
        self.discard_deck = []