# Week 2: your first LLM agent

**This week:** your agent asks a language model (LLM) what to do about trades, chat and the robber. The model gets a description of the game in English, and answers in JSON that your code reads. You'll find out how slow and how odd small models are, and how much good code around them helps.

## What you'll learn

- **A prompt is just text.** `obs.to_text()` describes the game in English. Add a clear question, and the numbers the model is bad at working out itself.
- **Ask for JSON, never free text.** `self.llm.ask(prompt, {"reasoning": str, "accept": bool, "message": str})` always returns a dict with exactly these fields, or raises `LLMError`. Put `"reasoning"` first, so the model thinks before it decides.
- **Models fail.** They're slow, sometimes time out, and sometimes answer nonsense, such as offering cards you don't have. Your code has to catch that and do something sensible.
- **Every call costs time.** An agent gets about 120 trade offers per game. Asking the model about each one makes a game take 20 minutes. Decide obvious cases in code, and only ask about the interesting ones.

## Tasks

1. **Keep last week's agent:** `cp mentees/asha/agent.py mentees/asha/week1.py`.
2. **Read** [docs/LLM.md](../../docs/LLM.md) and `agents/examples/llm_example.py`, a complete small LLM agent. Play it once: `python -m tools.play llm_example trader trader trader --log logs/example.jsonl`, and read its messages and private reasoning in the replay.
3. **Switch on the model:** set `uses_llm = True` in your class. That gives you `self.llm` and 120 seconds per decision instead of 10.
4. **Write prompts for three decisions**, each with `self.llm.ask(...)`:
   - `respond_to_offer`: accept or reject, with a message;
   - `choose_action`: propose a trade, say something, or do neither;
   - `choose_robber`: pick one of the best few options, which your code works out first.
   Add the numbers that help: what you're missing (`self.tools.missing`), what a trade does for you (`self.tools.trade_value`), who is winning.
5. **Handle failures.** Wrap each call in `try: ... except LLMError:` (`from llm import LLMError`), and fall back to your week-1 rules. Before returning a decision built from the model's answer, check it: `self.problem_with(decision)` returns what's wrong with it, or None.
6. **Save calls.** Reject clearly bad offers in code without asking. In `on_other_turn`, only ask if `self.tools.worth_reacting()` is true.
7. **Pass on the model's reasoning:** `Accept(message=reply["message"], reasoning=reply["reasoning"])`.
8. **Test quickly without the real model:** `python -m llm.fake` in one terminal starts a pretend model that answers random valid JSON instantly. Then, in another: `LIARS_LLM_URL=http://localhost:11500 python -m tools.play mentees/asha/agent.py trader trader trader`. This finds crashes in seconds. (Windows PowerShell: `$env:LIARS_LLM_URL="http://localhost:11500"` first.)
9. **Play real games and read them.** One game takes about 3 minutes. Read the replay: is what the model says sensible? Change the prompt, and look again.
10. **Measure** (below). Start the comparison early: it takes about an hour.

## What to hand in

A pull request with `agent.py`, `week1.py`, and the *Week 2* section of `REPORT.md`:

- which decisions the model makes, and one of your prompts in full;
- the cost from `tools.evaluate`: model calls, tokens and minutes per game, and how many calls failed;
- the table from `tools.compare` against `week1.py`;
- one exchange from a replay where the model did something clever, and one where it did something silly.

**Due Sunday, 11:59 PM IST.**

## How it's evaluated

```bash
python -m tools.evaluate mentees/asha/agent.py                       # 8 games, about 20 minutes
python -m tools.compare mentees/asha/agent.py mentees/asha/week1.py  # 40 twin games, about 1 hour
```

- **Errors 0**, and **failed LLM calls** a few at most (both in the `tools.evaluate` table).
- **Cost:** calls and minutes per game. Under 100 calls per game is good. The example makes about 60.
- **Against week 1** in `tools.compare`: victory points and trade value. Don't worry if the LLM agent is worse than your rules. That's common with a small model, and explaining why is a good report.
- With 8 games, the win rate in `tools.evaluate` is uncertain by about ±30 points, so don't read much into it. It's a check for errors and cost.

## Useful

- [docs/LLM.md](../../docs/LLM.md): `self.llm.ask`, what fields can be, tips for small models.
- [docs/EVALUATION.md](../../docs/EVALUATION.md#with-an-llm-agent): how long runs take, and how many boards you need.
- The replay shows every message and, with *private reasoning* ticked, what the model was thinking.
- The exact prompts and replies are in the log, as `llm_call` records ([docs/LOGS.md](../../docs/LOGS.md)). To print the first one:
  `python -c "from catan.log import GameLog; c = GameLog.load('logs/try.jsonl').of('llm_call')[0]; print(c['messages'][-1]['content'], c['reply'])"`

## Stretch

- Try the larger `qwen3.5:9b` (better at trades, half as fast): `LIARS_LLM_MODEL=qwen3.5:9b python -m tools.play ...`. Download it first with `ollama pull qwen3.5:9b`.
- Let the model write its messages to persuade: does a friendly message get more offers accepted?
- Ask the model to think less (a shorter `reasoning`), and measure what that does to speed and to quality.
