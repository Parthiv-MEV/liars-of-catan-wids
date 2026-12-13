"""Tests for trade injection and validation in the game loop."""

from __future__ import annotations

import random

from catanatron.models.enums import RESOURCES, ActionPrompt
from catanatron.state_functions import get_player_freqdeck

from liars.agent import Agent, TradeOffer
from liars.game_loop import GameConfig, LiarsGame, play_game, true_hands
from liars.view import my_hand
from tests.conftest import COLORS, ScriptedAgent, advance_to_main_phase, set_hand

EMPTY = {r: 0 for r in RESOURCES}


def hand(lg, color):
    return dict(zip(RESOURCES, get_player_freqdeck(lg.game.state, color)))


def setup_trade(lg, by_color, seat=0):
    """Advance to `seat`'s main phase and give everyone a known hand. Returns (offerer, others)."""
    advance_to_main_phase(lg, seat)
    colors = list(lg.game.state.colors)
    for c in colors:
        set_hand(lg.game, c, {"WOOD": 2, "ORE": 2})
    offerer = colors[seat]
    return offerer, [c for c in colors if c != offerer]


# ----- TradeOffer ----------------------------------------------------------------------


def test_trade_offer_round_trip():
    offer = TradeOffer(give={"WHEAT": 2}, want={"ORE": 1})
    assert offer.to_tuple() == (0, 0, 0, 2, 0, 0, 0, 0, 0, 1)
    assert TradeOffer.from_tuple(offer.to_tuple()) == offer
    assert offer.problems() == []


def test_trade_offer_problems():
    assert TradeOffer({"WOOD": 1}, {"WOOD": 1}).problems()  # same resource on both sides
    assert TradeOffer({}, {"ORE": 1}).problems()  # gives nothing
    assert TradeOffer({"GOLD": 1}, {"ORE": 1}).problems()  # unknown resource
    assert TradeOffer({"WOOD": -1}, {"ORE": 1}).problems()  # negative
    assert TradeOffer({"WOOD": 1.5}, {"ORE": 1}).problems()  # not an int
    assert TradeOffer("wood", {"ORE": 1}).problems()  # not a dict


# ----- The required trade scenarios -------------------------------------------------------


def test_valid_trade(scripted_game):
    lg, agents = scripted_game
    offerer, others = setup_trade(lg, agents)
    agents[others[1]].accept = True

    trade = lg.resolve_offer(offerer, TradeOffer({"WOOD": 1}, {"ORE": 1}))

    assert trade["outcome"] == "completed"
    assert trade["partner"] == others[1].value
    assert hand(lg, offerer) == {**EMPTY, "WOOD": 1, "ORE": 3}
    assert hand(lg, others[1]) == {**EMPTY, "WOOD": 3, "ORE": 1}
    assert hand(lg, others[0]) == {**EMPTY, "WOOD": 2, "ORE": 2}
    # back to the offerer's normal turn
    assert lg.game.state.current_prompt == ActionPrompt.PLAY_TURN
    assert lg.game.state.current_color() == offerer
    assert not lg.game.state.is_resolving_trade


def test_everyone_rejects(scripted_game):
    lg, agents = scripted_game
    offerer, others = setup_trade(lg, agents)
    before = true_hands(lg.game)

    trade = lg.resolve_offer(offerer, TradeOffer({"WOOD": 1}, {"ORE": 1}))

    assert trade["outcome"] == "no_acceptors"
    assert trade["responses"] == {c.value: "reject" for c in others}
    assert true_hands(lg.game) == before
    assert lg.game.state.current_color() == offerer
    assert lg.game.state.current_prompt == ActionPrompt.PLAY_TURN


def test_multiple_acceptors_offerer_picks_one(scripted_game):
    lg, agents = scripted_game
    offerer, others = setup_trade(lg, agents)
    for c in others:
        agents[c].accept = True
    agents[offerer].partner_index = 2  # pick the third acceptor

    trade = lg.resolve_offer(offerer, TradeOffer({"WOOD": 1}, {"ORE": 1}))

    assert trade["outcome"] == "completed"
    assert set(trade["responses"].values()) == {"accept"}
    assert trade["partner"] == others[2].value
    assert hand(lg, others[2]) == {**EMPTY, "WOOD": 3, "ORE": 1}
    for c in others[:2]:  # the others keep their cards
        assert hand(lg, c) == {**EMPTY, "WOOD": 2, "ORE": 2}


def test_offerer_can_cancel(scripted_game):
    lg, agents = scripted_game
    offerer, others = setup_trade(lg, agents)
    agents[others[0]].accept = True
    agents[offerer].choose_trade_partner = lambda game, offer, acceptors: None
    before = true_hands(lg.game)

    trade = lg.resolve_offer(offerer, TradeOffer({"WOOD": 1}, {"ORE": 1}))

    assert trade["outcome"] == "cancelled"
    assert true_hands(lg.game) == before


def test_invalid_offer_cards_not_held(scripted_game):
    lg, agents = scripted_game
    offerer, others = setup_trade(lg, agents)
    for c in others:
        agents[c].accept = True
    before = true_hands(lg.game)

    trade = lg.resolve_offer(offerer, TradeOffer({"WHEAT": 1}, {"ORE": 1}))  # holds no wheat

    assert trade["outcome"] == "invalid_offer"
    assert "does not hold" in trade["reason"]
    assert true_hands(lg.game) == before
    assert not lg.game.state.is_resolving_trade
    assert all(agents[c].offers_seen == [] for c in others)  # never even shown to anyone
    assert lg.by_color[offerer].stats["invalid"] == 1


def test_invalid_offer_malformed(scripted_game):
    lg, agents = scripted_game
    offerer, _ = setup_trade(lg, agents)
    for bad in [
        TradeOffer({"WOOD": 1}, {"WOOD": 1}),
        TradeOffer({"WOOD": 1}, {}),
        TradeOffer({"PLUTONIUM": 1}, {"ORE": 1}),
    ]:
        assert lg.resolve_offer(offerer, bad)["outcome"] == "invalid_offer"
    assert lg.by_color[offerer].stats["invalid"] == 3


def test_invalid_offer_outside_main_phase(scripted_game):
    lg, agents = scripted_game
    advance_to_main_phase(lg, 1)  # seat 1's turn, after rolling
    colors = list(lg.game.state.colors)
    for c in colors:
        set_hand(lg.game, c, {"WOOD": 2, "ORE": 2})
    # seat 0 may not offer during seat 1's turn
    trade = lg.resolve_offer(colors[0], TradeOffer({"WOOD": 1}, {"ORE": 1}))
    assert trade["outcome"] == "invalid_offer"
    assert "own turn" in trade["reason"]
    # and nobody may offer before rolling
    lg2 = LiarsGame([ScriptedAgent(c) for c in COLORS], seed=7)
    advance_to_main_phase(lg2, 0)
    while lg2.game.state.current_turn_index == 0:
        lg2.step()  # finish seat 0's turn; seat 1 has not rolled yet
    s = lg2.game.state
    assert s.current_prompt == ActionPrompt.PLAY_TURN and not lg2.in_main_phase()
    seat1 = s.colors[1]
    set_hand(lg2.game, seat1, {"WOOD": 2})
    assert lg2.resolve_offer(seat1, TradeOffer({"WOOD": 1}, {"ORE": 1}))["outcome"] == "invalid_offer"


def test_invalid_confirmation_is_cancelled(scripted_game, monkeypatch):
    lg, agents = scripted_game
    offerer, others = setup_trade(lg, agents)
    partner = others[0]
    agents[partner].accept = True

    # Simulate the partner losing the ORE between accepting and the confirmation.
    original_decide = lg.by_color[offerer].decide

    def decide_after_partner_lost_cards(game, playable_actions):
        if game.state.current_prompt == ActionPrompt.DECIDE_ACCEPTEES:
            set_hand(game, partner, {"WOOD": 2})
        return original_decide(game, playable_actions)

    monkeypatch.setattr(lg.by_color[offerer], "decide", decide_after_partner_lost_cards)
    trade = lg.resolve_offer(offerer, TradeOffer({"WOOD": 1}, {"ORE": 1}))

    assert trade["outcome"] == "invalid_confirm"
    assert hand(lg, offerer) == {**EMPTY, "WOOD": 2, "ORE": 2}  # nothing moved
    assert hand(lg, partner) == {**EMPTY, "WOOD": 2}  # and no negative ORE
    assert not lg.game.state.is_resolving_trade


def test_offerer_never_asked_about_own_offer(scripted_game):
    """Engine bug: Catanatron asks the offerer too when it isn't in seat 0."""
    lg, agents = scripted_game
    offerer, others = setup_trade(lg, agents, seat=2)
    agents[offerer].accept = True  # would accept its own offer if asked
    agents[others[0]].accept = True

    trade = lg.resolve_offer(offerer, TradeOffer({"WOOD": 1}, {"ORE": 1}))

    assert agents[offerer].offers_seen == []
    assert offerer.value not in trade["responses"]
    assert trade["partner"] == others[0].value


# ----- Rules over whole games ----------------------------------------------------------


class RandomTrader(Agent):
    """Proposes random 1-for-1 (sometimes invalid) offers and accepts half of what it sees."""

    def __init__(self, color, seed=0):
        super().__init__(color)
        self.rng = random.Random(seed)

    def propose_trade(self, game):
        give, want = self.rng.sample(RESOURCES, 2)
        return TradeOffer({give: self.rng.choice([1, 1, 2])}, {want: 1})

    def respond_to_trade(self, game, offer):
        hand = my_hand(game, self.color)
        if self.rng.random() < 0.1:
            return True  # sometimes accept without the cards: must be caught
        return all(hand[r] >= n for r, n in offer.want.items()) and self.rng.random() < 0.5


class ConservationChecker:
    """A logger that checks, after every action, that no cards appear, vanish or go negative."""

    def __init__(self):
        self.checked = 0

    def before(self, game):
        self.log_action(game, None)

    def log_action(self, game, record, turn=None):
        state = game.state
        for i, r in enumerate(RESOURCES):
            in_hands = [get_player_freqdeck(state, c)[i] for c in state.colors]
            assert min(in_hands) >= 0, f"negative {r}"
            assert sum(in_hands) + state.resource_freqdeck[i] == 19, f"{r} not conserved"
        self.checked += 1

    def log_trade(self, game, trade):
        if trade["outcome"] == "completed":
            before = trade["hands_before"]
            after = true_hands(game)
            for r in RESOURCES:
                moved = sum(after[c][r] - before[c][r] for c in before)
                assert moved == 0

    def after(self, game):
        pass


def test_resources_conserved_across_trades():
    completed = 0
    for seed in range(4):
        checker = ConservationChecker()
        agents = [RandomTrader(c, seed=seed * 10 + i) for i, c in enumerate(COLORS)]
        result = play_game(agents, seed=seed, logger=checker)
        completed += sum(t["outcome"] == "completed" for t in result.trades)
        assert checker.checked > 100
    assert completed > 20  # trades really happened


def test_offers_only_in_main_phase_and_limited_per_turn():
    for limit in (1, 2):
        agents = [RandomTrader(c, seed=i) for i, c in enumerate(COLORS)]
        lg = LiarsGame(agents, seed=3, config=GameConfig(max_offers_per_turn=limit))
        states = []
        for p in lg.players:  # record the game state each time an agent is asked
            original = p.agent.propose_trade

            def spy(game, original=original, color=p.color):
                s = game.state
                states.append((s.current_prompt, s.colors[s.current_turn_index] == color,
                               s.is_road_building, s.is_initial_build_phase))
                return original(game)

            p.agent.propose_trade = spy
        result = lg.play()

        assert states and all(
            prompt == ActionPrompt.PLAY_TURN and own_turn and not road and not initial
            for prompt, own_turn, road, initial in states
        )
        per_turn = {}
        for t in result.trades:
            per_turn[t["turn"]] = per_turn.get(t["turn"], 0) + 1
        assert max(per_turn.values()) == limit


# ----- Robustness ---------------------------------------------------------------------


class CrashingAgent(Agent):
    def propose_trade(self, game):
        raise RuntimeError("boom")

    def respond_to_trade(self, game, offer):
        raise RuntimeError("boom")

    def choose_robber_target(self, game, options):
        raise RuntimeError("boom")

    def on_turn_end(self, game):
        raise RuntimeError("boom")


class GarbageAgent(Agent):
    def propose_trade(self, game):
        return "give me ore"

    def respond_to_trade(self, game, offer):
        return "yes"

    def choose_robber_target(self, game, options):
        return 42


def test_bad_agents_never_crash_a_game():
    agents = [
        CrashingAgent(COLORS[0]),
        GarbageAgent(COLORS[1]),
        RandomTrader(COLORS[2]),
        RandomTrader(COLORS[3], seed=1),
    ]
    result = play_game(agents, seed=11)
    assert result.winner is not None
    assert result.agent_stats[COLORS[0]]["errors"] > 10
    assert result.agent_stats[COLORS[1]]["invalid"] > 10
    assert result.problems[COLORS[0]]
