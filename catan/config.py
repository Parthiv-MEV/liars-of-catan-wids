"""The rules and limits of a game, in one place."""

from __future__ import annotations

import dataclasses
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GameConfig:
    """Rules and limits for one game. The defaults are explained in docs/DESIGN.md.

    Attributes:
        vps_to_win: victory points needed to win, on your own turn.
        discard_limit: on a 7, players holding more cards than this discard half.
        friendly_robber: if True, the robber can't be placed next to a player with
            fewer than 3 visible victory points (a common house rule).
        number_placement: ``"official_spiral"`` or ``"random"``.
        combined_trade_build: if True, trade and build in any order. If False, all
            trading ends once you build or buy something (the rulebook's basic rule).
        allow_gifts: allow one-way transfers. The official rules forbid them.
        allow_unbacked_offers: allow offering cards you don't hold. Accepting an
            offer always requires holding the cards.
        private_messages: allow messages that only one player can read.
        public_discards: everyone sees which cards are discarded on a 7. The
            official rules don't say.
        max_offers_active: trade proposals per turn for the player whose turn it is.
        max_offers_other: trade proposals per turn for each other player.
        max_windows_per_turn: how often per turn the other players get a chance to speak
            or propose a trade. The first window is right after the roll, then one
            follows each action of the active player. Passing costs nothing.
        max_negotiation_rounds: how many offers one negotiation can go through. Each
            new offer from the active player starts a round; counter-offers to the
            active player don't.
        max_messages_per_turn: messages each player can send per turn, including
            those attached to offers and answers.
        max_message_chars: longer messages are cut to this length.
        max_turns: the game stops without a winner after this many turns.
        decision_timeout: seconds an agent gets per decision. 0 means no limit.
        llm_decision_timeout: the same, for agents that use an LLM.
    """

    vps_to_win: int = 10
    discard_limit: int = 7
    friendly_robber: bool = False
    number_placement: str = "official_spiral"
    combined_trade_build: bool = True
    allow_gifts: bool = True
    allow_unbacked_offers: bool = True
    private_messages: bool = False
    public_discards: bool = True
    max_offers_active: int = 3
    max_offers_other: int = 1
    max_windows_per_turn: int = 8
    max_negotiation_rounds: int = 3
    max_messages_per_turn: int = 3
    max_message_chars: int = 300
    max_turns: int = 1000
    decision_timeout: float = 10.0
    llm_decision_timeout: float = 120.0

    def __post_init__(self):
        if self.number_placement not in ("official_spiral", "random"):
            raise ValueError("number_placement must be 'official_spiral' or 'random'")
        for name in ("vps_to_win", "max_negotiation_rounds", "max_message_chars", "max_turns"):
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be at least 1")
        for name in (
            "discard_limit",
            "max_offers_active",
            "max_offers_other",
            "max_messages_per_turn",
            "max_windows_per_turn",
            "decision_timeout",
            "llm_decision_timeout",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} can't be negative")

    @classmethod
    def from_dict(cls, values: dict) -> "GameConfig":
        """Build a config from a dict. Unknown names are an error, to catch typos."""
        known = {f.name: f.type for f in dataclasses.fields(cls)}
        for name, value in values.items():
            if name not in known:
                raise ValueError(f"unknown game option {name!r}. Options: {', '.join(sorted(known))}")
            if known[name] == "float" and type(value) is int:
                value = float(value)
            if type(value).__name__ != known[name]:
                raise ValueError(f"{name} must be {known[name]}, got {value!r}")
        return cls(**values)

    @classmethod
    def from_toml(cls, path: str | Path) -> "GameConfig":
        """Read the ``[game]`` table of a TOML file. Missing options keep their defaults."""
        with open(path, "rb") as f:
            return cls.from_dict(tomllib.load(f).get("game", {}))

    def to_dict(self) -> dict:
        """The config as a plain dict, for logs."""
        return dataclasses.asdict(self)
