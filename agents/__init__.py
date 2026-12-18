"""Agents that play Liars of Catan.

Start with ``agents/template/agent.py``.
"""

from agents.base import Agent
from catan import claims
from agents.loading import load_player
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
    GiveCards,
    MoveRobber,
    PlayKnight,
    PlayMonopoly,
    PlayRoadBuilding,
    PlayYearOfPlenty,
    ProposeTrade,
    Reject,
    RollDice,
    SendMessage,
)

__all__ = [
    "Accept",
    "Agent",
    "BankTrade",
    "BuildCity",
    "BuildRoad",
    "BuildSettlement",
    "BuyDevCard",
    "CancelOffer",
    "ChoosePartner",
    "Counter",
    "Discard",
    "EndTurn",
    "GiveCards",
    "MoveRobber",
    "PlayKnight",
    "PlayMonopoly",
    "PlayRoadBuilding",
    "PlayYearOfPlenty",
    "ProposeTrade",
    "Reject",
    "RollDice",
    "SendMessage",
    "claims",
    "load_player",
]
