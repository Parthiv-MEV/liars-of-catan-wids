# How to submit your work

Every weekly submission is a **pull request** to this repository.

## Rules

1. **Only add files inside `mentees/<your-name>/`** (lower-case, no spaces, e.g. `mentees/priya-sharma/`). Pull requests that change anything else (`liars/`, `engine/`, `eval/`, other mentees' folders, ...) will not be merged. If you find a bug in the shared code, open an **issue** instead.
2. Your folder must contain:
   - your agent code (e.g. `agent.py`, plus any helper files it imports);
   - **`REPORT.md`**, following [`mentees/_template/REPORT.md`](mentees/_template/REPORT.md).
3. Your agent must run with the standard command, from the repo root:
   ```bash
   python evaluate.py --agent mentees/<your-name>/agent.py:<ClassName> --games 500
   ```
4. **Fair play:** read the game only through `liars.view` (your own hand plus public information). Don't read other players' hands or hidden cards from `game.state`. `evaluate.py` prints a warning when an agent's code looks like it does.
5. **Don't commit generated files:** no `eval/results/`, logs, `.llm_cache/`, model weights or notebooks with huge outputs. The `.gitignore` already covers most of them.

## Deadline

**Sunday, 11:59 PM IST** each week. The pull request must be open by then; you may keep pushing small fixes to it until it is reviewed.

## Step by step

```bash
# once: fork the repo on GitHub, then
git clone --recurse-submodules https://github.com/<you>/liars-of-catan-wids.git
cd liars-of-catan-wids
git remote add upstream https://github.com/Parthiv-MEV/liars-of-catan-wids.git

# each week
git checkout main && git pull upstream main
git checkout -b week1-<your-name>
cp -r mentees/_template mentees/<your-name>     # first week only
# ... write your agent, run evaluate.py, write REPORT.md ...
git add mentees/<your-name>
git commit -m "Week 1: RuleBot (<your-name>)"
git push origin week1-<your-name>
# open a pull request on GitHub into Parthiv-MEV/liars-of-catan-wids:main
```

Title the pull request `Week N: <your name>`.
