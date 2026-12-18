"""Turn order, discards, the robber, chat, fallbacks and termination."""

import json
import os
import subprocess
import sys
import time

import pytest
from catanatron.models.enums import ActionPrompt, ActionRecord, ActionType, Action
from catanatron.state_functions import get_player_freqdeck, player_key

from catan import GameConfig, Player, Referee, claims, play_game
from catan.types import (
    BuildRoad,
    Discard,
    EndTurn,
    MoveRobber,
    PlayKnight,
    PlayRoadBuilding,
    PlayYearOfPlenty,
    ProposeTrade,
    Reject,
    RollDice,
    SendMessage,
    plain,
)
from tests.helpers import BLUE, COLORS, ORANGE, RED, WHITE, Recorder, Scripted, events, hand, main_phase, refresh, total_cards
from tests.random_agent import RandomAgent


def roll_seven(ref):
    """Let RED roll a 7, with everything that follows."""

    class Seven:
        def __init__(self, chance):
            self.chance = chance

        def decide(self, action, state):
            if action.action_type == ActionType.ROLL:
                return ActionRecord(action, (3, 4))
            return self.chance.decide(action, state)

    ref.game.state.player_state["P0_HAS_ROLLED"] = False
    ref.game.chance = Seven(ref.game.chance)
    refresh(ref.game)
    ref._roll(RED)
    return ref


def give_card(ref, card, seat=0):
    ref.game.state.player_state[f"P{seat}_{card}_IN_HAND"] = 1
    ref.game.state.player_state[f"P{seat}_{card}_OWNED_AT_START"] = True
    refresh(ref.game)


class TestSetup:
    def test_snake_order_and_starting_cards(self):
        log = Recorder()
        ref = Referee({c.value: Scripted() for c in COLORS}, seed=2, listeners=[log])
        ref._setup()
        placed = [(d["type"], d["player"]) for d in log.of("event") if d["type"].startswith("build")]
        order = ["RED", "BLUE", "WHITE", "ORANGE", "ORANGE", "WHITE", "BLUE", "RED"]
        assert placed == [(t, c) for c in order for t in ("build_settlement", "build_road")]
        for color in COLORS:
            second = ref.observe(color).players[color.value].settlements[1]
            expected = sorted(h.resource for h in ref.layout.hexes_at(second) if h.resource)
            assert sorted(r for r, n in hand(ref, color.value).items() for _ in range(n)) == expected
        assert ref.active == RED

    def test_three_players(self):
        result = play_game({"RED": Player("W"), "BLUE": Player("W"), "ORANGE": Player("W")}, seed=1)
        assert result.winner and result.seats == ["RED", "BLUE", "ORANGE"]

    @pytest.mark.parametrize("count", [2, 5])
    def test_other_player_counts_are_refused(self, count):
        names = ["RED", "BLUE", "WHITE", "ORANGE", "GREEN"][:count]
        with pytest.raises(ValueError):
            Referee({n: Player() for n in names})


class TestSeven:
    HANDS = {"RED": {"WOOD": 9}, "BLUE": {"ORE": 4, "WOOD": 4}, "WHITE": {"SHEEP": 7}}

    def test_players_choose_their_discards(self):
        ref = main_phase(
            self.HANDS,
            RED=Scripted(choose_discard=[Discard({"WOOD": 4})], choose_robber=lambda obs, options: next(o for o in options if not o.victim)),
            BLUE=Scripted(choose_discard=[Discard({"WOOD": 3, "ORE": 1})]),
        )  # fmt: skip
        roll_seven(ref)
        assert hand(ref, "RED") == {"WOOD": 5}  # 9 cards: half rounded down
        assert hand(ref, "BLUE") == {"WOOD": 1, "ORE": 3}
        assert hand(ref, "WHITE") == {"SHEEP": 7}  # 7 cards is safe
        assert events(ref, "discard", seen_by="WHITE") == [
            {"count": 4, "cards": {"WOOD": 4}},
            {"count": 4, "cards": {"WOOD": 3, "ORE": 1}},
        ]
        assert total_cards(ref.game) == [19] * 5 and ref.errors == []

    def test_nobody_sees_discards_before_choosing(self):
        ref = roll_seven(main_phase(self.HANDS))
        blue_view = ref.players[BLUE].asked("choose_discard")[0][0]
        assert blue_view.players["RED"].resource_cards == 9
        assert not [e for e in blue_view.events if e.type == "discard"]

    @pytest.mark.parametrize(
        "cards, problem",
        [({"WOOD": 3}, "exactly 4"), ({"ORE": 4}, "don't hold"), ({"WOOD": 5}, "exactly 4")],
    )
    def test_illegal_discards_are_replaced(self, cards, problem):
        ref = roll_seven(main_phase(self.HANDS, RED=Scripted(choose_discard=[Discard(cards)])))
        assert problem in ref.errors[0]["problem"]
        assert events(ref, "discard")[0] == {"count": 4, "cards": {"WOOD": 4}}

    def test_secret_discards(self):
        ref = roll_seven(main_phase(self.HANDS, config={"public_discards": False}))
        assert events(ref, "discard", seen_by="WHITE")[0] == {"count": 4}
        assert events(ref, "discard_cards", seen_by="RED") == [{"cards": {"WOOD": 4}}]

    def test_everyone_can_talk_before_it_is_resolved(self):
        talkers = {c.value: Scripted(talk=[f"{c.value} speaking"]) for c in COLORS}
        ref = roll_seven(main_phase(self.HANDS, **talkers))
        assert [m.text.split()[0] for m in ref.messages[RED]] == ["RED", "BLUE", "WHITE", "ORANGE"]
        obs, moment = ref.players[RED].asked("talk")[0]
        assert moment == "after_seven" and obs.players["RED"].resource_cards == 9
        robber_view = ref.players[RED].asked("choose_robber")[0][0]
        assert len(robber_view.messages) == 4


class TestRobber:
    def options(self, ref):
        return ref._robber_options(RED)

    def test_must_move_and_choose_a_victim_if_there_is_one(self):
        ref = main_phase({"BLUE": {"ORE": 1}})
        options = self.options(ref)
        here = ref.observe(RED).robber
        assert here not in [o.hex for o in options] and len({o.hex for o in options}) == 18
        for h in {o.hex for o in options}:
            victims = [o.victim for o in options if o.hex == h]
            assert victims == [None] or None not in victims
            assert "RED" not in victims

    def test_can_pick_a_victim_without_cards(self):
        """Lets a player keep a promise not to rob someone else on the same hex."""
        for seed in range(20):
            ref = main_phase({"BLUE": {"ORE": 2}}, seed=seed)
            both = [o for o in self.options(ref) if o.victim == "WHITE" and MoveRobber(o.hex, "BLUE") in self.options(ref)]
            if both:
                break
        ref.players[RED].script["choose_robber"] = [both[0]]
        ref._move_robber(RED)
        assert ref.errors == [] and hand(ref, "BLUE") == {"ORE": 2} and hand(ref, "RED") == {}
        assert events(ref, "steal") == [{"victim": "WHITE", "stolen": False}]
        assert ref.observe(RED).robber == both[0].hex
        assert ref.game.state.current_prompt == ActionPrompt.PLAY_TURN

    def test_friendly_robber_uses_visible_points_only(self):
        ref = main_phase(config={"friendly_robber": True})
        before = self.options(ref)  # everyone has 2 points, so only empty hexes
        assert all(o.victim is None for o in before)
        ref.game.state.player_state.update(P1_VICTORY_POINT_IN_HAND=1, P1_ACTUAL_VICTORY_POINTS=3)
        assert self.options(ref) == before
        ref.game.state.player_state["P1_VICTORY_POINTS"] = 3
        assert any(o.victim == "BLUE" for o in self.options(ref))

    def test_knight(self):
        ref = main_phase({"BLUE": {"ORE": 1}}, RED=Scripted(choose_action=[PlayKnight()]))
        give_card(ref, "KNIGHT")
        ref._main_phase(RED)
        assert len(ref.players[RED].asked("choose_robber")) == 1
        assert ref.observe(BLUE).players["RED"].played == {"KNIGHT": 1}


class TestDevCards:
    def test_knight_before_rolling(self):
        ref = main_phase(RED=Scripted(choose_before_roll=[PlayKnight()]))
        ref.game.state.player_state["P0_HAS_ROLLED"] = False
        give_card(ref, "KNIGHT")
        ref.phase = "before_roll"
        ref._before_roll(RED)
        (_, options), = ref.players[RED].asked("choose_before_roll")  # asked once: one card per turn
        assert options == [RollDice(), PlayKnight()]

    def test_year_of_plenty_asks_if_left_open(self):
        for first, asked in ((PlayYearOfPlenty(), 1), (PlayYearOfPlenty(("ORE", "WHEAT")), 0)):
            red = Scripted(choose_action=[first], choose_year_of_plenty=[PlayYearOfPlenty(("WHEAT", "ORE"))])
            ref = main_phase(RED=red)
            give_card(ref, "YEAR_OF_PLENTY")
            ref._main_phase(RED)
            assert hand(ref, "RED") == {"WHEAT": 1, "ORE": 1} and len(red.asked("choose_year_of_plenty")) == asked
            assert total_cards(ref.game) == [19] * 5 and ref.errors == []

    def test_road_building(self):
        ref = main_phase(config={"combined_trade_build": False}, RED=Scripted(choose_action=[PlayRoadBuilding()]))
        give_card(ref, "ROAD_BUILDING")
        ref._main_phase(RED)
        assert len(events(ref, "build_road")) == 2 and hand(ref, "RED") == {}
        assert not ref._has_built  # playing it doesn't end the trade phase (official FAQ)


class TestWinning:
    def test_at_the_start_of_your_turn_without_rolling(self):
        ref = main_phase()
        ref.game.state.player_state["P1_ACTUAL_VICTORY_POINTS"] = 10
        assert ref.winner is None  # it is still RED's turn
        ref._do(RED, EndTurn())
        ref._play_turn()
        assert ref.winner == BLUE and not events(ref, "roll")

    def test_game_stops_as_soon_as_someone_wins(self):
        ref = main_phase({"RED": {"WHEAT": 2, "ORE": 3, "WOOD": 4}}, RED=Scripted(choose_action=lambda obs, o: next(x for x in o if type(x).__name__ == "BuildCity")))
        ref.game.state.player_state["P0_ACTUAL_VICTORY_POINTS"] = 9
        ref._main_phase(RED)
        assert ref.winner == RED and len(ref.players[RED].asked("choose_action")) == 1

    def test_hidden_points_are_revealed_at_the_end(self):
        ref = Referee({c.value: Player() for c in COLORS}, seed=3)
        result = ref.play()
        assert events(ref, "game_end", seen_by="WHITE") == [{"victory_points": result.victory_points}]


class TestMessages:
    def talk(self, *messages, config=None, **script):
        ref = main_phase(config=config, RED=Scripted(choose_action=list(messages), **script))
        ref._main_phase(RED)
        return ref

    def test_everyone_hears_public_messages(self):
        ref = self.talk(SendMessage("I won't rob you.", to="BLUE"))
        for color in COLORS:
            (message,) = ref.messages[color]
            assert (message.sender, message.to, message.text) == ("RED", "BLUE", "I won't rob you.")
        assert len(ref.players[ORANGE].asked("on_message")) == 1 and not ref.players[RED].asked("on_message")

    def test_messages_change_nothing(self):
        ref = main_phase({"RED": {"ORE": 1}}, RED=Scripted(choose_action=[SendMessage("Take my ore!", to="BLUE")]))
        before = dict(ref.game.state.player_state)
        ref._main_phase(RED)
        assert ref.game.state.player_state == before

    def test_limits(self):
        ref = self.talk(*[SendMessage(f"message {i}") for i in range(4)], config={"max_message_chars": 5})
        assert [m.text for m in ref.messages[BLUE]] == ["messa"] * 3
        assert ref.errors[0]["problem"] == "no messages left this turn"

    def test_a_message_over_the_limit_does_not_undo_the_action(self):
        ref = self.talk(EndTurn(message="Bye"), config={"max_messages_per_turn": 0})
        assert ref.messages[BLUE] == [] and [e["kind"] for e in ref.errors] == ["dropped"]

    def test_private_messages(self):
        secret = SendMessage("Let's block ORANGE.", to="BLUE", private=True)
        assert self.talk(secret).errors[0]["problem"] == "private messages are turned off"
        ref = self.talk(secret, config={"private_messages": True})
        assert [len(ref.messages[c]) for c in (RED, BLUE, WHITE, ORANGE)] == [1, 1, 0, 0]
        assert not ref.players[ORANGE].asked("on_message")

    def test_structured_claims_and_promises_are_heard_with_the_message(self):
        said = SendMessage(
            "No ore here, and I won't rob you.",
            claims=[claims.hand("red", "ore", 0)],
            promises=[{"type": "not_rob", "player": "BLUE", "turns": 8}],
        )
        ref = self.talk(said)
        (message,) = ref.messages[BLUE]
        assert message.claims == ({"type": "hand", "player": "RED", "resource": "ORE", "count": 0, "compare": "exactly"},)
        assert message.promises == ({"type": "not_rob", "player": "BLUE", "turns": 8, "if_trade": False},)
        assert not ref.errors
        assert self.talk(SendMessage("Hi")).messages[BLUE][0].claims is None

    def test_bad_claims_are_dropped_but_the_message_is_said(self):
        said = SendMessage(
            "Hello",
            claims=[claims.points("BLUE", 3), {"type": "hand", "player": "BLUE", "resource": "ORE", "count": -1}, "lots"],
            promises=[claims.not_rob("RED", turns=4), claims.trade_later("GREEN", turns=4), {"type": "bribe"}],
        )
        ref = self.talk(said)
        (message,) = ref.messages[BLUE]
        assert message.claims == (claims.points("BLUE", 3),) and message.promises == ()
        problems = [e["problem"] for e in ref.errors]
        assert len(problems) == 5 and all(p.startswith(("claims: ", "promises: ")) for p in problems)
        assert "a promise is about another player" in problems[2] and "'GREEN' is not one of" in problems[3]

    def test_claims_need_a_message(self):
        ref = self.talk(EndTurn(claims=[claims.intent("city")]))
        assert ref.messages[BLUE] == [] and ref.errors[0]["problem"] == "claims and promises need a message"

    def test_other_players_can_talk_on_my_turn(self):
        ref = main_phase(BLUE=Scripted(on_other_turn=[SendMessage("Anyone selling ore?")]))
        ref._hear_other_players()
        assert ref.messages[RED][0].sender == "BLUE"


class TestFallbacks:
    @pytest.mark.parametrize("answer", [RuntimeError("boom"), None, 42, "EndTurn", BuildRoad((0, 1)), Discard({})])
    def test_bad_answers_go_to_the_bot(self, answer):
        log = Recorder()
        ref = main_phase(listeners=[log], RED=Scripted(choose_action=[answer]))
        ref._main_phase(RED)
        assert len(ref.errors) == 1
        assert ref.errors[0]["kind"] == ("exception" if isinstance(answer, Exception) else "illegal")
        assert log.of("decision")[0]["fallback"] is True

    def test_crashing_information_methods_are_harmless(self):
        class Crashes(Player):
            def on_event(self, obs, event):
                raise ValueError("boom")

        result = play_game({"RED": Crashes("W"), "BLUE": Player("W"), "WHITE": Player("W")}, seed=1)
        assert result.winner and result.errors[0]["method"] == "on_event"

    def test_delegate_only_works_when_asked(self):
        player = Player()
        with pytest.raises(RuntimeError):
            player.delegate()


class Slow(Player):
    """Takes its time for its first action, like a stuck agent."""

    timed = True

    def __init__(self, seconds):
        super().__init__("W")
        self.seconds = seconds

    def choose_action(self, obs, options):
        seconds, self.seconds = self.seconds, 0
        time.sleep(seconds)
        return self.delegate()


class TestTimeouts:
    def test_a_stuck_agent_is_replaced_and_can_come_back(self):
        config = GameConfig(decision_timeout=0.15, max_turns=40)
        players = {"RED": Slow(0.5), "BLUE": Player("W"), "WHITE": Player("W")}
        result = play_game(players, seed=1, config=config)
        kinds = {e["kind"] for e in result.errors}
        assert kinds == {"timeout"} and "no answer within 0.15 seconds" in result.errors[0]["problem"]

    def test_llm_agents_get_longer(self):
        class SlowLLM(Slow):
            uses_llm = True

        config = GameConfig(decision_timeout=0.01, llm_decision_timeout=5, max_turns=5)
        assert play_game({"RED": SlowLLM(0.1), "BLUE": Player("W"), "WHITE": Player("W")}, seed=1, config=config).errors == []

    def test_players_answer_an_offer_in_parallel(self):
        class Thinker(Player):
            timed = True

            def respond_to_offer(self, obs, offer, options):
                time.sleep(0.2)
                return Reject()

        ref = main_phase({"RED": {"WOOD": 1}}, RED=Scripted(choose_action=[ProposeTrade({"WOOD": 1}, {"ORE": 1})]), BLUE=Thinker(), WHITE=Thinker(), ORANGE=Thinker())
        start = time.perf_counter()
        ref._main_phase(RED)
        assert time.perf_counter() - start < 0.4 and ref.errors == []

    def test_an_agent_cannot_exit_the_program(self):
        class Quits(Player):
            timed = True

            def choose_settlement(self, obs, options):
                raise SystemExit

        result = play_game({"RED": Quits("W"), "BLUE": Player("W"), "WHITE": Player("W")}, seed=1, config=GameConfig(max_turns=2))
        assert "SystemExit" in result.errors[0]["problem"]


def test_on_game_start_comes_before_everything_else():
    red = Scripted(bot="W")
    play_game({"RED": red, "BLUE": Player("W"), "WHITE": Player("W")}, seed=1, config=GameConfig(max_turns=1))
    assert red.calls[0][0] == "on_game_start"


class TestWholeGames:
    @pytest.mark.parametrize("seed", range(12))
    def test_random_agents(self, seed):
        """Random trades, chat and garbage: the game stays consistent and always ends."""
        log = Recorder()
        players = {c.value: RandomAgent(100 * seed + i) for i, c in enumerate(COLORS)}
        ref = Referee(players, seed=seed, config=GameConfig(max_turns=250, private_messages=True), listeners=[log])
        execute, transfer = ref.game.execute, ref.game.transfer

        def checked(function):
            def call(*args, **kwargs):
                result = function(*args, **kwargs)
                assert total_cards(ref.game) == [19] * 5
                assert all(min(get_player_freqdeck(ref.game.state, c)) >= 0 for c in COLORS)
                return result

            return call

        ref.game.execute, ref.game.transfer = checked(execute), checked(transfer)
        result = ref.play()
        assert result.winner or result.turns == 250
        assert result.trades > 5 and result.errors

        # The log's true state matches the game, and each trade moves exactly the cards announced.
        seqs = [d["seq"] for _, d in log.records]
        assert seqs == sorted(set(seqs))
        state = None
        for i, (kind, data) in enumerate(log.records):
            if kind == "state":
                state = data["players"]
            if kind == "event" and data["type"] == "trade":
                after = next(d for k, d in log.records[i:] if k == "state")["players"]
                (a, a_gave), (b, b_gave) = data["data"]["gave"].items()
                for who, gave, got in ((a, a_gave, b_gave), (b, b_gave, a_gave)):
                    for r in ("WOOD", "BRICK", "SHEEP", "WHEAT", "ORE"):
                        change = after[who]["hand"].get(r, 0) - state[who]["hand"].get(r, 0)
                        assert change == got.get(r, 0) - gave.get(r, 0)
        json.dumps(plain(log.records[::25]))

    @pytest.mark.parametrize("seed", range(5))
    def test_bots(self, seed):
        result = play_game({c.value: Player() for c in COLORS}, seed=seed)
        assert result.winner and result.errors == []
        assert result.victory_points[result.winner] >= 10

    @pytest.mark.parametrize("bot", ["R", "W", "VP", "F", "AB:1", "AB:2:base:True"])
    def test_every_fast_bot_can_sit_at_the_table(self, bot):
        players = {"RED": Player(bot), "BLUE": Player("W"), "WHITE": Player("W")}
        result = play_game(players, seed=4, config=GameConfig(max_turns=40))
        assert result.errors == []

    def test_turn_limit(self):
        result = play_game({c.value: Player() for c in COLORS}, seed=0, config=GameConfig(max_turns=5))
        assert (result.winner, result.turns) == (None, 5)

    def test_same_seed_same_game_in_another_process(self):
        code = (
            "from catan import *; from tests.random_agent import RandomAgent\n"
            "p = {'RED': RandomAgent(1), 'BLUE': Player(), 'WHITE': RandomAgent(2), 'ORANGE': Player('W')}\n"
            "r = Referee(p, seed=5, config=GameConfig(max_turns=60)); r.play()\n"
            "print(r.events, r.messages)"
        )
        outputs = {
            subprocess.run(
                [sys.executable, "-c", code],
                env={**os.environ, "PYTHONHASHSEED": str(n)},
                capture_output=True, text=True, check=True,
            ).stdout
            for n in (1, 2)
        }
        assert len(outputs) == 1 and len(outputs.pop()) > 1000

    def test_listeners_do_not_change_the_game(self):
        def play(listeners):
            players = {c.value: RandomAgent(i) for i, c in enumerate(COLORS)}
            ref = Referee(players, seed=1, config=GameConfig(max_turns=50), listeners=listeners)
            ref.play()
            return ref.events, ref.messages

        assert play([]) == play([Recorder()])
