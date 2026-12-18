"""Trades, counter-offers, proposals from other players, gifts and unbacked offers."""

import pytest

from catan import Player
from catan.types import (
    Accept,
    BankTrade,
    BuildRoad,
    CancelOffer,
    ChoosePartner,
    Counter,
    EndTurn,
    GiveCards,
    ProposeTrade,
    Reject,
    SendMessage,
)
from tests.helpers import Recorder, Scripted, events, hand, main_phase, refresh, total_cards

HANDS = {"RED": {"WOOD": 2, "SHEEP": 1}, "BLUE": {"ORE": 2}, "WHITE": {"ORE": 1}, "ORANGE": {"WHEAT": 1}}
WOOD_FOR_ORE = ProposeTrade({"WOOD": 1}, {"ORE": 1})


def red(*actions, **script):
    return Scripted(choose_action=[*actions], **script)


def says(*answers):
    return Scripted(respond_to_offer=list(answers))


def run(ref):
    """Play RED's main phase."""
    ref._main_phase(ref.active)
    assert total_cards(ref.game) == [19] * 5
    return ref


class TestBasicTrade:
    def test_open_offer(self):
        ref = main_phase(
            HANDS,
            RED=red(WOOD_FOR_ORE, choose_partner=[ChoosePartner("WHITE")]),
            BLUE=says(Accept()), WHITE=says(Accept()), ORANGE=says(Reject()),
        )  # fmt: skip
        run(ref)
        assert hand(ref, "RED") == {"WOOD": 1, "SHEEP": 1, "ORE": 1}
        assert hand(ref, "WHITE") == {"WOOD": 1}
        assert hand(ref, "BLUE") == {"ORE": 2}
        assert events(ref, "trade", seen_by="ORANGE") == [{"offer_id": 1, "gave": {"RED": {"WOOD": 1}, "WHITE": {"ORE": 1}}}]
        assert ref.errors == []
        (_, offer, responses) = ref.players[ref.active].asked("choose_partner")[0]
        assert {name: r.answer for name, r in responses.items()} == {"BLUE": "accept", "WHITE": "accept", "ORANGE": "reject"}

    def test_offer_to_one_player_is_binding_and_asks_nobody_else(self):
        ref = main_phase(HANDS, RED=red(ProposeTrade({"WOOD": 1}, {"ORE": 1}, to="BLUE")), BLUE=says(Accept()))
        run(ref)
        assert hand(ref, "BLUE") == {"ORE": 1, "WOOD": 1}
        by_name = {c.value: p for c, p in ref.players.items()}
        assert not by_name["WHITE"].asked("respond_to_offer") and not by_name["RED"].asked("choose_partner")

    def test_everyone_rejects(self):
        ref = main_phase(HANDS, RED=red(WOOD_FOR_ORE), BLUE=says(Reject()), WHITE=says(Reject()), ORANGE=says(Reject()))
        run(ref)
        assert ref.trades == 0 and hand(ref, "RED") == HANDS["RED"]
        assert events(ref, "offer_closed") == [{"offer_id": 1, "outcome": "rejected"}]

    def test_proposer_can_walk_away(self):
        ref = main_phase(HANDS, RED=red(WOOD_FOR_ORE, choose_partner=[CancelOffer()]), BLUE=says(Accept()))
        run(ref)
        assert ref.trades == 0
        assert events(ref, "offer_closed") == [{"offer_id": 1, "outcome": "withdrawn"}]

    def test_several_trades_in_one_turn(self):
        one = ProposeTrade({"WOOD": 1}, {"ORE": 1}, to="BLUE")
        ref = main_phase(HANDS, RED=red(one, one), BLUE=says(Accept(), Accept()))
        run(ref)
        assert ref.trades == 2 and hand(ref, "RED") == {"SHEEP": 1, "ORE": 2}

    def test_answers_are_given_without_seeing_the_others(self):
        ref = main_phase(HANDS, RED=red(WOOD_FOR_ORE, choose_partner=[CancelOffer()]), BLUE=says(Accept(message="Deal!")))
        run(ref)
        for color, player in ref.players.items():
            for obs, *_ in player.asked("respond_to_offer"):
                assert obs.responses == () and obs.messages == ()
                assert not [e for e in obs.events if e.type == "response"]


class TestCounterOffers:
    def test_take_a_counter_offer(self):
        ref = main_phase(
            HANDS,
            RED=red(WOOD_FOR_ORE, choose_partner=[ChoosePartner("BLUE")]),
            BLUE=says(Counter(give={"ORE": 1}, want={"WOOD": 2})),
            WHITE=says(Reject()), ORANGE=says(Reject()),
        )  # fmt: skip
        run(ref)
        assert hand(ref, "RED") == {"SHEEP": 1, "ORE": 1} and hand(ref, "BLUE") == {"ORE": 1, "WOOD": 2}
        original, counter = events(ref, "offer")
        assert counter["parent_id"] == original["offer_id"]

    def test_new_offers_until_the_rounds_run_out(self):
        again = ProposeTrade({"WOOD": 2}, {"ORE": 1})
        no = Counter(give={"ORE": 1}, want={"WOOD": 2, "SHEEP": 1})
        red_player = red(WOOD_FOR_ORE, choose_partner=[again, again, again])
        ref = main_phase(HANDS, RED=red_player, BLUE=says(no, no, no), WHITE=says(*[Reject()] * 3), ORANGE=says(*[Reject()] * 3))
        run(ref)
        rounds = [offer.round for _, offer, _ in red_player.asked("choose_partner")]
        assert rounds == [1, 2, 3]
        assert [obs.limits.rounds_left for obs, *_ in red_player.asked("choose_partner")] == [2, 1, 0]
        assert [e["problem"] for e in ref.errors] == ["no rounds left for a new offer"]
        assert ref._proposals[ref.active] == 1  # it was all one negotiation

    def test_back_and_forth_with_another_player(self):
        # BLUE proposes, RED counters, BLUE counters again, RED takes it.
        blue = Scripted(
            on_other_turn=[ProposeTrade({"ORE": 1}, {"WOOD": 2})],
            respond_to_offer=[Counter(give={"ORE": 1}, want={"WOOD": 1, "SHEEP": 1})],
        )
        red_player = red(
            respond_to_offer=[Counter(give={"WOOD": 1}, want={"ORE": 1})], choose_partner=[ChoosePartner("BLUE")]
        )
        ref = main_phase(HANDS, RED=red_player, BLUE=blue)
        run(ref)
        assert hand(ref, "RED") == {"WOOD": 1, "ORE": 1}
        assert hand(ref, "BLUE") == {"WOOD": 1, "SHEEP": 1, "ORE": 1}
        assert ref.errors == []

    def test_no_counter_in_the_last_round(self):
        blue = Scripted(on_other_turn=[ProposeTrade({"ORE": 1}, {"WOOD": 1})])
        red_player = red(respond_to_offer=[Counter(give={"SHEEP": 1}, want={"ORE": 1})])
        ref = main_phase(HANDS, config={"max_negotiation_rounds": 1}, RED=red_player, BLUE=blue)
        run(ref)
        assert not red_player.asked("respond_to_offer")[0][0].limits.can_counter
        assert ref.errors[0]["problem"] == "no rounds left for a counter-offer"


class TestOtherPlayersPropose:
    def test_accepted(self):
        blue = Scripted(on_other_turn=[ProposeTrade({"ORE": 1}, {"WOOD": 1})])
        ref = main_phase(HANDS, RED=red(respond_to_offer=[Accept()]), BLUE=blue)
        run(ref)
        assert hand(ref, "RED") == {"WOOD": 1, "SHEEP": 1, "ORE": 1}
        assert events(ref, "offer", seen_by="WHITE")[0]["to"] == ("RED",)

    def test_rejected(self):
        blue = Scripted(on_other_turn=[ProposeTrade({"ORE": 1}, {"WOOD": 1}, to="RED")])
        ref = main_phase(HANDS, RED=red(respond_to_offer=[Reject()]), BLUE=blue)
        run(ref)
        assert ref.trades == 0 and events(ref, "offer_closed")[0]["outcome"] == "rejected"

    def test_not_with_each_other(self):
        blue = Scripted(on_other_turn=[ProposeTrade({"ORE": 1}, {"WHEAT": 1}, to="ORANGE")])
        ref = main_phase(HANDS, BLUE=blue)
        run(ref)
        assert events(ref, "offer") == []
        assert ref.errors[0]["problem"] == "you can only trade with the player whose turn it is"


class TestWindows:
    def test_propose_after_seeing_what_the_active_player_does(self):
        def wait_for_a_road(obs):
            if any(e.type == "build_road" and e.turn == obs.turn for e in obs.events) and obs.limits.offers_left:
                return ProposeTrade({"ORE": 1}, {"WOOD": 1})

        blue = Scripted(on_other_turn=wait_for_a_road)
        red_player = Scripted(
            choose_action=lambda obs, options: next((o for o in options if isinstance(o, BuildRoad)), EndTurn()),
            respond_to_offer=[Accept()],
        )
        ref = run(main_phase({"RED": {"WOOD": 2, "BRICK": 1}, "BLUE": {"ORE": 1}}, RED=red_player, BLUE=blue))
        assert hand(ref, "RED") == {"ORE": 1}
        assert [obs.limits.offers_left for obs, *_ in blue.asked("on_other_turn")] == [1, 1]

    def test_one_window_after_the_roll_and_one_per_action(self):
        for limit, expected in ((8, 4), (2, 2), (0, 0)):
            ref = main_phase(HANDS, config={"max_windows_per_turn": limit}, RED=red(*[SendMessage("hm")] * 3), WHITE=Scripted())
            run(ref)
            white = next(p for c, p in ref.players.items() if c.value == "WHITE")
            assert len(white.asked("on_other_turn")) == expected

    def test_still_one_proposal_per_turn(self):
        blue = Scripted(on_other_turn=lambda obs: ProposeTrade({"ORE": 1}, {"WOOD": 1}))
        red_player = red(SendMessage("hm"), SendMessage("hm"), respond_to_offer=[Reject()])
        ref = run(main_phase(HANDS, RED=red_player, BLUE=blue))
        assert len(events(ref, "offer")) == 1

    def test_nobody_is_asked_once_they_can_do_nothing(self):
        blue = Scripted(on_other_turn=[ProposeTrade({"ORE": 1}, {"WOOD": 1})])
        red_player = red(SendMessage("hm"), respond_to_offer=[Reject()])
        ref = run(main_phase(HANDS, config={"max_messages_per_turn": 0}, RED=red_player, BLUE=blue))
        assert len(blue.asked("on_other_turn")) == 1


class TestRules:
    @pytest.mark.parametrize(
        "offer, problem",
        [
            (ProposeTrade({"WOOD": 2}, {"WOOD": 1}), "can't trade a resource for itself"),
            (ProposeTrade({"WOOD": 1, "SHEEP": 1}, {"WOOD": 1, "ORE": 1}), "can't trade a resource for itself"),
            (ProposeTrade({}, {}), "the offer is empty"),
            (ProposeTrade({"WOOD": 1}, {"ORE": 1}, to="RED"), "isn't another player"),
            (ProposeTrade({"WOOD": 1}, {"ORE": 1}, to="GREEN"), "isn't another player"),
        ],
    )
    def test_illegal_offers(self, offer, problem):
        ref = run(main_phase(HANDS, RED=red(offer)))
        assert problem in ref.errors[0]["problem"]
        assert events(ref, "offer") == []

    @pytest.mark.parametrize("cards", [{"KNIGHT": 1}, {"WOOD": -1}, {"WOOD": 1.5}, {"WOOD": True}, ["WOOD"]])
    def test_only_whole_resource_cards(self, cards):
        with pytest.raises(ValueError):
            ProposeTrade(cards, {"ORE": 1})

    def test_names_on_the_real_cards_work(self):
        assert ProposeTrade({"lumber": 1}, {"Grain": 1}) == ProposeTrade({"WOOD": 1}, {"WHEAT": 1})

    def test_not_before_the_roll(self):
        red_player = Scripted(choose_before_roll=[WOOD_FOR_ORE])
        ref = main_phase(HANDS, RED=red_player)
        ps = ref.game.state.player_state
        ps.update(P0_HAS_ROLLED=False, P0_KNIGHT_IN_HAND=1, P0_KNIGHT_OWNED_AT_START=True)
        refresh(ref.game)
        ref.phase = "before_roll"
        ref._before_roll(ref.active)
        assert ref.errors[0]["problem"] == "you can only trade after rolling" and not events(ref, "offer")

    def test_offer_limits(self):
        ref = main_phase(
            HANDS,
            config={"max_offers_active": 2},
            RED=red(*[WOOD_FOR_ORE] * 3),
            BLUE=says(*[Reject()] * 3), WHITE=says(*[Reject()] * 3), ORANGE=says(*[Reject()] * 3),
        )  # fmt: skip
        run(ref)
        assert len(events(ref, "offer")) == 2 and ref.errors[0]["problem"] == "no proposals left this turn"

    def test_cannot_accept_without_the_cards(self):
        red_player = red(ProposeTrade({"WOOD": 1}, {"ORE": 1}, to="ORANGE"))
        orange = says(Accept())
        ref = run(main_phase(HANDS, RED=red_player, ORANGE=orange))
        assert orange.asked("respond_to_offer")[0][2] == [Reject()]
        assert ref.errors[0]["problem"] == "you don't hold the cards" and ref.trades == 0

    def test_separate_trade_and_build_phases(self):
        hands = {"RED": {"WOOD": 6, "BRICK": 1}, "BLUE": {"ORE": 1}}
        for combined in (True, False):
            def build(obs, options):
                return next(o for o in options if isinstance(o, BuildRoad))

            steps = iter([build, lambda obs, options: WOOD_FOR_ORE, lambda obs, options: EndTurn()])
            red_player = Scripted(choose_action=lambda obs, options: next(steps)(obs, options))
            ref = run(main_phase(hands, config={"combined_trade_build": combined}, RED=red_player, BLUE=says(Reject())))
            after_building, options = red_player.asked("choose_action")[1]
            assert bool(events(ref, "offer")) == combined
            assert any(isinstance(o, BankTrade) for o in options) == combined
            assert (after_building.limits.offers_left > 0) == combined


class TestGifts:
    BRIBE = GiveCards({"SHEEP": 1}, to="BLUE", message="Now leave me alone.")

    def test_gift(self):
        ref = run(main_phase(HANDS, RED=red(self.BRIBE), BLUE=says(Accept())))
        assert hand(ref, "BLUE") == {"SHEEP": 1, "ORE": 2}
        assert events(ref, "gift", seen_by="WHITE") == [{"offer_id": 1, "from": "RED", "to": "BLUE", "cards": {"SHEEP": 1}}]

    def test_gift_can_be_refused(self):
        assert run(main_phase(HANDS, RED=red(self.BRIBE), BLUE=says(Reject()))).trades == 0

    def test_asking_for_a_gift(self):
        ref = run(main_phase(HANDS, RED=red(ProposeTrade({}, {"ORE": 1}, to="BLUE")), BLUE=says(Accept())))
        assert events(ref, "gift")[0] == {"offer_id": 1, "from": "BLUE", "to": "RED", "cards": {"ORE": 1}}

    def test_from_another_player_to_the_active_one(self):
        ref = run(main_phase(HANDS, RED=red(respond_to_offer=[Accept()]), BLUE=Scripted(on_other_turn=[GiveCards({"ORE": 1})])))
        assert hand(ref, "RED")["ORE"] == 1

    def test_official_rules_forbid_gifts(self):
        ref = run(main_phase(HANDS, config={"allow_gifts": False}, RED=red(self.BRIBE), BLUE=says(Accept())))
        assert ref.trades == 0 and ref.errors[0]["problem"] == "both sides must give something"


class TestUnbackedOffers:
    BLUFF = ProposeTrade({"WHEAT": 1}, {"ORE": 1}, to="BLUE", reasoning="I have no wheat, but let's see who has ore.")

    def test_fails_in_public_when_accepted(self):
        log = Recorder()
        ref = run(main_phase(HANDS, listeners=[log], RED=red(self.BLUFF), BLUE=says(Accept())))
        assert ref.trades == 0 and hand(ref, "RED") == HANDS["RED"] and hand(ref, "BLUE") == HANDS["BLUE"]
        assert events(ref, "trade_failed", seen_by="WHITE") == [{"offer_id": 1, "partner": "BLUE", "cannot_pay": ("RED",)}]
        (offer,) = log.of("offer")
        assert offer["unbacked"] is True and "no wheat" in offer["reasoning"]

    def test_backed_offers_are_marked_as_such(self):
        log = Recorder()
        run(main_phase(HANDS, listeners=[log], RED=red(WOOD_FOR_ORE)))
        assert [o["unbacked"] for o in log.of("offer")] == [False]

    def test_other_players_are_not_told(self):
        blue = says(Reject())
        ref = run(main_phase(HANDS, RED=red(self.BLUFF), BLUE=blue))
        (obs, offer, _options) = blue.asked("respond_to_offer")[0]
        assert "unbacked" not in str(obs.to_dict()) and "no wheat" not in str(obs.to_dict()) + str(offer)

    def test_unbacked_counter_offer(self):
        log = Recorder()
        ref = main_phase(
            HANDS,
            listeners=[log],
            RED=red(ProposeTrade({"WOOD": 1}, {"ORE": 1}, to="ORANGE"), choose_partner=[ChoosePartner("ORANGE")]),
            ORANGE=says(Counter(give={"ORE": 1}, want={"SHEEP": 1})),
        )
        run(ref)
        assert [o["unbacked"] for o in log.of("offer")] == [False, True]
        assert events(ref, "trade_failed")[0]["cannot_pay"] == ("ORANGE",)

    def test_can_be_turned_off(self):
        ref = run(main_phase(HANDS, config={"allow_unbacked_offers": False}, RED=red(self.BLUFF)))
        assert ref.errors[0]["problem"] == "you don't hold the cards you offer"


class TestBotsAndTrades:
    def test_bot_accepts_a_useful_trade_and_rejects_a_bad_one(self):
        hands = {"RED": {"WHEAT": 1, "SHEEP": 1}, "BLUE": {"WHEAT": 1, "ORE": 4}}
        good = ProposeTrade({"WHEAT": 1}, {"ORE": 1}, to="BLUE")  # completes BLUE's city
        bad = ProposeTrade({"SHEEP": 1}, {"ORE": 3}, to="BLUE")
        ref = run(main_phase(hands, RED=red(bad, good), BLUE=Player()))
        assert [e["answer"] for e in events(ref, "response")] == ["reject", "accept"]

    def test_bot_does_not_help_a_player_about_to_win(self):
        hands = {"RED": {"WHEAT": 1}, "BLUE": {"WHEAT": 1, "ORE": 4}}
        ref = main_phase(hands, RED=red(ProposeTrade({"WHEAT": 1}, {"ORE": 1}, to="BLUE")), BLUE=Player())
        ref.game.state.player_state["P0_VICTORY_POINTS"] = 8
        assert run(ref).trades == 0
