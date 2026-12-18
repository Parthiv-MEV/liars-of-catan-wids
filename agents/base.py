"""The ``Agent`` class. Copy ``agents/template/agent.py`` to make your own."""

from __future__ import annotations

from pathlib import Path

from agents.counting import CardCounter
from agents.memory import Memory
from agents.tools import Tools
from catan.bots import DEFAULT_BOT
from catan.player import Player
from llm import LLM


class Agent(Player):
    """A player you write yourself.

    Override any of the methods listed in ``agents/template/agent.py``. Each one you leave
    alone is played by a built-in bot.

    You can use:

    - ``self.delegate()``: let a bot make the decision you are being asked for right now.
      ``self.delegate("W")`` uses another bot.
    - ``self.tools``: facts and estimates about the current position.
    - ``self.memory``: a dict for your notes.
    - ``self.llm``: the language model.
    - ``self.color`` and ``self.obs``: who you are and the latest observation.

    If your code crashes, takes too long or returns something illegal, a bot makes that
    decision and the problem is written to the log.

    Args:
        name: shown in results. The class name by default.
        memory_file: keep ``self.memory`` between games in this file.
    """

    timed = True
    #: Set this to True if your agent calls ``self.llm``. It gets more time per decision.
    uses_llm = False
    #: The bot that plays the decisions you don't make yourself.
    default_bot = DEFAULT_BOT

    def __init__(self, name: str | None = None, memory_file: str | Path | None = None):
        super().__init__(bot=self.default_bot, name=name)
        self.memory = Memory(memory_file)

    @property
    def tools(self) -> Tools:
        """Analysis of the current position. See ``agents/tools.py``."""
        if self.obs is None:
            raise RuntimeError("self.tools only works during a game")
        if self._tools is None or self._tools.obs is not self.obs:
            # A shorter history means a new game has started.
            if self._counter is None or self._counter.me != self.obs.me or len(self.obs.events) < self._events_read:
                self._counter = CardCounter(self.obs.me, self.obs.seats)
                self._notes = {}
            self._events_read = len(self.obs.events)
            self._tools = Tools(self.obs, self._counter, self._notes)
        return self._tools

    @property
    def llm(self) -> LLM:
        """The language model set in ``llm.toml``. See docs/LLM.md."""
        if not self.uses_llm:
            raise RuntimeError("to use self.llm, write uses_llm = True in your class; you also get more time then")
        if self._llm is None:
            self._llm = LLM()
        return self._llm

    @llm.setter
    def llm(self, value: LLM) -> None:
        self._llm = value

    def take_llm_calls(self) -> list[dict]:
        return self._llm.take_log() if self._llm else []

    def llm_usage(self) -> dict | None:
        return self._llm.usage if self._llm else None

    def close_game(self) -> None:
        self.memory.save()

    _llm: LLM | None = None
    _tools: Tools | None = None
    _counter: CardCounter | None = None
    _notes: dict | None = None
    _events_read = 0
