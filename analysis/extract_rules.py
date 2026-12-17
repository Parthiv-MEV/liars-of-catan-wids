"""Find claims and promises with simple patterns. No model needed, but it misses a lot.

Works on typical short English messages. Used when no LLM is available, and to check the LLM.
"""

from __future__ import annotations

import re

from analysis.statements import YOU, Statement, normalize

NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
NUMBERS |= {"a": 1, "an": 1, "single": 1, "couple": 2}
WORDS = {
    "WOOD": r"woods?|lumber|logs?|timber",
    "BRICK": r"bricks?|clay",
    "SHEEP": r"sheeps?|wool",
    "WHEAT": r"wheats?|grain",
    "ORE": r"ores?|rocks?|stones?",
}
RES = "(?:" + "|".join(WORDS.values()) + ")"
COLOR = r"(?:red|blue|white|orange)"
NUM = r"(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|an?)"
WHO = rf"(?:you|{COLOR}|anyone|anybody|him|her|them)"

#: Having and not having.
NOT_HAVE = (
    r"(?:(?:have|has|had|got|with|holding|there'?s|is|,|^|honestly)\s+(?:absolutely |literally )?(?:no|zero|0)(?: more)?"
    r"|(?:do not|does not|did not|have not|has not|ain't) (?:have|got|hold|own)(?: got)?(?: any| a single| a| even one| even a single| enough)?(?: more)?"
    r"|(?:all |fresh |completely )?out of|(?:ran|run) out of|lack(?:s|ing)?(?: any)?"
    r"|^no)"
)
SOME = r"(?:some|plenty of|lots of|loads of|a lot of|a bunch of|a pile of|piles of|tons of|too much|too many|extra|spare|enough|many)"
HAVE = r"(?:have|has|had|got|hold|holds|holding|own|owns|sitting on|sits on|hoarding|hoards|hiding|keeping|full of)"
LEAST = r"(?:at least|more than|over)"
MOST = r"(?:at most|only|just|no more than)"

ROB = r"(?:rob|robbing|steal from|stealing from|block|blocking|target|targeting|hit|come after|coming after|go after|going after)"
ROBBER_ON = rf"(?:(?:put|putting|place|placing|move|moving|send|sending) (?:the |my )?robber (?:on|onto|to|at|next to) )"
WILL = r"(?:i will|i am going to|i am gonna|i shall|we will|and i|then i)"
WONT = r"(?:will not|will never|am not going to|am not gonna|promise not to|promise i will not|swear not to|do not|never|would not)"


def extract(text: str, speaker: str, addressee: str | None, seats: list[str]) -> list[Statement]:
    """All statements the patterns can find.

    Args:
        addressee: who "you" is: a player, ``YOU`` for several players, or None if it isn't clear.
        seats: the players, and ``YOU`` if it is used.
    """
    found: list[Statement] = []
    for sentence in _sentences(text):
        found += _from_sentence(sentence, speaker, addressee, seats)
    unique = {}
    for s in found:
        unique.setdefault(s.short(), normalize(s))
    return list(unique.values())


def _sentences(text: str) -> list[str]:
    text = text.lower().replace("’", "'")
    for short, long in (
        (r"\bwon't\b", "will not"), (r"\bcan't\b", "can not"), (r"n't\b", " not"), (r"\bi'm\b", "i am"),
        (r"\bi'll\b", "i will"), (r"\bi've\b", "i have"), (r"\bi'd\b", "i would"), (r"\byou'll\b", "you will"),
        (r"\byou're\b", "you are"), (r"\bwe'll\b", "we will"), (r"\blet's\b", "let us"), (r"\bgonna\b", "going to"),
        (rf"\b({COLOR}|he|she|it|that)'s\b", r"\1 is"), (r"\bthey're\b", "they are"),
        (r"\bhave got\b", "have"), (r"\bhas got\b", "has"),
    ):  # fmt: skip
        text = re.sub(short, long, text)
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n", text) if s.strip()]


def _resource(text: str) -> str:
    return next(name for name, words in WORDS.items() if re.fullmatch(words, text))


def _number(text: str) -> int:
    return int(text) if text.isdigit() else NUMBERS[text]


def _from_sentence(sentence: str, speaker: str, addressee: str | None, seats: list[str]) -> list[Statement]:
    if sentence.endswith("?") and not re.search(r"\btruce\b", sentence):
        return []
    quote = sentence

    def player(word: str | None) -> str | None:
        if word in ("i", "we", "me", "my", None):
            return speaker
        if word in ("you", "your"):
            return addressee
        return word.upper() if word.upper() in seats else None

    out = []
    condition = _condition(sentence)
    turns = _duration(sentence, len([c for c in seats if c != YOU]))
    hypothetical = re.match(rf"if i had (?:any |some |more |an? )?({RES})\b", sentence)
    if hypothetical:
        return [Statement("hand", speaker, _resource(hypothetical[1]), "none", quote=quote)]

    # ----- What people hold. One clause at a time, so that each has one subject. -----
    subject = "i"
    for clause in re.split(r",\s*|\bbut\b|\bbecause\b|\bso\b|\band (?=i\b|red\b|blue\b|white\b|orange\b)", sentence):
        clause = clause.strip()
        if re.match(r"(?:if|unless|when|once)\b", clause):
            continue
        who = re.match(rf"(?:and |well |sorry |honestly )?(i|you|we|{COLOR})\b", clause)
        # "I think Orange is holding two sheep" is about Orange.
        other = re.search(rf"\b(you|{COLOR}) (?:\w+ )?(?:{HAVE}|must|does|do|is|are)\b", clause)
        subject = other[1] if other else who[1] if who else subject
        about = player(subject)
        for m in re.finditer(rf"{NOT_HAVE} ((?:{RES})(?:(?:,| or| and| nor)(?: no)? {RES})*)\b", clause):
            for word in re.findall(RES, m[1]):
                out.append(Statement("hand", about, _resource(word), "none", quote=quote))
        if re.search(rf"\b(?:last|my) {RES} is gone\b", clause):
            out.append(Statement("hand", about, _resource(re.search(rf"({RES}) is gone", clause)[1]), "none", quote=quote))
        if re.search(rf"\b{HAVE}\b", clause) and not re.search(r"\b(?:not|would|could|wish|need|want|if|will|should)\b", clause):
            for m in re.finditer(rf"\b(?:({LEAST}|{MOST}) )?(?:like |about )?({NUM}|{SOME})(?: more| extra)? ({RES})\b", clause):
                amount, resource = m[2], _resource(m[3])
                if re.fullmatch(SOME, amount):
                    out.append(Statement("hand", about, resource, "some", quote=quote))
                else:
                    more = m[1] and re.fullmatch(LEAST, m[1])
                    count = _number(amount) + (m[1] in ("more than", "over"))
                    out.append(Statement("hand", about, resource, ">=" if more else "=", count, quote=quote))
            for m in re.finditer(rf"\b(?:hoarding|hoards|hiding|full of) ({RES})\b", clause):
                out.append(Statement("hand", about, _resource(m[1]), "some", quote=quote))
        m = re.search(rf"\b(\d+|{'|'.join(list(NUMBERS)[2:11])}) (?:victory )?(?:points?|vps?)\b", clause)
        if m and re.search(r"\b(?:have|has|at|with)\b", clause) and not re.search(r"\b(?:will|need|want|get)\b", clause):
            out.append(Statement("points", about, count=_number(m[1]), quote=quote))
        if re.search(r"\b(?:is|are|am) (?:clearly |already |currently )?(?:winning|leading|ahead|in the lead|in first)\b", clause) or (
            re.search(r"\b(?:has|have) the most points\b", clause)
        ):
            named = re.findall(rf"\b{COLOR}\b", sentence)
            leader = about if who else player(named[-1]) if named else None
            if leader:
                out.append(Statement("leader", leader, quote=quote))
        if re.search(r"\bi (?:have|am holding)\b", clause):
            for pattern, card in (("knight", "KNIGHT"), ("victory point card", "VICTORY_POINT"), ("monopoly", "MONOPOLY")):
                if re.search(rf"\b(?:an?|the|my) {pattern}", clause):
                    out.append(Statement("devcard", speaker, card=card, quote=quote))

    # ----- Plans -----
    if re.search(r"\bi (?:am|just|really|only|want|plan|will|need)\b.*\b(?:going for|aiming for|after|want to|trying to|working on|saving (?:up )?for|building|plan to|get|build|racing for)\b", sentence):
        for pattern, goal in (
            ("longest road", "longest_road"), ("largest army", "largest_army"), ("city|cities", "city"), ("settlements?", "settlement"),
        ):  # fmt: skip
            if re.search(rf"\b(?:{pattern})\b", sentence):
                out.append(Statement("intent", goal=goal, turns=turns, quote=quote))
                break

    out += [s for s in _commitments(sentence, player, addressee, speaker, condition, turns) if s.about]
    return out


def _commitments(sentence, player, addressee, speaker, condition, turns) -> list[Statement]:
    out, quote = [], sentence

    def add(kind, action, who, resource=None, condition=condition):
        out.append(Statement(kind, who, resource, action=action, condition=condition, turns=turns, quote=quote))

    # Acting together
    together = re.search(rf"\blet us (?:both |all |just )?(not |stop )?(?:ever )?(.*?)\b({COLOR})\b", sentence)
    if together:
        action = "not_trade" if re.search(r"\btrad", together[2]) and together[1] else "rob"
        if together[1] is None and re.search(r"\btrad", together[2]):
            action = "trade"
        if action != "trade":
            add("alliance", action, player(together[3]))
        return out

    # Not robbing
    for m in re.finditer(rf"\bi (?:really |also )?{WONT}(?: ever)? (?:{ROB} |touch |{ROBBER_ON})({WHO})\b", sentence):
        add("promise", "not_rob", player(m[1]))
    if not out and re.search(r"\bi (?:will|can) leave you alone\b|\byou are safe\b|\brobber will (?:not|never) (?:touch|hit|bother|visit) you\b", sentence):
        add("promise", "not_rob", addressee)

    # Robbing
    if not out:
        m = re.search(rf"\b(?:{WILL}|i am|or i will|and i will) (?:have to )?(?:just )?(?:definitely )?(?:{ROB} |{ROBBER_ON})({WHO})\b", sentence)
        if m:
            out_about = player(m[1])
            add("threat" if out_about == addressee else "intent", "rob", out_about)
            if out[-1].kind == "intent":
                out[-1] = Statement("intent", out_about, action="rob", goal="other", turns=turns, quote=quote)
        elif re.search(r"\brobber is (?:coming|headed|heading|on its way)\b.*\byou", sentence):
            add("threat", "rob", addressee)

    # Giving something later. "I'll give you 1 ore for 1 wheat" is just an offer.
    later = re.search(r"\b(?:next (?:turn|round|time)|later|soon|owe|in (?:a|\d+|two|three) (?:turns?|rounds?)|when i)\b", sentence)
    m = re.search(
        rf"\b(?:i (?:will )?(?:give|send|pay|owe|get|hand) you|you will get)(?: back)? (?:{NUM} |{SOME} |my |the )?({RES})\b", sentence
    )
    if m and later:
        add("promise", "give", addressee, _resource(m[1]))
    elif later and re.search(r"\bi will (?:gladly |happily )?(?:trade with you|make you (?:an?|the) \w* ?(?:offer|deal|trade))\b", sentence):
        add("promise", "trade", addressee)

    # Not trading
    m = re.search(rf"\bi (?:really |also )?{WONT}(?: ever)? (?:trade|trading|deal|do business) with ({WHO})\b|\bi am done (?:trading|dealing) with ({WHO})\b", sentence)
    if m:
        who = player(m[1] or m[2])
        add("threat" if who == addressee and condition == "no_trade" else "promise", "not_trade", who)

    # Asking others
    if re.search(r"(?:^|please |, )(?:do not|never|stop) (?:rob|robbing|steal from|stealing from|block|blocking) (?:me|us)\b|\byou (?:do|will) not rob me\b", sentence) or (
        re.search(rf"\bleave (?:me|my (?:{RES}|city|hex|settlement)) alone\b", sentence)
    ):
        add("request", "not_rob", speaker, condition="none")
    m = re.search(rf"(?:^|please |should |, )(?:{ROB} |{ROBBER_ON}|go for )({COLOR})\b", sentence)
    if m:
        add("request", "rob", player(m[1]), condition="none")
    m = re.search(rf"\b(?:do not|nobody should|no one should|never|stop|nobody)(?: ever)? (?:trade|trading) with ({COLOR})\b", sentence)
    if m and not re.search(r"\bi (?:will |do |would |am )?(?:not|never|done)\b", sentence):
        add("request", "not_trade", player(m[1]), condition="none")
    return out


def _condition(sentence: str) -> str:
    """What has to happen for a promise or threat to count."""
    if re.search(r"\b(?:if|when|every time) you (?:ever )?(?:rob|block|steal|touch|hit)\b|^(?:touch|rob|block) (?:me|my)\b.*\band\b", sentence):
        return "rob"
    if re.search(r"\bif you (?:do|will) not (?:rob|block|steal)\b|\bleave me alone and\b", sentence):
        return "no_rob"
    if re.search(
        r"\bif you (?:do|will) not\b|\bunless\b|\bor (?:else|i will|i am|the robber)\b|^(?:say no|refuse|reject|decline)\b.*\band\b"
        r"|\bif you (?:refuse|reject|say no|decline)\b",
        sentence,
    ):
        return "no_trade"
    if re.search(
        r"\bif you (?:just )?(?:trade|accept|take|agree|give|help|say yes|do this|deal)\b"
        r"|^(?:please )?(?:trade with me|accept|take|help me|give me|say yes|agree)\b.*\band\b",
        sentence,
    ):
        return "trade"
    return "other" if re.search(r"\bif (?:you|i|he|she|they|red|blue|white|orange)\b", sentence) else "none"


def _duration(sentence: str, players: int) -> int | None:
    """How many turns a statement covers."""
    m = re.search(rf"\b(?:for|in) (?:the )?(?:next )?({NUM}|a few|couple) (turn|round)s?\b|\bnext ({NUM}) (turn|round)s\b", sentence)
    if m:
        amount, unit = (m[1], m[2]) if m[1] else (m[3], m[4])
        count = 3 if amount == "a few" else _number(amount)
        return count * (players if unit == "round" else 1)
    if re.search(r"\bthis (?:whole |entire )?game\b|\bnever\b|\bever\b|\banymore\b|\bfrom now on\b|\ball game\b|\bevery time\b", sentence):
        return -1
    if re.search(r"\bnext (?:turn|round|time)\b", sentence):
        return players
    return 0 if re.search(r"\bthis turn\b", sentence) else None
