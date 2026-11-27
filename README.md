# Liars of Catan: Deception & Negotiation in Multi-Agent LLMs

**WiDS 6.0 · IIT Bombay**

Large Language Models are increasingly deployed as autonomous agents that negotiate, coordinate and compete with one another. In this project we study how they behave strategically: do they keep their word, bluff when it pays, or get manipulated into bad deals? Our testbed is *Settlers of Catan*, a game of chance, hidden information and, crucially, trading between rivals.

We build on [Catanatron](https://github.com/bcollazo/catanatron), a fast open-source Catan simulator, and extend it with a natural-language trading layer where LLM agents propose, counter and accept deals.

---

## Timeline - Subject to change

| Week | Focus |
|---|---|
| 1 | Catan, Catanatron and LLM API fundamentals |
| 2 | Hybrid agents: LLMs deciding on trade offers |
| 3 | Full natural-language negotiation: offers, counter-offers, alliances |
| 4 | Benchmarking negotiation strategies |
| 5 | Deception analysis and adversarial robustness |
| 6 | Cross-mentee tournament and final report |

---

## Week 1: Foundations

### Goals
By the end of this week you should:
1. Know the rules of Catan well enough to reason about strategy.
2. Be able to run, simulate and inspect games in Catanatron.
3. Be able to call an LLM from Python and get **structured (JSON) output** back reliably.

### 1. Learn the game
- **Official rules:** https://www.catan.com/understand-catan/game-rules
- Play a few games online, or with friends. Pay attention to *when* you want to trade and *why* others refuse.
- Things to think about: why are some numbers (6, 8) more valuable than others? Why does trading with the leader usually hurt you?

### 2. Catanatron
- **Repository:** https://github.com/bcollazo/catanatron
- **Documentation:** https://docs.catanatron.com
- Install it, then:
  - Run large-scale simulations between the built-in bots with the `catanatron-play` CLI.
  - Read the source of `Game`, the game state and the player classes. Understand how a player chooses an action from `playable_actions`.
  - Use the Gym environment (`catanatron_gym`) and inspect the action and observation spaces.
- **Note:** Catanatron supports trading with the bank (maritime trade) but **not** trading between players. Adding player-to-player trading is the core of this project.

### 3. LLM basics
- **Run a local model:** install [Ollama](https://ollama.com) and run a small open model (around 3–8B parameters). Alternatively, use any free-tier LLM API.
- **Hugging Face Agents Course** (Units 1–2): https://huggingface.co/learn/agents-course
- **Background reading:** Lilian Weng, *LLM Powered Autonomous Agents*: https://lilianweng.github.io/posts/2023-06-23-agent/
- Practise getting **structured JSON output** from the model and parsing it in Python. Handle the cases where the model returns invalid JSON.

### 4. Related research (skim)
- *Agents of Change: Self-Evolving LLM Agents for Strategic Planning*, which uses Catanatron as an LLM-agent benchmark: https://arxiv.org/abs/2506.04651

### Week 1 assignment
1. **Bot benchmark:** simulate at least 1,000 games between Catanatron's built-in bots (e.g. random, weighted-random, alpha-beta). Report win rates **with 95% confidence intervals**, and write 3–4 lines on what the results say.
2. **Your own heuristic bot:** write a simple rule-based player (e.g. "prioritise cities, then settlements on high-probability tiles") and benchmark it against the built-in bots.
3. **LLM trade judge:** write a function that takes a player's hand, their victory points and a trade offer (e.g. *"give 2 wheat, receive 1 ore"*), sends them to an LLM, and returns a JSON decision `{"accept": true/false, "reason": "..."}`. Test it on 10 hand-crafted scenarios and note where its reasoning is good or bad.

**Submit:** a GitHub repo (or folder) with your code, plus a short `REPORT.md` covering all three parts.

---

*Resources for Weeks 2–6 will be released as the project progresses.*
