"""Shared helpers for the tests."""

from catanatron.models.actions import generate_playable_actions
from catanatron.models.enums import RESOURCES
from catanatron.models.player import Color
from catanatron.state_functions import get_player_freqdeck, player_key

from catan import GameConfig, Listener, Player, Referee
from catan.types import EndTurn, cards_from_list

RED, BLUE, WHITE, ORANGE = Color.RED, Color.BLUE, Color.WHITE, Color.ORANGE
COLORS = [RED, BLUE, WHITE, ORANGE]


def skip_setup(game):
    """Place the initial settlements and roads by always taking the first option."""
    while game.state.is_initial_build_phase:
        game.execute(game.playable_actions[0])
    return game


def set_hand(game, color, **cards):
    """Replace a player's hand, exchanging cards with the bank so totals stay right."""
    key = player_key(game.state, color)
    for i, resource in enumerate(RESOURCES):
        name = f"{key}_{resource}_IN_HAND"
        game.state.resource_freqdeck[i] += game.state.player_state[name] - cards.get(resource, 0)
        game.state.player_state[name] = cards.get(resource, 0)


def total_cards(game):
    """Cards of each resource in the bank and all hands together. Must always be 19."""
    hands = [get_player_freqdeck(game.state, c) for c in game.state.colors]
    return [bank + sum(h[i] for h in hands) for i, bank in enumerate(game.state.resource_freqdeck)]


# ----- Playing with scripted players -----


class Scripted(Player):
    """A player whose answers are given in advance.

    ``Scripted(respond_to_offer=[Accept(), Reject()])`` gives these answers in order, then
    leaves the rest to the bot. A single function is called every time instead.
    Every call is remembered in ``calls`` as ``(method, obs, args)``.
    """

    METHODS = [n for n in vars(Player) if n.startswith(("choose_", "on_", "talk", "respond_"))]

    def __init__(self, bot="F", **script):
        super().__init__(bot)
        assert set(script) <= set(self.METHODS), script
        self.script = {k: v if callable(v) else list(v) for k, v in script.items()}
        self.calls = []

    def asked(self, method):
        return [(obs, *args) for name, obs, args in self.calls if name == method]


def _scripted(method):
    def call(self, obs, *args):
        self.calls.append((method, obs, args))
        answer = self.script.get(method)
        if callable(answer):
            return answer(obs, *args)
        if answer:
            answer = answer.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        if method.startswith("on_") or method == "talk":
            return None
        return EndTurn() if method == "choose_action" else self.delegate()

    return call


for _name in Scripted.METHODS:
    setattr(Scripted, _name, _scripted(_name))


class Recorder(Listener):
    """Keeps the full record of a game."""

    def __init__(self):
        self.records = []

    def record(self, type, data):
        self.records.append((type, data))

    def of(self, type):
        return [data for t, data in self.records if t == type]


def main_phase(hands=None, config=None, listeners=(), seed=1, **players):
    """A game in RED's main phase, after the setup and a roll.

    ``hands`` maps color names to cards; everyone else has none. Players not given are scripted
    players that end their turn and otherwise follow the bot.
    """
    seats = {c.value: players.pop(c.value, None) or Scripted() for c in COLORS}
    assert not players
    ref = Referee(seats, seed=seed, config=GameConfig(**(config or {})), listeners=listeners)
    skip_setup(ref.game)
    ref.turn, ref.phase = 1, "main"
    ref.game.state.player_state["P0_HAS_ROLLED"] = True
    for color in COLORS:
        set_hand(ref.game, color, **(hands or {}).get(color.value, {}))
    refresh(ref.game)
    return ref


def refresh(game):
    """Recalculate the options after changing the state by hand."""
    game.playable_actions = generate_playable_actions(game.state)
    game._sort_actions()


def hand(ref, color):
    """A player's real cards."""
    return dict(cards_from_list(get_player_freqdeck(ref.game.state, Color[color])))


def events(ref, *types, seen_by="RED"):
    """Data of the events of these types, as one player saw them."""
    return [dict(e.data) for e in ref.events[Color[seen_by]] if e.type in types]
