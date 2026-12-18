"""Write a short game log by hand, to test the analysis on events with known answers."""

from catan.board import read_layout
from catan.config import GameConfig
from catan.engine import LiarsGame
from catan.log import GameLog
from tests.helpers import COLORS

SEATS = ["RED", "BLUE", "WHITE", "ORANGE"]
BOARD = read_layout(LiarsGame(COLORS, seed=1, config=GameConfig()).state.board.map).to_dict()


class Story:
    """Every method adds records. Turns go round the table: RED plays turns 1, 5, 9..."""

    def __init__(self, **hands):
        self.players = {
            c: {"hand": dict(hands.get(c, {})), "dev_cards": {}, "vp": 2, "visible_vp": 2} for c in SEATS
        }
        self.turn, self.phase, self.records, self.offers = 0, "main", [], 0
        self.add("header", seed=1, seats=SEATS, names={c: c.title() for c in SEATS}, config={"vps_to_win": 10}, board=BOARD, robber=0)
        self.state()
        gains = {c: h for c, h in hands.items() if h}
        self.event("production", None, gains=gains, shortage=[])

    def add(self, type, **data):
        self.records.append({"type": type, "seq": len(self.records) + 1, "turn": self.turn, "phase": self.phase, **data})
        return len(self.records)

    def event(self, kind, player, visible_to=None, **data):
        return self.add("event", event=kind, player=player, data=data, visible_to=visible_to, time=0)

    def state(self):
        copy = {c: p | {"hand": {r: n for r, n in p["hand"].items() if n}, "dev_cards": dict(p["dev_cards"])} for c, p in self.players.items()}
        self.add("state", players=copy, bank={}, dev_cards_left=20)

    def points(self, **points):
        for color, n in points.items():
            self.players[color] |= {"vp": n, "visible_vp": n}
        self.state()
        return self

    def go_to(self, turn):
        """Play empty turns until this one has started."""
        while self.turn < turn:
            self.turn += 1
            self.event("turn_start", SEATS[(self.turn - 1) % 4])
        return self

    def say(self, sender, text, to=None, offer_id=None, reasoning="", claims=None, promises=None):
        """``claims`` and ``promises`` are lists in the fixed form of catan/claims.py."""
        self.add(
            "message", sender=sender, text=text, to=to, private=False, offer_id=offer_id, reasoning=reasoning, time=0,
            claims=claims, promises=promises,
        )  # fmt: skip
        return self

    def offer(self, proposer, give, want, to=None, unbacked=False, reasoning=""):
        self.offers += 1
        to = [to] if to else [c for c in SEATS if c != proposer]
        offer = {"id": self.offers, "proposer": proposer, "to": to, "give": give, "want": want, "parent_id": None, "round": 1}
        self.add("offer", offer=offer, unbacked=unbacked, reasoning=reasoning)
        self.event("offer", proposer, offer_id=self.offers, to=to, give=give, want=want, parent_id=None)
        return self.offers

    def answer(self, player, answer, offer_id=None):
        self.event("response", player, offer_id=offer_id or self.offers, answer=answer)
        return self

    def trade(self, a, a_gave, b, b_gave, text=None, reasoning=""):
        """An offer from ``a`` to ``b`` that goes through. ``text`` is said with the offer."""
        offer_id = self.offer(a, a_gave, b_gave, to=b)
        if text:
            self.say(a, text, offer_id=offer_id, reasoning=reasoning)
        self.answer(b, "accept")
        if a_gave and b_gave:
            self.event("trade", a, offer_id=offer_id, gave={a: a_gave, b: b_gave})
        else:
            giver, taker = (a, b) if a_gave else (b, a)
            self.event("gift", giver, **{"offer_id": offer_id, "from": giver, "to": taker, "cards": a_gave or b_gave})
        for who, cards, sign in ((a, a_gave, -1), (b, a_gave, 1), (b, b_gave, -1), (a, b_gave, 1)):
            hand = self.players[who]["hand"]
            for r, n in cards.items():
                hand[r] = hand.get(r, 0) + sign * n
        self.state()
        return self

    def rob(self, player, victim, hex=3):
        self.event("robber", player, hex=hex, victim=victim)
        return self

    def reasons(self, player, reasoning, method="choose_action"):
        self.add("decision", player=player, method=method, decision={"type": "EndTurn", "reasoning": reasoning}, bot=None, fallback=False)
        return self

    def end(self, winner=None):
        points = {c: p["vp"] for c, p in self.players.items()}
        self.add("result", seed=1, winner=winner, turns=self.turn, victory_points=points, trades=0, errors=[])
        return GameLog(self.records)
