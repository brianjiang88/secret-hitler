from enum import Enum
import random
from player import Player, ROLE
from election import Election
from policies import Decks, POLICY
# from collections import defaultdict

class PHASE(Enum):
    LOBBY = 0
    ROLE_REVEAL = 1
    NOMINATION = 2 
    VOTING = 3
    LEGISLATION = 4
    EXECACTION = 5
    ENDGAMELIB = 6
    ENDGAMEFASC = 7

class PresidentialPower(Enum):
    POLICY_PEEK = "POLICY_PEEK"
    INVESTIGATE_LOYALTY = "INVESTIGATE_LOYALTY"
    SPECIAL_ELECTION = "SPECIAL_ELECTION"
    EXECUTION = "EXECUTION"


class VETO(Enum):
    NOT_REQUESTED = 0
    PENDING = 1
    DECLINED = 2


class GameState:

    def __init__(self, phase=PHASE.LOBBY):
        # globally relevant fields
        self.phase = phase
        self.players = {}
        self.next_player_id = 0
        self.election_tracker = 0
        self.decks = Decks()
        self.last_elected_president_id = None
        self.last_elected_chancellor_id = None
        self.num_liberal = 0
        self.num_fascist = 0
        # role_reveal fields
        self.acknowledged_ids = set()
        # nomination fields
        self.presidential_candidate_id = None
        self.chancellor_nominee_id = None
        # voting fields
        self.current_election = None
        self.last_election_result = None
        # legislative fields
        self.president_draw = None
        self.president_proposal = None
        # veto field
        self.veto_status = VETO.NOT_REQUESTED
        # executive action fields
        self.president_peek = None
        self.investigated_players = []
        self.resume_rotation_after_id = None

    def join_player(self, player: Player):
        if self.phase != PHASE.LOBBY:
            raise ValueError("Game in progress, unable to join.")
        if any(player.name == other.name for other in self.players.values()):
            raise ValueError("Player name already exists in the lobby. Try a different name.")
        self.players[self.next_player_id] = player
        self.next_player_id += 1
        return self.next_player_id - 1

    def host_id(self):
        return next(iter(self.players), None)

    def view_for(self, player_id):
        if player_id not in self.players:
            raise ValueError("Player not in lobby.")
        view = {
            "phase": self.phase.name,
            "your_player_id": player_id,
            "players": [
                {"id": pid, "name": player.name, "is_alive": player.is_alive}
                for pid, player in self.players.items()
            ],
            "investigated_players": [
                {"id": pid, "name": self.players[pid].name}
                for pid in self.investigated_players
            ],
            "num_liberal": self.num_liberal,
            "num_fascist": self.num_fascist,
            "is_host": player_id == self.host_id(),
            "role": self.role_reveal_for(player_id) if self.phase != PHASE.LOBBY else "",
            "last_election_result": self.last_election_result,
            "election_tracker": self.election_tracker,
        }
        match self.phase:
            case PHASE.LOBBY | PHASE.ROLE_REVEAL:
                return view
            case PHASE.NOMINATION:
                view["pres_candidate_id"] = self.presidential_candidate_id
                if player_id == view["pres_candidate_id"]:
                    view["eligible_chancellors"] = []
                    for id in self.players:
                        if self._check_chancellor_eligibility(player_id, id):
                            view["eligible_chancellors"].append(id) 
                return view
            case PHASE.VOTING:
                view["pres_candidate_id"] = self.presidential_candidate_id
                view["chancellor_nominee_id"] = self.chancellor_nominee_id
                view["voted"] = [pid for pid in self.current_election.ballots]
                return view
            case PHASE.LEGISLATION:
                view["president_id"] = self.last_elected_president_id
                view["chancellor_id"] = self.last_elected_chancellor_id
                view["has_drawn"] = self.president_draw is not None or self.president_proposal is not None
                view["has_proposed"] = self.president_proposal is not None
                if player_id == view["president_id"] and self.president_draw is not None:
                    view["president_draw"] = [card.name for card in self.president_draw] 
                if player_id == view["chancellor_id"] and self.president_proposal is not None:
                    view["president_proposal"] = [card.name for card in self.president_proposal]
                view["veto_status"] = self.veto_status.name
                return view
                # raise NotImplementedError("Legislation state view not implemented yet.")
            case PHASE.EXECACTION:
                view["president_id"] = self.last_elected_president_id
                view["chancellor_id"] = self.last_elected_chancellor_id
                view["presidential_power"] = self.pending_power.name
                if player_id == view["president_id"]:
                    view["eligible_target_ids"] = [pid for pid in self.players if self._valid_target(player_id, pid, self.pending_power)]
                return view
            case PHASE.ENDGAMELIB:
                for entry in view["players"]:
                    player = self.players[entry["id"]]
                    entry["role"] = player.role.name
                view["you_won"] = self.players[player_id].role == ROLE.LIBERAL
                view["winner"] = "LIBERAL"
                return view
            case PHASE.ENDGAMEFASC:
                for entry in view["players"]:
                    player = self.players[entry["id"]]
                    entry["role"] = player.role.name
                view["you_won"] = self.players[player_id].role in (ROLE.FASCIST, ROLE.HITLER)
                view["winner"] = "FASCIST"
                return view

    def can_start(self):
        return self.phase == PHASE.LOBBY and 5 <= len(self.players) <= 10

    def _assign_roles(self):
        if self.phase != PHASE.LOBBY:
            raise ValueError("Now is not the time to assign roles!")
        num_players = len(self.players)
        lib_start_idx = 1
        shuffled_ids = list(self.players.keys())
        random.shuffle(shuffled_ids)
        self.players[shuffled_ids[0]].set_role(ROLE.HITLER)
        if num_players >= 5:
            self.players[shuffled_ids[lib_start_idx]].set_role(ROLE.FASCIST)
            lib_start_idx += 1
        if num_players >= 7:
            self.players[shuffled_ids[lib_start_idx]].set_role(ROLE.FASCIST)
            lib_start_idx += 1
        if num_players >= 9:
            self.players[shuffled_ids[lib_start_idx]].set_role(ROLE.FASCIST)
            lib_start_idx += 1
        for i in range(lib_start_idx, num_players):
            self.players[shuffled_ids[i]].set_role(ROLE.LIBERAL)

    def start_game(self):
        if self.can_start():
            self._assign_roles()
            self.phase = PHASE.ROLE_REVEAL
        else:
            raise ValueError("Starting requires an open lobby with 5-10 players.")

    def role_reveal_for(self, player_id):
        if self.phase == PHASE.LOBBY:
            raise ValueError("Waiting for players; roles not assigned yet.")
        if self.players[player_id].role is None:
            raise ValueError("No role assigned yet.")
        if self.players[player_id].role == ROLE.LIBERAL:
            return "You are a Liberal."
        else:
            fascist_ids, hitler_id = [], -1
            for id in self.players:
                if id != player_id:
                    if self.players[id].role == ROLE.FASCIST:
                        fascist_ids.append(id)
                    if self.players[id].role == ROLE.HITLER:
                        hitler_id = id
            if self.players[player_id].role == ROLE.FASCIST:
                message = [f"You are a fascist."]
                for id in fascist_ids:
                    message.append(f"{self.players[id].name} is a Fascist.")
                message.append(f"{self.players[hitler_id].name} is Hitler.")
                return "\n".join(message)
            if self.players[player_id].role == ROLE.HITLER:
                if len(self.players) == 5 or len(self.players) == 6:
                    return f"You are Hitler. {self.players[fascist_ids[0]].name} is a fascist."
                else:
                    return "You are Hitler."

    def role_acknowledgement(self, player_id):
        if self.phase != PHASE.ROLE_REVEAL:
            raise ValueError("Function call is ill-defined.")
        if player_id not in self.players:
            raise ValueError("Player ID does not exist in this game.")
        self.acknowledged_ids.add(player_id)
        if self.acknowledged_ids == self.players.keys():
            self.presidential_candidate_id = random.choice(list(self.players.keys()))
            self.phase = PHASE.NOMINATION

    def living_player_count(self):
        return sum(1 for player in self.players.values() if player.is_alive)

    def _check_chancellor_eligibility(self, actor_id, nominee_id):
        if nominee_id not in self.players:
            return False
        if actor_id == nominee_id:
            return False
        if self.last_elected_chancellor_id == nominee_id:
            return False
        if self.living_player_count() > 5 and self.last_elected_president_id == nominee_id:
            return False
        return self.players[nominee_id].is_alive
        
    def nominate_chancellor(self, actor_id, nominee_id):
        if self.phase != PHASE.NOMINATION:
            raise ValueError("Now is not the time to nominate a Chancellor.")
        if self.presidential_candidate_id != actor_id:
            raise ValueError("Actor is not the presidential candidate; does not have the authority to nominate a Chancellor.")
        if not self._check_chancellor_eligibility(actor_id, nominee_id):
            raise ValueError("This is an invalid Chancellor nominee.")
        self.chancellor_nominee_id = nominee_id
        self.current_election = Election(self.players)
        self.phase = PHASE.VOTING

    def submit_vote(self, player_id, vote):
        if self.phase != PHASE.VOTING:
            raise ValueError("Now is not the time to vote.")
        self.current_election.cast_vote(player_id, vote)
        if not self.current_election.is_complete():
            return
        ja = self.current_election.voting_result()
        self.last_election_result = {
            "presidential_candidate_id": self.presidential_candidate_id,
            "chancellor_nominee_id": self.chancellor_nominee_id,
            "passed": ja,
            "ballots": [ {"player_id": pid, "vote": vote} for pid, vote in self.current_election.ballots.items()]
        }
        if ja:
            self._election_passed()
        else:
            self._election_failed()

    def next_president(self, current_president_id):
        seat_ids = list(self.players)
        idx = seat_ids.index(current_president_id)
        while not self.players[seat_ids[(idx + 1) % len(seat_ids)]].is_alive:
            idx += 1
        return seat_ids[(idx + 1) % len(seat_ids)]
        
    def _run_chaos(self):
        chaos_draw = self.decks.chaos_draw()
        if chaos_draw == POLICY.LIBERAL:
            self.num_liberal += 1 
        else:
            self.num_fascist += 1
        self.last_elected_president_id = None
        self.last_elected_chancellor_id = None
        self.election_tracker = 0

    def _start_next_regular_nomination(self):
        if self.resume_rotation_after_id is not None:
            self.presidential_candidate_id = self.resume_rotation_after_id
            self.resume_rotation_after_id = None
        self.presidential_candidate_id = self.next_president(self.presidential_candidate_id)
        self.chancellor_nominee_id = None
        self.phase = PHASE.NOMINATION
        

    def _election_failed(self):
        self.election_tracker += 1
        if self.election_tracker == 3:
            self._run_chaos()
            if self._check_endgame():
                return
            # raise NotImplementedError("Chaos is not implemented yet.")
        self._start_next_regular_nomination()

    def _election_passed(self):
        self.last_elected_president_id = self.presidential_candidate_id
        self.last_elected_chancellor_id = self.chancellor_nominee_id
        if self._check_endgame():
            return
        if self.num_fascist >= 3 and self.players[self.chancellor_nominee_id].role == ROLE.HITLER:
            self.phase = PHASE.ENDGAMEFASC
            return
        self.phase = PHASE.LEGISLATION

    def president_draws(self, actor_id):
        if self.phase != PHASE.LEGISLATION:
            raise ValueError("Now is not the time to draw policy cards.")
        if actor_id != self.last_elected_president_id:
            raise ValueError("Actor is not the president, cannot draw policy cards.")
        if self.president_proposal is not None:
            raise ValueError("The Chancellor is currently enacting a policy, we're overwhelming the government!")
        if self.president_draw is not None:
            raise ValueError("The President already has policy cards, cannot draw more.")
        self.president_draw = self.decks.president_draws()
        return self.president_draw

    def president_proposes_to_chancellor(self, actor_id, card):
        if self.phase != PHASE.LEGISLATION:
            raise ValueError("Now is not the time to draw policy cards.")
        if actor_id != self.last_elected_president_id:
            raise ValueError("Actor is not the President, cannot draw policy cards.")
        if self.president_draw is None:
            raise ValueError("President currently does not have any policy cards to propose.")
        if card not in self.president_draw:
            raise ValueError("President attempted to discard a card they did not draw.")
        self.decks.president_discards(card)
        if card == self.president_draw[0]:
            self.president_proposal = self.president_draw[1], self.president_draw[2]
        elif card == self.president_draw[1]:
            self.president_proposal = self.president_draw[0], self.president_draw[2]
        elif card == self.president_draw[2]:
            self.president_proposal = self.president_draw[0], self.president_draw[1]
        self.president_draw = None

    def chancellor_request_veto(self, actor_id):
        if self.phase != PHASE.LEGISLATION:
            raise ValueError("Now is not the time to request a veto.")
        if actor_id != self.last_elected_chancellor_id:
            raise ValueError("Actor is not the Chancellor, and may not request a veto.")
        if self.num_fascist < 5:
            raise ValueError("Not enough enacted Fascist policies, veto power is locked.")
        if self.veto_status != VETO.NOT_REQUESTED:
            raise ValueError("Veto has already been requested.")
        if self.president_proposal is None:
            raise ValueError("The Chancellor does not have a proposal to veto.")
        self.veto_status = VETO.PENDING

    def president_respond_veto(self, actor_id, accept: bool):
        if self.phase != PHASE.LEGISLATION:
            raise ValueError("Now is not the time to respond to a veto.")
        if actor_id != self.last_elected_president_id:
            raise ValueError("Actor is not the President, and may not respond to a veto.")
        if self.num_fascist < 5:
            raise ValueError("Not enough enacted Fascist policies, veto power is locked.")
        if self.veto_status != VETO.PENDING:
            raise ValueError("No veto to accept or deny.")
        if accept:
            self.decks.chancellor_discards(*self.president_proposal)
            self.president_proposal = None
            self.election_tracker += 1
            if self.election_tracker == 3:
                self._run_chaos()
                if self._check_endgame():
                    return
            self.veto_status = VETO.NOT_REQUESTED
            self._start_next_regular_nomination()
        else:
            self.veto_status = VETO.DECLINED

    def chancellor_enacts_policy(self, actor_id, card):
        if self.phase != PHASE.LEGISLATION:
            raise ValueError("Now is not the time to enact policies.")
        if actor_id != self.last_elected_chancellor_id:
            raise ValueError("Actor is not the Chancellor, and may not enact policies.")
        if self.president_proposal is None or card not in self.president_proposal:
            raise ValueError("Chancellor attempted to enact a policy not in the proposal, or they have not received a proposal yet.")
        if self.veto_status == VETO.PENDING:
            raise ValueError("Waiting on the veto result from the President.")
        if card == POLICY.LIBERAL:
            self.num_liberal += 1
        else:
            self.num_fascist += 1
        if card == self.president_proposal[0]:
            self.decks.chancellor_discards(self.president_proposal[1])
        elif card == self.president_proposal[1]:
            self.decks.chancellor_discards(self.president_proposal[0])
        self.president_proposal = None
        self.election_tracker = 0
        self.veto_status = VETO.NOT_REQUESTED
        if self._check_endgame():
            return
        if card == POLICY.FASCIST and self._board_power() is not None:
            self.phase = PHASE.EXECACTION
        else:
            self._start_next_regular_nomination()

    def _board_power(self):
        player_count = len(self.players)
        if self.num_fascist in (4, 5):
            return PresidentialPower.EXECUTION
        if self.num_fascist == 3:
            if player_count <= 6:
                return PresidentialPower.POLICY_PEEK
            return PresidentialPower.SPECIAL_ELECTION
        if (self.num_fascist == 2 and player_count >= 7
                or self.num_fascist == 1 and player_count >= 9):
            return PresidentialPower.INVESTIGATE_LOYALTY
        return None

    @property
    def pending_power(self):
        if self.phase == PHASE.EXECACTION:
            return self._board_power()
        return None

    def presidential_peek(self, actor_id):
        if self.pending_power != PresidentialPower.POLICY_PEEK:
            raise ValueError("This is the incorrect presidential power to exercise.")
        if actor_id != self.last_elected_president_id:
            raise ValueError("Actor is not the President and does not have the authority to exercise presidential powers.")
        self.president_peek = self.decks.president_peeks()
        self._start_next_regular_nomination()
        return self.president_peek

    def _validate_target(self, actor_id, target_id, power):
        if power == PresidentialPower.EXECUTION:
            if target_id not in self.players:
                raise ValueError("Invalid execution target; player not in lobby.")
            if not self.players[target_id].is_alive:
                raise ValueError("Invalid execution target; player is already dead.")
            if actor_id == target_id:
                # HOUSE RULE: disallow suicides.
                raise ValueError("Invalid execution target; the President cannot commit suicide. Choose another living player.")
            return
        if power == PresidentialPower.INVESTIGATE_LOYALTY:
            if target_id not in self.players:
                raise ValueError("Invalid investigation target; player not in lobby.")
            if target_id in self.investigated_players:
                raise ValueError("Invalid investigation target; player has already been investigated.")
            if actor_id == target_id:
                # HOUSE RULE: disallow self investigation.
                raise ValueError("Invalid investigation target; the President cannot investigate themselves. Choose another living player.")
            return
        if power == PresidentialPower.SPECIAL_ELECTION:
            if target_id not in self.players:
                raise ValueError("Invalid appointment; targeted player not in lobby.")
            if not self.players[target_id].is_alive:
                raise ValueError("Invalid appointment; targeted player is dead.")
            if actor_id == target_id:
                raise ValueError("Invalid appointment; President cannot appoint themselves.")
            return
        raise ValueError("This power does not accept a target.")

    def _valid_target(self, actor_id, target_id, power):
        try:
            self._validate_target(actor_id, target_id, power)
        except ValueError:
            return False
        return True

    def presidential_execute(self, actor_id, target_id):
        if self.pending_power != PresidentialPower.EXECUTION:
            raise ValueError("This is the incorrect presidential power to exercise.")
        if actor_id != self.last_elected_president_id:
            raise ValueError("Actor is not the President and does not have the authority to exercise presidential powers.")
        self._validate_target(actor_id, target_id, PresidentialPower.EXECUTION)
        self.players[target_id].execute()
        if self._check_endgame():
            return
        self._start_next_regular_nomination()

    def presidential_investigate(self, actor_id, target_id):
        if self.pending_power != PresidentialPower.INVESTIGATE_LOYALTY:
            raise ValueError("This is the incorrect presidential power to exercise.")
        if actor_id != self.last_elected_president_id:
            raise ValueError("Actor is not the President and does not have the authority to exercise presidential powers.")
        self._validate_target(actor_id, target_id, PresidentialPower.INVESTIGATE_LOYALTY)
        self.investigated_players.append(target_id)
        self._start_next_regular_nomination()
        if self.players[target_id].role == ROLE.LIBERAL:
            return ROLE.LIBERAL
        else:
            return ROLE.FASCIST
        
    def presidential_special_election(self, actor_id, target_id):
        if self.pending_power != PresidentialPower.SPECIAL_ELECTION:
            raise ValueError("This is the incorrect presidential power to exercise.")
        if actor_id != self.last_elected_president_id:
            raise ValueError("Actor is not the President and does not have the authority to exercise presidential powers.")
        self._validate_target(actor_id, target_id, PresidentialPower.SPECIAL_ELECTION)
        self.resume_rotation_after_id = actor_id
        self.presidential_candidate_id = target_id
        self.chancellor_nominee_id = None
        self.phase = PHASE.NOMINATION


    def _check_endgame(self):
        hitler = next(player for player in self.players.values() if player.role == ROLE.HITLER)
        if self.num_liberal == 5 or not hitler.is_alive:
            self.phase = PHASE.ENDGAMELIB
        elif self.num_fascist == 6:
            self.phase = PHASE.ENDGAMEFASC
        if self.phase == PHASE.ENDGAMELIB or self.phase == PHASE.ENDGAMEFASC:
            return True
        return False
