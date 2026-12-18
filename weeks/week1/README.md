# Week 1: rules and a first agent, without a language model

**This week:** you write an agent from plain Python rules (if this, then that). It trades sensibly and uses the robber well. No language model yet: rules are fast, free, and the baseline your LLM agent has to beat in week 2.

## What you'll learn

**Catan strategy in five lines.**

- **Production is everything.** A number's chance is the dots under it: 6 and 8 come up 5 times in 36 rolls, 2 and 12 once. `self.tools.production()` adds this up for you, in expected cards per roll.
- **Cities need ore and wheat**, settlements and roads need wood and brick. Know which you're going for.
- **Trade for what you're missing**, but not with someone who's about to win.
- **The robber hurts the leader**, not you. Put it on a hex where others produce a lot and you produce nothing.
- **Ports** turn a surplus into what you need: 3:1 for anything, 2:1 for one resource.

**The framework.** The referee asks your agent for one decision at a time, by calling one of its methods. `choose_action` is your turn, `respond_to_offer` is someone's trade offer, `choose_robber` is after a 7. Every method you don't write is played by a bot. Your agent returns a *decision*, such as `Accept()` or `ProposeTrade(give={"SHEEP": 1}, want={"ORE": 1})`.

**The observation (`obs`)** is everything you may know: your cards (`obs.hand`), what everyone can see about each player (`obs.players["BLUE"].visible_vp`), what happened (`obs.events`) and was said (`obs.messages`), and what you can still do this turn (`obs.limits`). `print(obs.to_text())` shows it all in English. [docs/OBSERVATION.md](../../docs/OBSERVATION.md) lists everything.

## Tasks

1. **Keep the template:** `cp mentees/asha/agent.py mentees/asha/week0.py` (with your name). You compare against it at the end.
2. **Read** `agents/examples/rule_based.py`, a small working agent, and the helpers in `agents/tools.py`: `missing`, `trade_value`, `close_to_winning`, `hex_damage`, `node_production`. You may copy ideas, but write your own rules.
3. **Answer offers** in `respond_to_offer`. Accept if `self.tools.trade_value(give=offer.want, get=offer.give)` is positive, and refuse anyone who is close to winning.
4. **Make offers** in `choose_action`. When you're one or two cards from a city or settlement (`self.tools.missing("CITY")`), offer cards you have spare. Check `obs.limits.offers_left` first, and finish with `choose_partner`.
5. **Move the robber well** in `choose_robber`. Score each option: damage to the leader, none to you (`self.tools.hex_damage(option.hex)`), and a victim who holds cards.
6. **Fill in `reasoning`** on every decision you make, e.g. `Accept(reasoning="Gives me the ore for a city")`. From week 2 on, this is how we tell your agent's lies from its mistakes.
7. **Watch it play.** `python -m tools.play mentees/asha/agent.py trader trader trader --log logs/try.jsonl`, then `python -m tools.replay logs/try.jsonl --open`. Look at three of your agent's trades. Did each one make sense?
8. **Measure it** (see below), change one thing, and measure again.

## What to hand in

A pull request with `mentees/<name>/agent.py`, `week0.py`, and the *Week 1* section of `REPORT.md`:

- what your agent does differently from the template, in a few lines;
- the table from `tools.evaluate`, and the table from `tools.compare` against `week0.py`;
- one trade or robber move from a replay that surprised you (turn number), and why.

**Due Sunday, 11:59 PM IST.**

## How it's evaluated

```bash
python -m tools.evaluate mentees/asha/agent.py                      # 100 games, under a minute
python -m tools.compare mentees/asha/agent.py mentees/asha/week0.py # 200 twin games, 1-2 minutes
```

- **Errors must be 0.** An error means a bot had to step in because your code crashed or answered something illegal.
- **Victory points and trade value** in `tools.compare`. A range above 0 means your agent is really better than the template. With rules alone, a better trade value is very reachable; a better win rate is harder.
- The report: are the numbers there, and do you explain them?

There's no pass mark for strength. A clear report about an agent that didn't improve is worth more than a good number without explanation.

## Useful

- [docs/EVALUATION.md](../../docs/EVALUATION.md): how to read the numbers, and why `tools.compare` beats two separate evaluations.
- `obs.to_text()`: print it inside a method to see what your agent sees.
- `self.tools.card_count()`: the cards each opponent must and could hold.
- `python -m tools.human mentees/asha/agent.py trader trader`: play against your own agent.

## Stretch

- Beat the example: `python -m tools.compare mentees/asha/agent.py rule_based`.
- Place your starting settlements yourself (`choose_settlement`), with `self.tools.node_production`.
- Use ports: `self.tools.bank_rates()` says what the bank charges you.
- Try other opponents: `--opponents F F F`. Catanatron's `F` bots never propose trades, only answer them.
