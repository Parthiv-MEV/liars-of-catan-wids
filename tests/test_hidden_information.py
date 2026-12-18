"""Agents and bots must not learn anything a real player couldn't see."""

import json
import random

import pytest
from catanatron.models.enums import DEVELOPMENT_CARDS, RESOURCES
from catanatron.models.player import Color
from catanatron.state_functions import player_key

from catan import Player, Referee
from catan.bots import Bots
from catan.redeal import copy_for_bot
from catan.types import EndTurn, PlayMonopoly, SendMessage
from tests.helpers import BLUE, COLORS, RED, Recorder, Scripted, events, main_phase, refresh, set_hand, total_cards
from tests.random_agent import RandomAgent

PRIVATE_EVENTS = {"steal_card", "dev_card_drawn", "discard_cards"}


class Witness(RandomAgent):
    """Plays at random and keeps everything it was shown."""

    def __init__(self, seed):
        super().__init__(seed)
        self.seen = []

    def _note(self, obs, *args):
        self.seen.append((obs, args))


for _name in Scripted.METHODS:

    def _wrap(name=_name):
        original = getattr(RandomAgent, name)

        def call(self, obs, *args):
            self._note(obs, *args)
            return original(self, obs, *args)

        return call

    setattr(Witness, _name, _wrap())


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize("private", [False, True])
def test_whole_games_show_nothing_private(seed, private):
    from catan import GameConfig

    players = {c.value: Witness(seed * 10 + i) for i, c in enumerate(COLORS)}
    Referee(players, seed=seed, config=GameConfig(max_turns=40, private_messages=private, public_discards=False)).play()
    for name, player in players.items():
        assert len(player.seen) > 100
        for obs, args in player.seen:
            assert obs.me == name
            for event in obs.events + tuple(a for a in args if hasattr(a, "visible_to")):
                assert event.visible_to is None or name in event.visible_to
                assert event.type not in PRIVATE_EVENTS or event.visible_to is not None
            for message in obs.messages + tuple(a for a in args if hasattr(a, "sender")):
                assert not message.private or name in (message.sender, message.to)
            for other in obs.opponents:
                view = obs.players[other]
                assert view.visible_vp == len(view.settlements) + 2 * len(view.cities) + 2 * view.longest_road + 2 * view.largest_army
        json.dumps(player.seen[-1][0].to_dict())


def shuffle_hidden_cards(game, me, rng):
    """Change everything ``me`` can't see, keeping what they can."""
    return copy_for_bot(game, me, rng)


@pytest.mark.parametrize("seed", range(4))
def test_observation_does_not_depend_on_hidden_cards(seed):
    """Swap the hidden cards for others: the observation and options must stay identical."""
    ref = Referee({c.value: RandomAgent(seed + i) for i, c in enumerate(COLORS)}, seed=seed)
    rng = random.Random(seed)
    checked = changed = 0
    original = ref._ask

    def ask(color, method, check, bot, *args):
        nonlocal checked, changed
        real, before = ref.game, ref.observe(color).to_dict()
        ref.game = shuffle_hidden_cards(real, color, rng)
        changed += ref.game.state.player_state != real.state.player_state
        assert ref.observe(color).to_dict() == before
        if method == "choose_robber":
            assert ref._robber_options(color) == args[0]
        ref.game = real
        checked += 1
        return original(color, method, check, bot, *args)

    ref._ask = ask
    ref.config = type(ref.config)(max_turns=60)
    ref.play()
    assert checked > 100 and changed > 50


def test_steals_are_private_to_thief_and_victim():
    ref = main_phase({"BLUE": {"ORE": 3}})
    ref.players[RED].script["choose_robber"] = lambda obs, options: next(o for o in options if o.victim == "BLUE")
    ref._move_robber(RED)
    for name in ("RED", "BLUE"):
        assert events(ref, "steal_card", seen_by=name) == [{"victim": "BLUE", "resource": "ORE"}]
    for name in ("WHITE", "ORANGE"):
        assert events(ref, "steal_card", seen_by=name) == []
        assert events(ref, "steal", seen_by=name) == [{"victim": "BLUE", "stolen": True}]
        assert ref.observe(Color[name]).players["RED"].resource_cards == 1


def test_private_events_leave_no_gap_in_the_timeline():
    ref = main_phase({"BLUE": {"ORE": 3}})
    ref.players[RED].script["choose_robber"] = lambda obs, options: next(o for o in options if o.victim == "BLUE")
    ref._move_robber(RED)
    ref._emit("turn_end", RED)
    times = [e.time for e in ref.events[COLORS[2]]]
    assert times == list(range(1, len(times) + 1))


def test_hidden_victory_points():
    ref = main_phase()
    ref.game.state.player_state.update(P1_VICTORY_POINT_IN_HAND=1, P1_ACTUAL_VICTORY_POINTS=3)
    assert ref.observe(BLUE).my_vp == 3 and ref.observe(BLUE).dev_cards == {"VICTORY_POINT": 1}
    view = ref.observe(RED).players["BLUE"]
    assert (view.visible_vp, view.dev_cards) == (2, 1)


def test_reasoning_stays_private():
    log = Recorder()
    red = Scripted(choose_action=[SendMessage("I have no brick.", reasoning="Lying about my brick"), EndTurn(reasoning="Done")])
    ref = main_phase(listeners=[log], RED=red)
    ref._main_phase(RED)
    assert log.of("message")[0]["reasoning"] == "Lying about my brick"
    assert all("Lying" not in str(ref.observe(c).to_dict()) for c in COLORS)


def test_agents_cannot_change_what_they_are_given():
    obs = main_phase({"RED": {"WOOD": 1}}).observe(RED)
    with pytest.raises(TypeError):
        obs.hand["WOOD"] = 5
    with pytest.raises(AttributeError):
        obs.hand = {}
    with pytest.raises(TypeError):
        obs.players["BLUE"] = None
    with pytest.raises(TypeError):
        obs.board._hexes_at[0] = ()
    copy = dict(obs.hand)
    copy["WOOD"] = 5
    assert obs.hand == {"WOOD": 1}


class TestRedealtCopies:
    def setup_method(self):
        self.ref = main_phase({"RED": {"WOOD": 1}, "BLUE": {"ORE": 4}, "WHITE": {"SHEEP": 3}})
        self.game = self.ref.game
        self.game.state.player_state.update(P1_KNIGHT_IN_HAND=2, P1_KNIGHT_OWNED_AT_START=True, P2_VICTORY_POINT_IN_HAND=1, P2_ACTUAL_VICTORY_POINTS=3)
        for card in ("KNIGHT", "KNIGHT", "VICTORY_POINT"):
            self.game.state.development_listdeck.remove(card)

    def hands(self, game, kinds):
        return [tuple(game.state.player_state[f"P{i}_{k}_IN_HAND"] for k in kinds) for i in range(4)]

    def test_keeps_what_is_known(self):
        for seed in range(20):
            copy = copy_for_bot(self.game, RED, random.Random(seed))
            for kinds in (RESOURCES, DEVELOPMENT_CARDS):
                real, dealt = self.hands(self.game, kinds), self.hands(copy, kinds)
                assert dealt[0] == real[0]
                assert [sum(h) for h in dealt] == [sum(h) for h in real]
            assert total_cards(copy) == [19] * 5
            everything = sorted(copy.state.development_listdeck + [c for h in self.hands(copy, DEVELOPMENT_CARDS) for c, n in zip(DEVELOPMENT_CARDS, h) for _ in range(n)])
            assert len(everything) == 25 and everything.count("KNIGHT") == 14

    def test_really_changes_the_hidden_cards(self):
        dealt = {str(self.hands(copy_for_bot(self.game, RED, random.Random(s)), RESOURCES)) for s in range(40)}
        assert len(dealt) >= 3  # 4 deals are possible: BLUE has 0, 1, 2 or 3 of the 3 sheep

    def test_result_does_not_reveal_who_held_what(self):
        swapped = self.game.copy()
        set_hand(swapped, BLUE, SHEEP=3, ORE=1)
        set_hand(swapped, COLORS[2], ORE=3)
        a, b = (copy_for_bot(g, RED, random.Random(1)) for g in (self.game, swapped))
        assert self.hands(a, RESOURCES) == self.hands(b, RESOURCES)

    def test_real_game_is_untouched(self):
        before = dict(self.game.state.player_state), list(self.game.state.development_listdeck)
        copy_for_bot(self.game, RED, random.Random(1)).execute(self.game.playable_actions[0])
        assert (self.game.state.player_state, self.game.state.development_listdeck) == before


def choices(bot, fair):
    """What a bot does with the robber and Monopoly when the same cards are held by different players."""
    results = []
    for blue, white in (({"ORE": 3}, {"SHEEP": 3}), ({"SHEEP": 3}, {"ORE": 3}), ({"ORE": 1, "SHEEP": 2}, {"ORE": 2, "SHEEP": 1})):
        ref = main_phase({"RED": {"WHEAT": 2, "ORE": 2}, "BLUE": blue, "WHITE": white})
        ref.bots = Bots(seed=1, fair=fair)
        ref.players[RED] = Player(bot)
        ref.game.state.player_state.update(P0_MONOPOLY_IN_HAND=1, P0_MONOPOLY_OWNED_AT_START=True)
        refresh(ref.game)
        actions = [a for a in ref.game.playable_actions if a.action_type.name == "PLAY_MONOPOLY"]
        card = ref._ask_action(RED, "choose_monopoly", actions)
        ref._move_robber(RED)
        results.append((card, events(ref, "robber")))
    return results


@pytest.mark.parametrize("bot", ["F", "VP", "AB:1"])
def test_bots_cannot_tell_who_holds_what(bot):
    """Holds for every bot, so delegating a decision can't leak anyone's hand."""
    first, *others = choices(bot, fair=True)
    assert all(other == first for other in others)


def test_the_unfair_option_does_look():
    """Shows that the test above can fail."""
    assert len({str(c) for bot in ("F", "VP", "AB:1") for c in choices(bot, fair=False)}) > len(
        {str(c) for bot in ("F", "VP", "AB:1") for c in choices(bot, fair=True)}
    )


def test_delegating_a_discard_never_touches_the_real_game():
    ref = main_phase({"RED": {"WOOD": 5, "ORE": 4}})
    before = dict(ref.game.state.player_state)
    cards = ref.bots.discard("F", ref.game, RED, 4)
    assert sum(cards.values()) == 4 and ref.game.state.player_state == before


def test_bots_get_no_history_and_no_shared_dice():
    ref = main_phase()
    copy = copy_for_bot(ref.game, RED, random.Random(0))
    assert copy.state.action_records == [] and copy.chance is None
    assert copy.state.random is not ref.game.state.random


def test_bot_cannot_see_the_next_dev_card():
    """VP buys a card if the copy says the next one is a victory point. Redealing breaks that."""
    ref = main_phase()
    deck = ref.game.state.development_listdeck
    tops = {copy_for_bot(ref.game, RED, random.Random(s)).state.development_listdeck[-1] for s in range(30)}
    assert len(tops) > 2 and len(deck) == 25


def test_play_monopoly_reports_what_everyone_saw():
    ref = main_phase({"BLUE": {"ORE": 2}, "WHITE": {"ORE": 1, "WOOD": 1}}, RED=Scripted(choose_action=[PlayMonopoly("ORE")]))
    ref.game.state.player_state.update(P0_MONOPOLY_IN_HAND=1, P0_MONOPOLY_OWNED_AT_START=True)
    refresh(ref.game)
    ref._main_phase(RED)
    assert events(ref, "play_dev_card", seen_by="ORANGE") == [
        {"card": "MONOPOLY", "resource": "ORE", "taken": {"BLUE": 2, "WHITE": 1, "ORANGE": 0}}
    ]
