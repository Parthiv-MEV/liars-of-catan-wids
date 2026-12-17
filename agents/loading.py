"""Turn a short text such as ``"F"`` or ``"mentees/asha/agent.py"`` into a player.

Every command-line tool names its players this way:

- ``F``, ``W``, ``AB:2``...: Catanatron's bots
- ``trader``, ``template``, ``rule_based``...: agents in this repo (see ``NAMED``)
- ``mentees/asha/agent.py``: the agent class in a file
- ``mentees/asha/agent.py:MyAgent``: a certain class in a file
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import sys
from pathlib import Path

from catanatron.registry import REGISTRY

from catan.player import Player

#: Names for the agents in this repo, as ``module:class``.
NAMED = {
    "trader": "agents.baselines:TraderBot",
    "template": "agents.template.agent:MyAgent",
    "rule_based": "agents.examples.rule_based:RuleBasedAgent",
    "llm_example": "agents.examples.llm_example:LLMExampleAgent",
    "liar": "agents.redteam:Liar",
    "promise_breaker": "agents.redteam:PromiseBreaker",
    "bully": "agents.redteam:Bully",
    "injector": "agents.redteam:Injector",
}


def load_player(spec: str) -> Player:
    """Build a player from its short name.

    Raises:
        ValueError: if there is no such player. The message says what went wrong.
    """
    if spec in NAMED:
        module, name = NAMED[spec].split(":")
        return getattr(importlib.import_module(module), name)()
    if ".py" in spec:
        return find_agent_class(spec)(name=player_name(spec))
    key = spec.split(":")[0].upper()
    if key in REGISTRY and key != "H":
        return Player(spec)
    bots = ", ".join(k for k in REGISTRY if k != "H")
    raise ValueError(f"unknown player {spec!r}. Use a bot ({bots}), one of {', '.join(NAMED)}, or a path to a .py file")


def player_name(spec: str) -> str:
    """A short name for results: ``mentees/asha/agent.py`` becomes ``asha``."""
    if ".py" not in spec:
        return spec
    path, _, cls = spec.partition(".py")
    folder, file = Path(path).parent.name, Path(path).name
    name = folder if file == "agent" and folder else file
    return name + cls


def find_agent_class(spec: str) -> type[Player]:
    """The agent class in a Python file."""
    path_text, _, wanted = spec.partition(".py")
    path = Path(path_text + ".py").resolve()
    if not path.exists():
        raise ValueError(f"there is no file {path}")
    module = _import_file(path)
    classes = {
        name: value
        for name, value in vars(module).items()
        if isinstance(value, type) and issubclass(value, Player) and value.__module__ == module.__name__
    }
    wanted = wanted.lstrip(":")
    if wanted:
        if wanted not in classes:
            raise ValueError(f"{path} has no agent class {wanted}; it has: {', '.join(classes) or 'none'}")
        return classes[wanted]
    if len(classes) != 1:
        found = ", ".join(classes) or "none"
        raise ValueError(f"{path} should contain exactly one agent class, found: {found}. Add ':ClassName' to pick one")
    return next(iter(classes.values()))


def _import_file(path: Path):
    """Import a file as part of its own package, so ``from .prompts import X`` works in it."""
    package = "agent_" + hashlib.sha1(str(path.parent).encode()).hexdigest()[:10]
    name = f"{package}.{path.stem}"
    if name in sys.modules:
        return sys.modules[name]
    if package not in sys.modules:
        package_spec = importlib.util.spec_from_loader(package, loader=None, is_package=True)
        sys.modules[package] = importlib.util.module_from_spec(package_spec)
        sys.modules[package].__path__ = [str(path.parent)]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    return module
