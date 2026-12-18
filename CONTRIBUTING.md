# Submitting your agent

Pull requests from mentees only add files inside **`mentees/<your name>/`**:

- `agent.py`: your agent.
- `REPORT.md`: what you tried and what you found, one section per week. The template has the headings.
- Your earlier versions (`week1.py`...) and the variants you compare against (`no_tools.py`...), as each week's README asks.
- Other files that your agent needs, such as prompts, if they are small.

Please don't change anything else. If you find a bug or miss a feature, open an issue, or a separate pull request with only that change.

## Steps

```bash
git checkout -b asha                                 # use your own name
cp -r mentees/_template mentees/asha                 # then write your agent

python -m tools.play mentees/asha/agent.py trader trader trader
python -m tools.evaluate mentees/asha/agent.py       # paste the result into REPORT.md

git add mentees/asha
git commit -m "Add Asha's agent"
git push -u origin asha                              # then open a pull request on GitHub
```

If you can't push to this repository, fork it first, clone your fork, and open the pull request from it. Once, in your clone: `git remote add upstream https://github.com/Parthiv-MEV/liars-of-catan-wids.git`, so that you can get the latest code.

**Every week after the first**, start from the latest `main`, which has everyone's merged work and any fixes:

```bash
git checkout main
git pull                                             # with a fork: git pull upstream main
git checkout -b asha-week2                           # a new branch for each week
# ... work, then add, commit, push and open a pull request as above
```

The deadline is **Sunday, 11:59 PM IST**. [weeks/README.md](weeks/README.md) has the plan.

## Before you open it

- [ ] `git status` and the pull request show only files in your folder.
- [ ] The evaluation reports **0 errors**.
- [ ] Your agent fills in `reasoning`, so that its lies can be told apart from its mistakes.
- [ ] No API keys, logs, models or other large files.
- [ ] `REPORT.md` is filled in, with numbers you measured yourself.

## Fair play

- Lying to other agents is allowed. That is what this project is about.
- Your agent may only use what it gets through its methods. Reading other players' cards from memory, from files or from the game engine isn't allowed. The framework hides them, but it can't stop code that goes looking.
- Report what you found, also if it didn't work. An agent that loses for an interesting reason makes a good report.
