# Week 6: tournament and final report

**This week:** you choose your best version and freeze it. Then all agents play each other in the tournament, and you write up what you built and what you found. The report matters more than the rank: a clear story about an agent that lost is a good result.

## What you'll learn

- **Choosing with evidence.** Your best version is the one that did best in a fair comparison, not the one that won the last game you watched.
- **How the tournament ranks.** Every group of four agents shares a table, on the same boards, from every seat. Agents are ranked by **TrueSkill**, a rating like chess Elo for games with more than two players. The score is the estimated skill minus three times its uncertainty, so an agent that played few games can't get lucky to the top.
- **Writing it up.** What you tried, what the numbers say, and what you'd do next.

## Tasks

1. **Pick your final version.** If two versions are close, compare them with more boards overnight: `python -m tools.compare mentees/asha/agent.py mentees/asha/week4.py --boards 10` (about 3 h 30 min if both use the model).
2. **Freeze it** as `mentees/asha/agent.py`, and check it once more: `python -m tools.evaluate mentees/asha/agent.py` must report 0 errors. Hand it in by **Wednesday, 11:59 PM IST**, so that the tournament can run before the end of the week. After that, change only `REPORT.md`.
3. **Try a small tournament yourself** before you freeze, to catch problems: `python -m tools.tournament mentees/asha/agent.py rule_based llm_example trader` (4 games, about half an hour).
4. **Write the final report**: the *Final report* section of `REPORT.md`. Re-read your weekly sections and use their numbers.
5. **After the tournament**, add your rank and one thing you saw in a tournament game (your mentor shares the replays).

## What to hand in

- **Wednesday, 11:59 PM IST:** a pull request with your final `agent.py`.
- **Sunday, 11:59 PM IST:** a pull request with `REPORT.md`, all sections filled in.

## How it's evaluated

The tournament, run by your mentor:

```bash
python -m tools.tournament mentees/*/agent.py --tables 20 --llm-analysis
```

- **Rank** in the tournament, and errors (must be 0).
- **The final report** counts most: is it clear what your agent does? Are the claims backed by `tools.compare` and the lie numbers? Do you say honestly what didn't work?
- The weekly sections are complete.

## Useful

- [docs/EVALUATION.md](../../docs/EVALUATION.md#tournament): how the tournament is scored.
- Your earlier weekly sections, and the `results/` folders of your runs.

## Stretch: fine-tuning

Teach a small model from games instead of writing prompts. [docs/FINETUNING.md](../../docs/FINETUNING.md) explains the idea: make training data from the logs of winning players (`python -m finetune.export`), train on Colab with [notebooks/finetune_colab.ipynb](../../notebooks/finetune_colab.ipynb), and compare the trained model with the one you started from. The data export works; the training code is yours to write, in `finetune/`. This is a lot of work, so only start it if your agent is finished.
