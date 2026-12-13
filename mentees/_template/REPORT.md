# Week N report: <your name>

## 1. Summary (3–4 lines)
What did you build, and how well does it do? Give the headline number (e.g. "RuleBot wins 31.2% [27.2, 35.5] vs 3× SimpleTradeBot, chance is 25%").

## 2. Approach
Describe your agent's rules or prompts, one short paragraph or bullet list per decision:
- **Proposing trades:**
- **Responding to trades:**
- **Robber:**

## 3. Results
Command you ran (copy it exactly so we can reproduce it):

```bash
python evaluate.py --agent mentees/<your-name>/agent.py:<ClassName> --opponents NoTradeBot,SimpleTradeBot --games 500
```

Paste the summary table (it is saved in `eval/results/<agent>_<time>/summary.md`):

| Matchup | Games | Win rate (95% CI) | ... |
|---|---|---|---|

## 4. What helped and what didn't
Turn your rules on and off one at a time and compare the win rates (with confidence intervals). Say which differences are real and which could just be noise.

| Variant | Win rate (95% CI) vs SimpleTradeBot | Completed trades / game |
|---|---|---|
| full agent | | |
| without rule X | | |

## 5. Observations
Anything surprising: games you looked at in detail, trades that went wrong, bugs you found.

## 6. Next steps
What you would try with one more week.
