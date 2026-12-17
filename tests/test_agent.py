"""The Agent class, its tools and memory, and loading agents by name."""

import json
import math

import pytest

from agents import Agent, EndTurn, load_player
from agents.counting import CardCounter
from agents.memory import Memory
from agents.tools import Tools
from catan import GameConfig, Listener, Player, Referee, play_game
from catan.types import ProposeTrade
from catan.value import COSTS, hand_score, probability, rolls_until
from tests.helpers import RED, Scripted, hand, main_phase
from tests.random_agent import RandomAgent

NAMES = ("RED", "BLUE", "WHITE", "ORANGE")


class TestCardCounting:
    @pytest.mark.parametrize("public_discards", [True, False])
    def test_the_truth_is_always_within_the_ranges(self, public_discards):
        """Follow whole games with trades, gifts, steals and every card, checking each player's counter."""
        ranges = exact = 0

        class Checker(Listener):
            def record(self, type, data):
                nonlocal ranges, exact
                if type != "state" or data["turn"] < 1:
                    return
                truth = {c: p["hand"] for c, p in data["players"].items()}
                for color, player in ref.players.items():
                    obs = ref.observe(color)
                    counter = counters[color]
                    for other, counts in Tools(obs, counter).card_count().items():
                        for resource, (low, high) in counts.items():
                            assert low <= truth[other].get(resource, 0) <= high, (other, resource, data["seq"])
                            ranges += 1
                            exact += low == high

        for seed in range(4):
            players = {c: RandomAgent(seed * 10 + i) if i % 2 else Player("F") for i, c in enumerate(NAMES)}
            config = GameConfig(max_turns=120, public_discards=public_discards)
            ref = Referee(players, seed=seed, config=config, listeners=[Checker()])
            counters = {c: CardCounter(c.value, NAMES) for c in ref.players}
            ref.play()
        assert 0.3 < exact / ranges < 1

    def test_same_result_without_history(self):
        seen = []

        class Compare(Agent):
            def choose_action(self, obs, options):
                assert self.tools.card_count() == Tools(obs).card_count()
                seen.append(obs.turn)
                return self.delegate()

        result = play_game({"RED": Compare(), "BLUE": Player(), "WHITE": Player()}, seed=3, config=GameConfig(max_turns=60))
        assert seen and not result.errors

    def test_an_agent_can_play_several_games(self):
        agent = load_player("trader")
        for seed in range(3):
            others = {c: Player("W") for c in ("BLUE", "WHITE")}
            assert play_game({"RED": agent, **others}, seed=seed, config=GameConfig(max_turns=30)).errors == []


class TestTools:
    def tools(self, hands=None, **kwargs):
        return Tools(main_phase(hands, **kwargs).observe(RED))

    def test_missing_cards(self):
        tools = self.tools({"RED": {"WHEAT": 2, "ORE": 1}})
        assert tools.missing("CITY") == {"ORE": 2}
        assert not tools.can_afford("CITY")
        assert tools.can_afford("ROAD") is False

    def test_turns_until(self):
        tools = self.tools({"RED": {"WHEAT": 2, "ORE": 3}})
        assert tools.turns_until("CITY") == 0
        assert tools.turns_until("CITY", hand={"WHEAT": 2, "ORE": 2}) > 0
        more = tools.turns_until("CITY", hand={"WHEAT": 1, "ORE": 1})
        assert more >= tools.turns_until("CITY", hand={"WHEAT": 2, "ORE": 2})

    def test_rolls_until_uses_production_and_the_bank(self):
        one_per_roll = {"WOOD": 1.0}
        assert rolls_until({"WOOD": 3}, {"WOOD": 1}, one_per_roll) == pytest.approx(2, abs=0.1)
        assert rolls_until({"ORE": 1}, {}, one_per_roll) == pytest.approx(4, abs=0.1)
        assert rolls_until({"ORE": 1}, {"WOOD": 4}, {}) == 0  # trade with the bank right now
        assert rolls_until({"ORE": 1}, {}, {}) == math.inf

    def test_production_matches_the_board(self):
        ref = main_phase()
        obs = ref.observe(RED)
        tools = Tools(obs)
        expected = sum(
            probability(h.number) for n in obs.players["RED"].settlements for h in obs.board.hexes_at(n) if h.resource
        )
        assert sum(tools.production(ignore_robber=True).values()) == pytest.approx(expected)
        assert sum(tools.production().values()) <= expected + 1e-9

    def test_scarcity_adds_up_to_one(self):
        assert sum(self.tools().scarcity().values()) == pytest.approx(1)

    def test_probability(self):
        assert probability(6) == probability(8) == 5 / 36
        assert probability(2) == 1 / 36
        assert probability(None) == 0

    def test_hex_damage_names_whoever_is_there(self):
        tools = self.tools()
        obs = tools.obs
        node = obs.players["BLUE"].settlements[0]
        h = next(h for h in obs.board.hexes_at(node) if h.resource)
        assert tools.hex_damage(h.id)["BLUE"] == pytest.approx(probability(h.number))

    def test_settlement_spots_are_the_legal_ones(self):
        class Check(Agent):
            checked = 0

            def choose_action(self, obs, options):
                if self.tools.can_afford("SETTLEMENT") and obs.players[obs.me].pieces_left["settlements"]:
                    legal = sorted(o.node for o in options if type(o).__name__ == "BuildSettlement")
                    assert self.tools.settlement_spots() == legal
                    Check.checked += 1
                return self.delegate()

        for seed in range(4):
            players = {c: Check() for c in NAMES}
            assert play_game(players, seed=seed).errors == []
        assert Check.checked > 10

    def test_a_better_hand_is_worth_more(self):
        income = dict.fromkeys(("WOOD", "BRICK", "SHEEP", "WHEAT", "ORE"), 0.1)
        assert hand_score(COSTS["CITY"], income) > hand_score({"WHEAT": 2, "ORE": 2}, income)
        tools = self.tools({"RED": {"WHEAT": 3, "ORE": 2}})
        assert tools.trade_value({"WHEAT": 1}, {"ORE": 1}) > 0  # completes a city
        assert tools.trade_value({"ORE": 1}, {}) < 0

    def test_standings_use_visible_points(self):
        ref = main_phase()
        ref.game.state.player_state["P2_VICTORY_POINTS"] = 8
        tools = Tools(ref.observe(RED))
        assert tools.leader() == "WHITE"
        assert tools.close_to_winning("WHITE") and not tools.close_to_winning("BLUE")

    def test_tools_need_a_game(self):
        with pytest.raises(RuntimeError, match="during a game"):
            Agent().tools


class TestMemory:
    def test_lasts_through_a_game(self):
        class Counts(Agent):
            def on_turn_start(self, obs):
                self.memory["turns"] = self.memory.get("turns", 0) + 1

        agent = Counts()
        result = play_game({"RED": agent, "BLUE": Player("W"), "WHITE": Player("W")}, seed=1)
        assert agent.memory["turns"] == result.turns

    def test_saved_after_the_game_if_there_is_a_file(self, tmp_path):
        class Remembers(Agent):
            def on_turn_start(self, obs):
                self.memory["last_turn"] = obs.turn

        path = tmp_path / "notes" / "memory.json"
        config = GameConfig(max_turns=5)
        play_game({"RED": Remembers(memory_file=path), "BLUE": Player("W"), "WHITE": Player("W")}, config=config)
        assert json.loads(path.read_text()) == {"last_turn": 5}
        assert Remembers(memory_file=path).memory == {"last_turn": 5}

    def test_no_file_by_default(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        Memory().save()
        assert list(tmp_path.iterdir()) == []


class TestLoading:
    def test_bots_and_named_agents(self):
        assert load_player("F").name == "Bot F"
        assert load_player("AB:2").bot == "AB:2"
        assert load_player("trader").name == "TraderBot"

    def test_agent_from_a_file(self, tmp_path):
        folder = tmp_path / "asha"
        folder.mkdir()
        (folder / "words.py").write_text("HELLO = 'hi'\n")
        (folder / "agent.py").write_text(
            "from agents import Agent\nfrom .words import HELLO\n\nclass Mine(Agent):\n    greeting = HELLO\n"
        )
        agent = load_player(str(folder / "agent.py"))
        assert agent.name == "asha" and agent.greeting == "hi"

    def test_two_mentees_can_use_the_same_file_names(self, tmp_path):
        for name in ("asha", "ravi"):
            (tmp_path / name).mkdir()
            (tmp_path / name / "words.py").write_text(f"WHO = '{name}'\n")
            (tmp_path / name / "agent.py").write_text(
                "from agents import Agent\nfrom .words import WHO\n\nclass Mine(Agent):\n    who = WHO\n"
            )
        assert [load_player(str(tmp_path / n / "agent.py")).who for n in ("asha", "ravi")] == ["asha", "ravi"]

    def test_several_classes_need_a_name(self, tmp_path):
        path = tmp_path / "two.py"
        path.write_text("from agents import Agent\n\nclass A(Agent): pass\n\nclass B(Agent): pass\n")
        with pytest.raises(ValueError, match="exactly one agent class"):
            load_player(str(path))
        assert type(load_player(f"{path}:B")).__name__ == "B"

    @pytest.mark.parametrize("spec", ["nope", "missing/agent.py", "H"])
    def test_clear_errors(self, spec):
        with pytest.raises(ValueError):
            load_player(spec)


class TestTrader:
    def test_accepts_a_trade_that_completes_a_city(self):
        hands = {"RED": {"ORE": 1}, "BLUE": {"WHEAT": 3, "ORE": 2}}
        red = Scripted(choose_action=[ProposeTrade({"ORE": 1}, {"WHEAT": 1}, to="BLUE"), EndTurn()])
        ref = main_phase(hands, RED=red, BLUE=load_player("trader"))
        ref._main_phase(ref.active)
        assert hand(ref, "BLUE") == {"WHEAT": 2, "ORE": 3}

    def test_does_not_help_someone_about_to_win(self):
        hands = {"RED": {"ORE": 1}, "BLUE": {"WHEAT": 3, "ORE": 2}}
        red = Scripted(choose_action=[ProposeTrade({"ORE": 1}, {"WHEAT": 1}, to="BLUE"), EndTurn()])
        ref = main_phase(hands, RED=red, BLUE=load_player("trader"))
        ref.game.state.player_state["P0_VICTORY_POINTS"] = 8
        ref.game.state.player_state["P0_ACTUAL_VICTORY_POINTS"] = 8
        ref._main_phase(ref.active)
        assert hand(ref, "BLUE") == {"WHEAT": 3, "ORE": 2}

    def test_proposes_only_what_someone_could_have(self):
        trader = load_player("trader")
        ref = main_phase({"RED": {"WHEAT": 3, "ORE": 2}}, RED=trader)
        obs = ref.observe(RED)
        trader.color, trader.obs = "RED", obs
        assert trader.best_proposal(obs) is None  # going by the events, nobody has any cards
        ref._emit("production", None, gains={"BLUE": {"ORE": 1}}, shortage=[])
        trader.obs = obs = ref.observe(RED)
        best = trader.best_proposal(obs)
        assert best.give == {"WHEAT": 1} and best.want == {"ORE": 1}

    def test_does_not_repeat_itself(self):
        offers = []

        class Offers(Listener):
            def record(self, type, data):
                if type == "event" and data["type"] == "offer":
                    terms = (data["player"], str(data["data"]["give"]), str(data["data"]["want"]))
                    offers.append((data["turn"], terms))

        play_game({c: load_player("trader") for c in NAMES}, seed=2, listeners=[Offers()])
        last = {}
        for turn, terms in offers:
            assert turn - last.get(terms, -100) >= 8
            last[terms] = turn

    def test_whole_games_contain_trades(self):
        results = [play_game({c: load_player("trader") for c in NAMES}, seed=s) for s in range(3)]
        assert all(r.winner and not r.errors and r.trades >= 5 for r in results)


def test_an_empty_agent_plays():
    result = play_game({c: Agent(name=c) for c in NAMES}, seed=5)
    assert result.winner and not result.errors



def test_worth_reacting():
    """Only new things that concern us count, and each call only looks at what is new."""
    from agents import Agent
    from catan import Player, play_game

    class Watcher(Agent):
        def on_game_start(self, obs):
            self.answers = []

        def on_other_turn(self, obs):
            new = [e for e in obs.events if e.time > self.memory.get("last", -1)]
            self.memory["last"] = max([e.time for e in obs.events] + [m.time for m in obs.messages])
            self.answers.append((self.tools.worth_reacting(), [(e.type, e.player, dict(e.data)) for e in new]))
            return None

    watcher = Watcher()
    play_game({"RED": watcher, "BLUE": load_player("liar"), "WHITE": load_player("trader"), "ORANGE": Player("F")}, seed=2)
    yes = [new for answer, new in watcher.answers if answer]
    no = [new for answer, new in watcher.answers if not answer]
    assert yes and len(no) > 2 * len(yes)  # it saves most calls
    for new in no:
        for kind, player, data in new:
            assert not (kind == "roll" and data["total"] == 7)
            assert not (kind == "steal" and data["victim"] == "RED")
            assert kind not in ("build_settlement", "build_city") or player == "RED"
    for new in yes:
        assert any(
            kind in ("offer", "roll", "steal", "build_settlement", "build_city", "longest_road", "largest_army") and player != "RED"
            for kind, player, _ in new
        ) or new == []  # a message about us has no event
