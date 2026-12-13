"""Liars of Catan: player-to-player trading and an Agent API on top of Catanatron.

The pieces you will use most:

- :class:`liars.agent.Agent`: subclass this to write your agent.
- :mod:`liars.view`: read the game *without cheating* (your own hand, public info).
- :func:`liars.game_loop.play_game`: play one game with trading enabled.
- :mod:`liars.baselines`: ``NoTradeBot`` and ``SimpleTradeBot``, to read and to beat.
"""

import logging

from liars.agent import Agent, RobberChoice, TradeOffer

# Agent errors are logged to the "liars" logger. Silent unless you configure logging,
# e.g. logging.basicConfig(level=logging.WARNING) or `evaluate.py --verbose`.
logging.getLogger("liars").addHandler(logging.NullHandler())

__all__ = ["Agent", "RobberChoice", "TradeOffer"]
