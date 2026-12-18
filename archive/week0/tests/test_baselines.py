"""Tests for the baseline agents and the view helpers."""

from __future__ import annotations

from liars.baselines import NoTradeBot, SimpleTradeBot, next_build
from liars.game_loop import LiarsGame, play_game
from liars.view import BUILD_COSTS, can_afford, missing_cards, my_hand, production, render_state
from tests.conftest import COLORS, advance_to_main_phase, set_hand


def test_baselines_play_clean_games():
    for seed in range(3):
        agents = [SimpleTradeBot(COLORS[0]), SimpleTradeBot(COLORS[1]), NoTradeBot(COLORS[2]), NoTradeBot(COLORS[3])]
        result = play_game(agents, seed=seed)
        assert result.winner is not None
        assert all(s == {"errors": 0, "invalid": 0} for s in result.agent_stats.values())
        for t in result.trades:
            assert t["offerer"] in (COLORS[0].value, COLORS[1].value)  # NoTradeBots never offer
            for color in (COLORS[2].value, COLORS[3].value):
                assert t["responses"].get(color, "reject") == "reject"


def test_simple_trade_bots_complete_trades():
    result = play_game([SimpleTradeBot(c) for c in COLORS], seed=5)
    completed = [t for t in result.trades if t["outcome"] == "completed"]
    assert completed
    for t in completed:  # always 1-for-1
        assert sum(t["give"].values()) == 1 and sum(t["want"].values()) == 1


def test_simple_trade_bot_one_card_short():
    lg = LiarsGame([SimpleTradeBot(c) for c in COLORS], seed=1)
    advance_to_main_phase(lg, 0)
    me = lg.game.state.colors[0]
    set_hand(lg.game, me, {"WHEAT": 2, "ORE": 2, "WOOD": 3})  # one ORE short of a city
    bot = lg.by_color[me].agent
    assert next_build(lg.game, me) == "CITY"
    offer = bot.propose_trade(lg.game)
    assert offer.want == {"ORE": 1} and offer.give == {"WOOD": 1}


def test_view_helpers():
    lg = LiarsGame([NoTradeBot(c) for c in COLORS], seed=2)
    advance_to_main_phase(lg, 0)
    me = lg.game.state.colors[0]
    text = render_state(lg.game, me)
    assert f"You are {me.value}" in text and "Opponents:" in text
    assert sum(production(lg.game, me).values()) > 0
    hand = {"WOOD": 1, "BRICK": 1}
    assert can_afford(hand, BUILD_COSTS["ROAD"])
    assert missing_cards(hand, BUILD_COSTS["CITY"]) == {"WHEAT": 2, "ORE": 3}
    set_hand(lg.game, me, {"SHEEP": 4})
    assert my_hand(lg.game, me)["SHEEP"] == 4
