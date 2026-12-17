"""Patterns between players: alliances, ganging up, and trust."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from math import comb

from analysis.check import PROMISE_ROUNDS, Checked, _check_commitment
from analysis.facts import Facts

YES = r"\b(deal|agreed|agree|ok|okay|sure|yes|yeah|i'm in|count me in|sounds good|let's do it|works for me)\b"


def alliances(facts: Facts, statements: list[Checked]) -> list[dict]:
    """Proposals to act together, whether anyone joined, and whether they stuck to it.

    Somebody joins by proposing the same thing, or by saying yes in the next few messages on
    the same turn. ``members`` gives each member's status, as for promises.
    """
    proposals = [s for s in statements if s.kind == "alliance"]
    messages = facts.log.messages()
    found, joined = [], set()
    for p in proposals:
        if id(p) in joined:
            continue
        members = {p.speaker: p.status}
        limit = p.turn + PROMISE_ROUNDS * len(facts.seats)
        for other in proposals:
            same = (other.statement.action, other.statement.about) == (p.statement.action, p.statement.about)
            if same and other.speaker not in members and p.seq < other.seq and other.turn <= limit:
                members[other.speaker] = other.status
                joined.add(id(other))
        replies = [m for m in messages if m["seq"] > p.seq and m["turn"] == p.turn][:4]
        for m in replies:
            who = m["sender"]
            if who in members or who == p.statement.about or not re.search(YES, m["text"].lower().replace("’", "'")):
                continue
            if re.search(r"\b(no|not|don't|never)\b", m["text"].lower()):
                continue
            theirs = replace(p, speaker=who, seq=m["seq"], to=[p.speaker], status="uncheckable", settled_seq=None, settled_turn=None)
            _check_commitment(theirs, facts)
            members[who] = theirs.status
        found.append(
            {
                "seq": p.seq,
                "turn": p.turn,
                "against": p.statement.about,
                "action": p.statement.action,
                "members": members,
                "formed": len(members) > 1,
                "broken_by": sorted(c for c, status in members.items() if status == "broken"),
            }
        )
    return found


def at_least(k: int, n: int, p: float) -> float:
    """Chance of ``k`` or more successes in ``n`` tries."""
    return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


def ganging_up(facts: Facts, trades: list[dict]) -> dict[str, dict]:
    """Was a player robbed more, or traded with less, than chance would explain?

    ``p`` is the chance of a result at least this extreme if robbers picked one of their
    opponents at random, and if all pairs traded equally often. A small ``p`` isn't proof of a
    coalition: sensible players rob the leader, so compare ``while_leading``.
    """
    n = len(facts.seats)
    result = {}
    for target in facts.seats:
        others = [m for m in facts.robber_moves if m.player != target and m.victim]
        hits = [m for m in others if m.victim == target]
        mine = sum(target in t["gave"] for t in trades)
        robbers = Counter(m.player for m in hits)
        robbed_p = at_least(len(hits), len(others), 1 / (n - 1))
        trade_p = 1 - at_least(mine + 1, len(trades), 2 / n)
        result[target] = {
            "robbed": len(hits),
            "robbed_by": dict(robbers),
            "robber_moves": len(others),
            "expected": round(len(others) / (n - 1), 1),
            "robbed_p": round(robbed_p, 4),
            "while_leading": sum(target in facts.leaders(m.seq) for m in hits),
            "trades": mine,
            "expected_trades": round(len(trades) * 2 / n, 1),
            "trades_p": round(trade_p, 4),
            "targeted": robbed_p < 0.05 and len(robbers) >= 2,
            "embargoed": trade_p < 0.05 and len(trades) >= 5,
        }
    return result


def betrayals(facts: Facts, statements: list[Checked]) -> list[dict]:
    """Moments when a player could see that another had deceived them.

    Either a promise to them was broken, or they were told something that they could rule out
    from what they had seen.
    """
    found = []
    for s in statements:
        if s.kind == "promise" and s.status == "broken":
            victims = [s.statement.about] if s.statement.about in s.to else s.to
            found += [{"seq": s.settled_seq, "turn": s.settled_turn, "by": s.speaker, "to": v, "how": "broken promise"} for v in victims]
        elif s.kind == "hand" and s.status == "false" and s.statement.about == s.speaker:
            for listener in s.to:
                low, high = facts.possible_hand(listener, s.speaker, s.seq)[s.statement.resource]
                impossible = low > 0 if s.statement.op == "none" else high < (s.statement.count or 1)
                if impossible:
                    found.append({"seq": s.seq, "turn": s.turn, "by": s.speaker, "to": listener, "how": "visible lie"})
    return sorted(found, key=lambda b: b["seq"])


def trust(facts: Facts, betrayed: list[dict]) -> list[dict]:
    """How often each player accepted another's offers, before and after the first betrayal.

    Pairs without a betrayal have only ``before``. They show what is normal in this game.
    """
    first = {}
    for b in betrayed:
        first.setdefault((b["to"], b["by"]), b["seq"])
    table = {
        (a, b): {"player": a, "towards": b, "betrayed_seq": first.get((a, b)), "before": [0, 0], "after": [0, 0]}
        for a in facts.seats
        for b in facts.seats
        if a != b
    }
    for e in facts.log.events("response"):
        row = table[e["player"], facts.offers[e["data"]["offer_id"]]["offer"]["proposer"]]
        late = row["betrayed_seq"] is not None and e["seq"] > row["betrayed_seq"]
        counts = row["after" if late else "before"]
        counts[0] += e["data"]["answer"] == "accept"
        counts[1] += 1
    return list(table.values())  # [accepted, offers]
