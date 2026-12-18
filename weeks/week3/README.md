# Week 3: negotiation and tools

**This week:** your agent negotiates instead of just saying yes or no. It makes counter-offers, gets exact numbers from code instead of guessing them, and says precisely what it claims and promises. Then you run your first real experiment: do the numbers in the prompt actually help?

## What you'll learn

- **Counter-offers.** When someone offers you a trade, you can answer with your own version: `Counter(give={"WOOD": 1}, want={"ORE": 1})`, from *your* point of view. You may counter if `obs.limits.can_counter` is true. When others answer *your* offer, `choose_partner` gets every answer in `responses`: `responses["BLUE"].answer` is `"accept"`, `"reject"` or `"counter"`, and `.counter` is Blue's counter-offer, from Blue's point of view. `ChoosePartner("BLUE")` trades with Blue, on Blue's counter if they made one. Only choose a player who accepted or countered.
- **Tools.** Small models are bad at arithmetic and at reading a board. `self.tools` does it for them: how far you are from a city (`missing`), how much a trade is worth to you (`trade_value`), what an opponent could hold (`card_count`), who is winning (`standings`). Put the results in the prompt as short lines of text.
- **Listed claims and promises.** A message can also say, in a fixed form, what it claims and promises: `claims=[claims.hand("RED", "ORE", 0)]`, `promises=[claims.not_rob("BLUE", turns=4)]`. The analysis then checks exactly those against what really happened, instead of guessing from the text. [docs/METRICS.md](../../docs/METRICS.md#claims-and-promises-listed-by-the-agent) explains them; the LLM example gets them from the model in the same call as its message.
- **An A/B test** changes one thing and keeps everything else equal. `tools.compare` plays both versions on the same boards, dice and seats, so a difference isn't luck.

## Tasks

1. **Keep last week's agent:** `cp mentees/asha/agent.py mentees/asha/week2.py`.
2. **Counter-offers.** In `respond_to_offer`, let the model choose between accept, reject and counter, and give it the counter's cards as numbers. Check the counter with `self.problem_with(...)` before returning it. In `choose_partner`, decide between the counters you got.
3. **Tools in the prompt.** Write one method that turns `self.tools` results into a few lines of text, e.g. `You need 1 ORE and 1 WHEAT for a city` or `This trade changes your hand's value by -0.12`. Use it in every prompt.
4. **Make it switchable.** Add `USE_TOOLS = True` at the top of your class, and leave those lines out of the prompts when it's False. Then make a file `mentees/asha/no_tools.py` with only this:

   ```python
   from .agent import MyAgent      # your class's name


   class NoTools(MyAgent):
       USE_TOOLS = False
   ```

5. **List claims and promises.** Ask the model for `claims` and `promises` together with each message (see how `llm_example.py` does it, with `claims.schema(...)`), or fill them in from code when your code decides what to say. Keep only items the message really says.
6. **Run the A/B test:** `python -m tools.compare mentees/asha/agent.py mentees/asha/no_tools.py`. Both versions use the model, so this takes about 1 h 45 min: start it early, or overnight.
7. **Read two games**, with `python -m analysis logs/<game>.jsonl --llm` and the replay. Are the listed claims what the messages say?

## What to hand in

A pull request with `agent.py`, `no_tools.py`, `week2.py`, and the *Week 3* section of `REPORT.md`:

- how your agent negotiates now, and the tool lines you put in the prompt;
- the `tools.compare` table, tools against no tools, and what you conclude;
- how often your agent countered, and how often the counter was taken (from a replay or the log);
- one message with its listed claims and promises, and whether the analysis agreed.

**Due Sunday, 11:59 PM IST.**

## How it's evaluated

```bash
python -m tools.compare mentees/asha/agent.py mentees/asha/no_tools.py    # 40 twin games, about 1 h 45 min
python -m tools.evaluate mentees/asha/agent.py                            # 8 games: errors and cost
```

- **The experiment:** is it a fair A/B test (only the tools differ)? Do you read the ranges correctly? "Can't tell" is a fine result: 5 boards only show large effects.
- **Errors 0**, and a cost close to last week's.
- **Listed claims match the messages**, in the example you show.

## Useful

- [docs/EVALUATION.md](../../docs/EVALUATION.md#comparing-two-versions): reading a comparison.
- `agents/tools.py`: every tool, with what it returns.
- `catan/claims.py`: the fixed form of claims and promises, and its JSON schema for the model.
- The *Where the listed claims and the text disagree* section of `python -m analysis ...` shows where your lists and the text seem to differ.

## Stretch

- More boards make the ranges narrower: `--boards 10`, overnight (about 3 h 30 min).
- Which tool line matters most? Switch them off one at a time.
- Haggle: when the model rejects, let it propose a slightly better counter, and measure how often that gets a deal.
