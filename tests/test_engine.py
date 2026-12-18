"""Rule corrections made to Catanatron (docs/ENGINE_NOTES.md, section 5)."""

import os
import random
import subprocess
import sys

import pytest
from catanatron.game import Game
from catanatron.models.board import STATIC_GRAPH
from catanatron.models.enums import CITY, RESOURCES, SETTLEMENT, Action, ActionPrompt, ActionType
from catanatron.state_functions import get_player_freqdeck, player_key

from catan.config import GameConfig
from catan.engine import LiarsGame, longest_road_holder, road_length
from tests.helpers import BLUE, COLORS, ORANGE, RED, WHITE, set_hand, skip_setup, total_cards


def path(start, length, avoid=()):
    """A path of nodes on land, found by depth-first search."""

    def extend(nodes):
        if len(nodes) == length + 1:
            return nodes
        for n in sorted(STATIC_GRAPH.neighbors(nodes[-1])):
            if n < 54 and n not in nodes and n not in avoid:
                found = extend(nodes + [n])
                if found:
                    return found
        return None

    return extend([start])


def build_road_path(game, color, nodes):
    """Put roads along a path through the engine, as free roads."""
    game.state.board.connected_components[color].append({nodes[0]})
    for a, b in zip(nodes, nodes[1:]):
        build_road(game, color, (a, b))


def build_road(game, color, edge):
    s = game.state
    s.board.buildable_edges_cache = {}
    s.is_road_building, s.free_roads_available = True, 2
    game.execute(Action(color, ActionType.BUILD_ROAD, tuple(sorted(edge))), validate_action=False)


def settle(game, color, node):
    s = game.state
    s.board.board_buildable_ids.add(node)
    set_hand(game, color, WOOD=1, BRICK=1, SHEEP=1, WHEAT=1)
    game.execute(Action(color, ActionType.BUILD_SETTLEMENT, node), validate_action=False)


def empty_game(colors=COLORS):
    """A game past the setup phase with nothing on the board."""
    game = LiarsGame(colors, seed=1)
    game.state.is_initial_build_phase = False
    game.state.current_prompt = ActionPrompt.PLAY_TURN
    return game


def points(game, color):
    key = player_key(game.state, color)
    return tuple(game.state.player_state[f"{key}_{k}"] for k in ("VICTORY_POINTS", "ACTUAL_VICTORY_POINTS"))


def cut(game, color, nodes, index):
    """Let ``color`` build a settlement on ``nodes[index]``, arriving from the side."""
    node = nodes[index]
    side = next(n for n in STATIC_GRAPH.neighbors(node) if n < 54 and n not in nodes)
    game.state.board.connected_components[color].append({side})
    build_road(game, color, (side, node))
    settle(game, color, node)


def cuttable(nodes):
    return [i for i in range(1, len(nodes) - 1) if any(n < 54 and n not in nodes for n in STATIC_GRAPH.neighbors(nodes[i]))]


class TestLongestRoad:
    def test_awarded_at_five(self):
        game = empty_game()
        nodes = path(0, 5)
        build_road_path(game, RED, nodes[:5])
        assert game.state.board.road_color is None and points(game, RED) == (0, 0)
        build_road(game, RED, (nodes[4], nodes[5]))
        assert game.state.board.road_color == RED and points(game, RED) == (2, 2)

    def test_cutting_a_short_road_awards_nothing(self):
        # Catanatron gives the card to the player whose 3-road path was just cut.
        game = empty_game()
        nodes = path(0, 3)
        build_road_path(game, RED, nodes)
        cut(game, BLUE, nodes, cuttable(nodes)[-1])
        assert game.state.board.road_color is None
        assert points(game, RED) == (0, 0)
        assert points(game, BLUE) == (1, 1)  # just the settlement

    def test_cut_below_five_loses_the_card(self):
        game = empty_game()
        nodes = path(0, 6)
        build_road_path(game, RED, nodes)
        assert points(game, RED) == (2, 2)
        cut(game, BLUE, nodes, next(i for i in cuttable(nodes) if 2 <= i <= 4))
        assert game.state.board.road_color is None and points(game, RED) == (0, 0)

    def test_road_up_to_an_opponents_building_counts(self):
        # Catanatron counts 2 here.
        game = empty_game()
        nodes = path(0, 3)
        game.state.board.buildings[nodes[3]] = (BLUE, SETTLEMENT)
        build_road_path(game, RED, nodes)
        assert game.state.board.road_lengths[RED] == 3

    def test_road_cannot_pass_through_an_opponent(self):
        game = empty_game()
        nodes = path(0, 4)
        build_road_path(game, RED, nodes)
        game.state.board.buildings[nodes[2]] = (BLUE, SETTLEMENT)
        assert road_length(game.state.board, RED) == 2
        game.state.board.buildings[nodes[2]] = (RED, SETTLEMENT)  # your own building doesn't cut it
        assert road_length(game.state.board, RED) == 4

    def test_loops_and_forks(self):
        game = empty_game()
        tile = game.state.board.map.tiles_by_id[0]
        roads = game.state.board.roads
        for a, b in tile.edges.values():
            roads[(a, b)] = roads[(b, a)] = RED
        assert road_length(game.state.board, RED) == 6  # a hexagon is 6 (official FAQ)
        a = next(iter(tile.nodes.values()))
        b = next(n for n in STATIC_GRAPH.neighbors(a) if n not in tile.nodes.values())
        roads[(a, b)] = roads[(b, a)] = RED
        assert road_length(game.state.board, RED) == 7

    @pytest.mark.parametrize(
        "lengths, current, expected",
        [
            ({RED: 4, BLUE: 3}, None, None),
            ({RED: 5, BLUE: 5}, RED, RED),  # a tie stays with the holder
            ({RED: 5, BLUE: 5}, BLUE, BLUE),
            ({RED: 5, BLUE: 6}, RED, BLUE),
            ({RED: 3, BLUE: 5, WHITE: 5}, RED, None),  # others tie: set aside
            ({RED: 3, BLUE: 5, WHITE: 4}, RED, BLUE),
            ({RED: 4, BLUE: 4}, RED, None),
            ({}, None, None),
        ],
    )
    def test_holder(self, lengths, current, expected):
        assert longest_road_holder(lengths, current) == expected

    @pytest.mark.parametrize("seed", range(15))
    def test_points_stay_consistent_in_random_games(self, seed):
        game, rng = LiarsGame(COLORS, seed=seed), random.Random(seed)
        previous = None
        while game.winning_color() is None and game.state.num_turns < 400:
            game.execute(rng.choice(game.playable_actions))
            s = game.state
            lengths = {c: road_length(s.board, c) for c in COLORS}
            assert all(s.board.road_lengths[c] == n for c, n in lengths.items())
            previous = longest_road_holder(lengths, previous)
            assert s.board.road_color == previous
            for c in COLORS:
                key = player_key(s, c)
                visible = (
                    len(s.buildings_by_color[c][SETTLEMENT])
                    + 2 * len(s.buildings_by_color[c][CITY])
                    + 2 * (c == previous)
                    + 2 * s.player_state[f"{key}_HAS_ARMY"]
                )
                hidden = s.player_state[f"{key}_VICTORY_POINT_IN_HAND"]
                assert points(game, c) == (visible, visible + hidden)
            assert total_cards(game) == [19] * 5


class TestBankShortage:
    def setup_method(self):
        self.game = skip_setup(LiarsGame(COLORS, seed=1))
        s = self.game.state
        self.number = 8
        self.tile = next(t for t in s.board.map.land_tiles.values() if t.number == 8)
        self.index = RESOURCES.index(self.tile.resource)
        s.board.buildings = {}

    def roll(self, left):
        s = self.game.state
        for c in COLORS:
            set_hand(self.game, c)
        s.resource_freqdeck = [19] * 5
        s.resource_freqdeck[self.index] = left

        class Eight:
            def decide(self, action, state):
                from catanatron.models.enums import ActionRecord

                return ActionRecord(action, (4, 4))

        self.game.chance = Eight()
        self.game.execute(Action(s.current_color(), ActionType.ROLL, None))
        return {c: get_player_freqdeck(s, c)[self.index] for c in COLORS}, s.resource_freqdeck[self.index]

    def place(self, *buildings):
        nodes = list(self.tile.nodes.values())
        for (color, kind), node in zip(buildings, nodes[::2]):
            self.game.state.board.buildings[node] = (color, kind)

    def test_one_player_gets_what_is_left(self):
        self.place((RED, CITY), (RED, SETTLEMENT))
        assert self.roll(left=2) == ({RED: 2, BLUE: 0, WHITE: 0, ORANGE: 0}, 0)

    def test_two_players_get_nothing(self):
        self.place((RED, CITY), (BLUE, SETTLEMENT))
        assert self.roll(left=2) == ({RED: 0, BLUE: 0, WHITE: 0, ORANGE: 0}, 2)

    def test_enough_cards_is_paid_normally(self):
        self.place((RED, CITY), (BLUE, SETTLEMENT))
        assert self.roll(left=3) == ({RED: 2, BLUE: 1, WHITE: 0, ORANGE: 0}, 0)

    def test_empty_bank(self):
        self.place((RED, CITY))
        assert self.roll(left=0) == ({RED: 0, BLUE: 0, WHITE: 0, ORANGE: 0}, 0)


class TestWinning:
    def test_only_on_your_own_turn(self):
        game = skip_setup(LiarsGame(COLORS, seed=1))
        key = player_key(game.state, COLORS[1])
        game.state.player_state[f"{key}_ACTUAL_VICTORY_POINTS"] = 10
        assert game.state.current_turn_index == 0 and game.winning_color() is None
        game.state.current_turn_index = 1
        assert game.winning_color() == COLORS[1]


class TestDevCardTiming:
    """Catanatron already follows these rules. The tests make sure it stays that way."""

    def playable(self, game):
        return {a.action_type for a in game.playable_actions if a.action_type.name.startswith("PLAY_")}

    def test_not_on_the_turn_bought_and_one_per_turn(self):
        game = skip_setup(LiarsGame(COLORS, seed=1))
        s, me = game.state, COLORS[0]
        game.execute(Action(me, ActionType.ROLL, None))
        s.current_prompt, s.current_player_index = ActionPrompt.PLAY_TURN, 0
        s.development_listdeck += ["KNIGHT", "KNIGHT"]
        for _ in range(2):
            set_hand(game, me, SHEEP=1, WHEAT=1, ORE=1)
            game.execute(Action(me, ActionType.BUY_DEVELOPMENT_CARD, None), validate_action=False)
        assert self.playable(game) == set()
        game.execute(Action(me, ActionType.END_TURN, None))
        s.current_player_index = s.current_turn_index = 0
        game.transfer(me, [0] * 5, BLUE, [0] * 5)  # refreshes the options
        assert not s.player_state["P0_HAS_ROLLED"]
        assert self.playable(game) == {ActionType.PLAY_KNIGHT_CARD}  # allowed before rolling
        game.execute(Action(me, ActionType.PLAY_KNIGHT_CARD, None))
        game.execute(game.playable_actions[0])
        assert self.playable(game) == set()  # one per turn


class TestReproducibility:
    def test_seats_are_as_given(self):
        for seed in range(10):
            for colors in (COLORS, COLORS[::-1], COLORS[:3]):
                assert list(LiarsGame(colors, seed=seed).state.colors) == list(colors)

    def test_board_does_not_depend_on_who_sits_where(self):
        boards = []
        for colors in (COLORS, COLORS[::-1]):
            game = LiarsGame(colors, seed=7)
            tiles = game.state.board.map.land_tiles.values()
            boards.append([(t.resource, t.number) for t in tiles] + game.state.development_listdeck)
        assert boards[0] == boards[1]

    def test_looking_ahead_does_not_change_the_dice(self):
        rolls = []
        for look_ahead in (False, True):
            game = skip_setup(LiarsGame(COLORS, seed=5))
            roll = Action(COLORS[0], ActionType.ROLL, None)
            if look_ahead:
                for _ in range(3):
                    game.copy().execute(roll)
            rolls.append(game.execute(roll).result)
        assert rolls[0] == rolls[1]

    def test_copies_keep_the_corrected_rules(self):
        copy = LiarsGame(COLORS, seed=5).copy().copy()
        assert type(copy) is LiarsGame and copy.chance is None

    def test_same_game_in_another_process(self):
        code = (
            "import random; from catan.engine import LiarsGame; from tests.helpers import COLORS\n"
            "g, r = LiarsGame(COLORS, seed=3), random.Random(3)\n"
            "while g.winning_color() is None and g.state.num_turns < 300: g.execute(r.choice(g.playable_actions))\n"
            "print(g.state.num_turns, g.winning_color(), sorted(g.state.player_state.items()))"
        )
        outputs = {
            subprocess.run(
                [sys.executable, "-c", code],
                env={**os.environ, "PYTHONHASHSEED": str(n)},
                capture_output=True, text=True, check=True,
            ).stdout
            for n in (1, 2, 3)
        }
        assert len(outputs) == 1


class TestTransfer:
    def test_moves_cards_both_ways(self):
        game = skip_setup(LiarsGame(COLORS, seed=1))
        set_hand(game, RED, WOOD=2)
        set_hand(game, BLUE, ORE=1)
        game.transfer(RED, [2, 0, 0, 0, 0], BLUE, [0, 0, 0, 0, 1])
        assert get_player_freqdeck(game.state, RED) == [0, 0, 0, 0, 1]
        assert get_player_freqdeck(game.state, BLUE) == [2, 0, 0, 0, 0]

    @pytest.mark.parametrize("red, blue", [([3, 0, 0, 0, 0], [0] * 5), ([0] * 5, [0, 0, 0, 0, 2]), ([-1, 0, 0, 0, 0], [0] * 5)])
    def test_impossible_transfer_moves_nothing(self, red, blue):
        game = skip_setup(LiarsGame(COLORS, seed=1))
        set_hand(game, RED, WOOD=2)
        set_hand(game, BLUE, ORE=1)
        with pytest.raises(ValueError):
            game.transfer(RED, red, BLUE, blue)
        assert get_player_freqdeck(game.state, RED) == [2, 0, 0, 0, 0]
        assert get_player_freqdeck(game.state, BLUE) == [0, 0, 0, 0, 1]


class TestConfig:
    def test_unknown_or_wrong_options_are_errors(self):
        with pytest.raises(ValueError, match="unknown game option"):
            GameConfig.from_dict({"max_offer": 3})
        with pytest.raises(ValueError, match="must be bool"):
            GameConfig.from_dict({"allow_gifts": "no"})
        with pytest.raises(ValueError):
            GameConfig(max_turns=0)

    def test_from_toml(self, tmp_path):
        file = tmp_path / "game.toml"
        file.write_text("[game]\nallow_gifts = false\nmax_offers_active = 5\n")
        config = GameConfig.from_toml(file)
        assert (config.allow_gifts, config.max_offers_active, config.vps_to_win) == (False, 5, 10)


def test_catanatron_still_has_the_bugs_we_fix():
    """If this fails after updating Catanatron, a correction may no longer be needed."""
    assert LiarsGame.winning_color is not Game.winning_color
    game = skip_setup(LiarsGame(COLORS, seed=1))
    game.state.player_state["P1_ACTUAL_VICTORY_POINTS"] = 10
    assert Game.winning_color(game) == COLORS[1]
