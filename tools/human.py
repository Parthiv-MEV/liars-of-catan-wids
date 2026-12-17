"""Take a seat and play against agents in the terminal.

    python -m tools.human                                  # against three traders
    python -m tools.human rule_based liar trader --seat BLUE --name Asha
    python -m tools.human llm_example trader trader        # needs a language model, see docs/LLM.md

You choose numbered options, and type trades and messages. ``help`` shows all commands.
The game is logged like any other, so you can analyse it and watch the replay afterwards.
"""

from __future__ import annotations

import argparse
import dataclasses
import random
import re
import time
from pathlib import Path

from agents.tools import Tools
from catan import Player, Referee
from catan.log import LogWriter
from catan.observation import describe_event
from catan.types import (
    Accept,
    BankTrade,
    BuildCity,
    BuildRoad,
    BuildSettlement,
    BuyDevCard,
    CancelOffer,
    ChoosePartner,
    Counter,
    Discard,
    EndTurn,
    MoveRobber,
    PlayKnight,
    PlayMonopoly,
    PlayRoadBuilding,
    PlayYearOfPlenty,
    ProposeTrade,
    Reject,
    RollDice,
    SendMessage,
    resource_name,
    show_cards,
)
from tools.common import SEATS, add_game_options, read_config, run, seat_players
from tools.play import summary
from tools.textboard import colored, draw_board

HELP = """
Type the number of an option, or one of these:

  offer 1 wood for 1 brick             propose a trade to everyone
  offer 1 wood, 1 ore for 2 brick to blue : I really need it
                                       to one player, with a message
  counter 1 wood for 1 sheep           answer an offer with another one
                                       (always: what YOU give, for what YOU get)
  say hello everyone                   talk to the table
  say to blue: don't trade with red    talk to one player (everyone still hears it)
  <option> : <message>                 do something and say something, e.g.  2 : sorry!

  board      the map, with node and hex numbers
  cards      your cards, and what everyone has in public
  chat       the last messages
  help       this text
  quit       stop the game

On other players' turns, press Enter to pass, or type  skip  to pass until your next turn.
You are always asked about offers made to you. You may lie in messages.
"""

#: Events that aren't shown, because another line says the same.
QUIET = {"game_start", "turn_start", "turn_end", "offer_closed", "game_end"}
COSTS = "Road: wood, brick. Settlement: wood, brick, sheep, wheat. City: 2 wheat, 3 ore. Development card: sheep, wheat, ore."


class Mistake(ValueError):
    """Something the human typed that can't be understood."""


def parse_cards(text: str) -> dict[str, int]:
    """``"1 wood, 2 ore"`` becomes ``{"WOOD": 1, "ORE": 2}``. ``nothing`` is no cards."""
    if text.strip().lower() in ("nothing", "0"):
        return {}
    cards: dict[str, int] = {}
    for part in re.split(r",|\+|\band\b", text):
        match = re.fullmatch(r"\s*(\d+)?\s*([a-zA-Z]+)\s*", part)
        if not match:
            raise Mistake(f"I don't understand '{part.strip()}'. Write cards like: 1 wood, 2 ore")
        try:
            resource = resource_name(match[2])
        except ValueError:
            raise Mistake(f"'{match[2]}' isn't a resource. They are wood, brick, sheep, wheat and ore.") from None
        cards[resource] = cards.get(resource, 0) + int(match[1] or 1)
    return cards


def split_message(text: str) -> tuple[str, str | None]:
    """``"2 : sorry"`` becomes ``("2", "sorry")``."""
    command, _, message = text.partition(":")
    return command.strip(), message.strip() or None


class Human(Player):
    """A person at the keyboard."""

    timed = False

    def __init__(self, name: str = "You", ask=input, show=print):
        super().__init__(name=name)
        self._ask, self._show = ask, show
        self._skip = False  # pass on everything until our next turn
        self._shown_turn = None

    # ----- What happens -----

    def on_game_start(self, obs):
        self._show(f"\nYou are {colored(obs.me, obs.me)}. First to {obs.vps_to_win} points wins. Type help for the commands.\n")
        self._show(draw_board(obs))

    def on_event(self, obs, event):
        if event.type == "turn_start":
            whose = "YOUR TURN" if event.player == obs.me else f"{event.player}'s turn"
            self._show(colored(f"\n--- Turn {event.turn}: {whose} ---", event.player))
        elif event.type not in QUIET:
            self._show("  " + describe_event(event))

    def on_message(self, obs, message):
        to = f" to {message.to}" if message.to else ""
        private = " (only you can read this)" if message.private else ""
        self._show(colored(f'  {message.sender}{to}{private}: "{message.text}"', message.sender))

    def on_turn_start(self, obs):
        if obs.my_turn:
            self._skip = False

    # ----- Reading input -----

    def _read(self, obs, prompt: str, understand, can_pass: bool = False):
        """Ask until the answer makes sense and is allowed.

        Args:
            understand: turns a command and its message into a decision.
            can_pass: whether None is an answer. Pressing Enter passes.
        """
        while True:
            try:
                text = self._ask(prompt).strip()
            except EOFError:
                raise KeyboardInterrupt from None  # no more input: stop the game
            word = text.lower()
            if word in ("quit", "exit"):
                raise KeyboardInterrupt
            if word == "help":
                self._show(HELP)
            elif word == "board":
                self._show(draw_board(obs))
            elif word == "cards":
                self._show(self._cards(obs))
            elif word == "chat":
                self._show("\n".join(f"  [turn {m.turn}] {m.sender}: {m.text}" for m in obs.messages[-15:]) or "  Nobody has said anything.")
            else:
                if not text and not can_pass:
                    continue
                try:
                    decision = understand(text) if text else None
                    if decision is None and can_pass:
                        return None
                    problem = self.problem_with(decision)
                    if problem and problem.startswith("expected") or isinstance(decision, Counter) and problem == "not one of the options":
                        problem = "you can't do that now. To say something with your answer, type e.g.  1 : hello"
                    if not problem and decision.message and not obs.limits.messages_left:
                        problem = "you have no messages left this turn"
                except ValueError as e:  # includes Mistake
                    problem = str(e)
                if not problem:
                    return decision
                self._show(f"  That doesn't work: {problem}. Type help for the commands.".replace("..", "."))

    def _command(self, obs, text: str):
        """A message, offer or counter-offer, or None if the text is something else."""
        word, _, rest = text.partition(" ")
        word = word.lower()
        if word == "say":
            match = re.match(r"to\s+(\w+)\s*:\s*(.+)", rest, re.IGNORECASE)
            return SendMessage(match[2], to=self._player(obs, match[1])) if match else SendMessage(rest)
        if word in ("offer", "counter"):
            terms, message = split_message(rest)
            match = re.fullmatch(r"(.+?)\s+for\s+(.+?)(?:\s+to\s+(\w+))?", terms, re.IGNORECASE)
            if not match:
                raise Mistake(f"write it like this: {word} 1 wood for 1 brick")
            give, want = parse_cards(match[1]), parse_cards(match[2])
            if word == "counter":
                return Counter(give, want, message=message)
            return ProposeTrade(give, want, to=self._player(obs, match[3]) if match[3] else None, message=message)
        return None

    @staticmethod
    def _player(obs, name: str) -> str:
        matches = [c for c in obs.opponents if c.startswith(name.upper())]
        if len(matches) != 1:
            raise Mistake(f"'{name}' isn't another player. They are {', '.join(obs.opponents)}")
        return matches[0]

    def _menu(self, obs, title: str, options: list, extra=None):
        """Show numbered options and read a choice. ``extra`` handles other commands."""
        self._show(f"\n{title}")
        for i, option in enumerate(options, 1):
            self._show(f"  {i:>2}. {self._describe(obs, option)}")

        def understand(text):
            if extra and (decision := extra(text)) is not None:
                return decision
            number, message = split_message(text)
            if not number.isdigit() or not 1 <= int(number) <= len(options):
                raise Mistake(f"type a number from 1 to {len(options)}")
            return with_message(options[int(number) - 1], message)

        return self._read(obs, "> ", understand)

    # ----- Describing things -----

    def _spot(self, obs, node: int) -> str:
        hexes = " + ".join(f"{h.resource.lower()} {h.number}" if h.resource else "desert" for h in obs.board.hexes_at(node))
        harbor = next((p for p in obs.board.ports if node in p.nodes), None)
        if harbor:
            hexes += f", {harbor.ratio}:1 {'any' if harbor.resource == 'ANY' else harbor.resource.lower()} harbor"
        return f"node {node} ({hexes})"

    def _describe(self, obs, option) -> str:
        match option:
            case RollDice():
                return "Roll the dice"
            case EndTurn():
                return "End your turn"
            case BuildSettlement(node=node):
                return f"Settlement on {self._spot(obs, node)}"
            case BuildCity(node=node):
                return f"City on {self._spot(obs, node)}"
            case BuildRoad(edge=(a, b)):
                mine = {n for e in obs.players[obs.me].roads for n in e} | set(obs.players[obs.me].settlements + obs.players[obs.me].cities)
                start, end = (b, a) if b in mine and a not in mine else (a, b)
                return f"Road from node {start} towards {self._spot(obs, end)}"
            case BuyDevCard():
                return "Buy a development card"
            case PlayKnight():
                return "Play a knight"
            case PlayRoadBuilding():
                return "Play Road Building (two free roads)"
            case PlayYearOfPlenty(resources=None):
                return "Play Year of Plenty (two cards of your choice)"
            case PlayYearOfPlenty(resources=resources):
                return "Take " + " and ".join(r.lower() for r in resources)
            case PlayMonopoly(resource=None):
                return "Play Monopoly (all cards of one resource)"
            case PlayMonopoly(resource=resource):
                return f"Take all {resource.lower()}"
            case BankTrade(give=give, want=want, rate=rate):
                return f"Bank: {rate} {give.lower()} for 1 {want.lower()}"
            case MoveRobber(hex=hex_id, victim=victim):
                h = next(h for h in obs.board.hexes if h.id == hex_id)
                place = f"{h.resource.lower()} {h.number}" if h.resource else "the desert"
                if not victim:
                    return f"Hex {hex_id} ({place}), nobody to rob"
                return f"Hex {hex_id} ({place}), rob {victim} ({obs.players[victim].resource_cards} cards)"
            case Accept():
                return "Accept"
            case Reject():
                return "Reject"
            case ChoosePartner(player=player):
                return f"Trade with {player}"
            case CancelOffer():
                return "Don't trade"
        return str(option)

    def _cards(self, obs) -> str:
        lines = [f"  Your cards: {show_cards(obs.hand)}. Development cards: {show_cards(obs.dev_cards)}. Points: {obs.my_vp}."]
        for color in obs.seats:
            p = obs.players[color]
            awards = "".join(f", {text}" for flag, text in ((p.longest_road, "Longest Road"), (p.largest_army, "Largest Army")) if flag)
            lines.append(
                f"  {colored(f'{color:<7}', color)} {p.visible_vp} points, {p.resource_cards} cards, {p.dev_cards} development cards, "
                f"{p.played.get('KNIGHT', 0)} knights played, road length {p.road_length}{awards}"
            )
        return "\n".join([*lines, f"  {COSTS}"])

    # ----- Decisions -----

    def choose_settlement(self, obs, options):
        tools = Tools(obs)
        best = sorted(options, key=lambda o: -sum(tools.node_production(o.node).values()))

        def by_node(text):
            match = re.fullmatch(r"node\s+(\d+)", text, re.IGNORECASE)
            return BuildSettlement(int(match[1])) if match else None

        title = "Where do you put your settlement? These places produce the most. For any other, type e.g. node 33"
        return self._menu(obs, title, best[:12], by_node)

    def choose_road(self, obs, options):
        return self._menu(obs, "Where do you put your road?", options)

    def choose_before_roll(self, obs, options):
        return self._menu(obs, "Before you roll:", options, lambda text: self._command(obs, text))

    def choose_action(self, obs, options):
        self._show("\n" + self._cards(obs).split("\n")[0])
        left = obs.limits
        title = f"What do you do? ({left.offers_left} offers and {left.messages_left} messages left)"
        return self._menu(obs, title, options, lambda text: self._command(obs, text))

    def choose_year_of_plenty(self, obs, options):
        return self._menu(obs, "Which cards do you take?", options)

    def choose_monopoly(self, obs, options):
        return self._menu(obs, "Which resource do you take from everyone?", options)

    def choose_robber(self, obs, options):
        return self._menu(obs, "Where does the robber go?", options)

    def choose_discard(self, obs, count):
        self._show(f"\nYou hold {show_cards(obs.hand)}, and must discard {count}. For example: 2 wood, 1 ore")

        def understand(text):
            cards, message = split_message(text)
            return Discard(parse_cards(cards), message=message)

        return self._read(obs, "discard> ", understand)

    def respond_to_offer(self, obs, offer, options):
        self._show(
            f"\n{offer.proposer} gives you {show_cards(offer.give)} and wants {show_cards(offer.want)}."
            f"\nYou hold {show_cards(obs.hand)}."
        )
        hint = " Or make a counter-offer: counter 1 wood for 1 brick" if obs.limits.can_counter else ""
        return self._menu(obs, f"Your answer?{hint}", options, lambda text: self._command(obs, text))

    def choose_partner(self, obs, offer, responses):
        options = []
        for name, r in responses.items():
            if r.answer == "counter":
                self._show(f"  {name} would give you {show_cards(r.counter.give)} for {show_cards(r.counter.want)}.")
            if r.answer != "reject":
                options.append(ChoosePartner(name))
        hint = " Or make a new offer." if obs.limits.rounds_left else ""
        return self._menu(obs, f"Who do you trade with?{hint}", [*options, CancelOffer()], lambda text: self._command(obs, text))

    def on_other_turn(self, obs):
        if self._skip:
            return None
        self._show("\n" + self._cards(obs).split("\n")[0])
        return self._window(obs, f"{obs.active_player}'s turn. Offer, say, skip, or Enter to pass> ")

    def talk(self, obs, moment):
        if self._skip or not obs.limits.messages_left:
            return None
        return self._window(obs, "A 7 was rolled. Say something before it is resolved, or press Enter> ")

    def _window(self, obs, prompt):
        def understand(text):
            if text.lower() == "skip":
                self._skip = True
                return None
            decision = self._command(obs, text)
            if decision is None:
                raise Mistake("here you can only offer, say, skip, or press Enter")
            return decision

        return self._read(obs, prompt, understand, can_pass=True)


def with_message(decision, message: str | None):
    """A copy of a decision that says something."""
    return dataclasses.replace(decision, message=message) if message else decision


def main(argv=None, ask=input, show=print):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("opponents", nargs="*", metavar="PLAYER", default=["trader"] * 3, help="2 or 3 opponents (default: three traders)")
    parser.add_argument("--seat", type=str.upper, choices=SEATS, help="your color; RED starts (default: random)")
    parser.add_argument("--name", default="Human", help="your name in the log")
    parser.add_argument("--seed", type=int, help="the board and dice (default: random)")
    parser.add_argument("--log", type=Path, metavar="FILE", help="where to write the log (default: logs/human-<seed>.jsonl)")
    add_game_options(parser)
    args = parser.parse_args(argv)
    if not 2 <= len(args.opponents) <= 3:
        raise ValueError("you need 2 or 3 opponents")

    seats = SEATS[: len(args.opponents) + 1]
    seat = args.seat or random.choice(seats)
    if seat not in seats:
        raise ValueError(f"with {len(seats)} players, the seats are {', '.join(seats)}")
    seed = random.randrange(100_000) if args.seed is None else args.seed
    at = seats.index(seat)
    # Any bot will do as a placeholder for our own seat.
    players = seat_players([*args.opponents[:at], "F", *args.opponents[at:]])
    players[seat] = Human(args.name, ask, show)
    path = args.log or Path(f"logs/human-{seed}.jsonl")
    start = time.perf_counter()
    show("Players: " + ", ".join(f"{c} {p.name}" for c, p in players.items()))
    try:
        result = Referee(players, seed=seed, config=read_config(args), listeners=[LogWriter(path, info={"human": seat})]).play()
        show("\n" + summary(result, time.perf_counter() - start))
    finally:
        show(f"\nLog: {path}\nWatch it, with everyone's real cards: python -m tools.replay {path} --open")


if __name__ == "__main__":
    run(main)
