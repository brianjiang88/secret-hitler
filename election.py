from player import Player, ROLE

class Election:

    def __init__(self, players):
        self.players = players
        self.ballots = {}

    def living_player_count(self):
        return sum(1 for player in self.players.values() if player.is_alive)

    def is_complete(self):
        return self.living_player_count() == len(self.ballots)

    def voting_result(self):
        """
        Function to decide whether an election passes.
        Input: votes (list of boolean values) - True corresponds to "Ja", False corresponds to "Nein".
        Output: True if the election passes (more "Ja" than "Nein"), False otherwise
        """
        if not self.is_complete():
            raise ValueError("Voting has not concluded. Be patient!")
        ja_votes = sum(1 for vote in self.ballots.values() if vote)
        nein_votes = self.living_player_count() - ja_votes
        return ja_votes > nein_votes

    def cast_vote(self, id, vote: bool):
        if not self.players[id].is_alive:
            raise ValueError("Player is dead and cannot vote.")
        if id in self.ballots:
            raise ValueError("Player has already voted.")
        self.ballots[id] = vote
        
        

