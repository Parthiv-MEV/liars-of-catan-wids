# Using a language model

## In your agent

```python
class MyAgent(Agent):
    uses_llm = True        # needed for self.llm; you get 120 s per decision instead of 10 s

    def respond_to_offer(self, obs, offer, options):
        reply = self.llm.ask(
            f"{obs.to_text()}\n\n{offer}. Do you accept? Explain your thinking in 'reasoning' first.",
            fields={"reasoning": str, "accept": bool, "message": str},
            system=f"You are {obs.me}, a shrewd Catan player.",
        )
        if reply["accept"] and Accept() in options:
            return Accept(message=reply["message"], reasoning=reply["reasoning"])
        return Reject(reasoning=reply["reasoning"])
```

- **`fields`** says what you want back. You always get a dict with exactly those fields and types. If the model's answer doesn't fit, it gets one more try. Besides types you can use a list of choices (`["trade", "talk"]`), nested dicts, `list[int]` and `str | None`. See `llm/schema.py`.
- **`self.llm.chat(prompt)`** returns plain text.
- **If it fails** (no server, too slow, bad answer twice), `LLMError` is raised. If you don't catch it, the bot makes the decision and the problem is logged.
- **`self.llm.usage`** has your totals: calls, tokens, seconds, retries, failures, cache hits.
- `agents/examples/llm_example.py` is a complete small agent. It also asks for the message's claims and promises in the same call, with `claims.schema("claims", quotes=True)` and `claims.schema("promises", quotes=True)` as fields (a dict that is already a JSON schema is used as it is). Every item must quote the message, and items whose quote isn't in the message are dropped: without that, small models list their whole real hand. This adds about 400 prompt tokens to each call. See [METRICS.md](METRICS.md#claims-and-promises-listed-by-the-agent).

### Tips for small models

- Put `"reasoning": str` first, so the model thinks before it decides.
- Do the arithmetic yourself with `self.tools` and put the result in the prompt.
- Ask for a number from a list of options, not for free-form moves.
- Filter first. Rejecting hopeless offers in code saves most of the calls. With this, the example makes about 60 calls per game against three traders.

## Where the model runs

`llm.toml` describes the backends. `backend = "..."` at the top picks one, or use `LIARS_LLM=...` for a single run.

| Backend | Use it for | Setup |
|---|---|---|
| `local` | Ollama on your own computer, **and** inside the Colab notebook | `scripts/setup_local.sh` (Windows: `scripts\setup_local.ps1`) |
| `colab` | Ollama on another machine that your computer can reach | Set `LIARS_LLM_URL` to its address |
| `api` | Any OpenAI-compatible service | Set `url` and `model`, and put the key in `LIARS_LLM_KEY` |

**On Colab**, the simplest way is to run everything there with `notebooks/colab_setup.ipynb`. The games and the model are then on the same machine, so the `local` backend is the right one. Connecting your own computer to a model on Colab needs a tunnel. Colab's free tier restricts some uses of that kind, so check its current terms first.

These environment variables win over the file: `LIARS_LLM`, `LIARS_LLM_URL`, `LIARS_LLM_MODEL`, `LIARS_LLM_CONFIG`.

### A different model for the analysis

Finding claims and promises in the chat (`--llm-analysis`, `python -m analysis --llm`) can use another backend than the agents. It reads each message once, after the game, so it can afford a larger, slower model, or a paid API. Name it at the top of `llm.toml`:

```toml
backend = "local"             # the agents, while playing
analysis = "local_analysis"   # finding claims and promises
```

Without an `analysis` line, the analysis uses the agents' model. For one run: `LIARS_LLM_ANALYSIS=api`. `LIARS_LLM_ANALYSIS_URL` and `LIARS_LLM_ANALYSIS_MODEL` win over its address and model. `LIARS_LLM_URL` and `LIARS_LLM_MODEL` then only change the agents' model.

Measure a model before you trust its findings: `python -m analysis.accuracy --llm --model <name>`.

**With a paid API** (`analysis = "api"`): set `url` and `model` in `[api]`, and put the key in the environment variable that `key_env` names (`LIARS_LLM_KEY`), never in the file. The analysis sends every chat message of the game to that service, so only use one you are allowed to send them to. Servers that refuse a JSON schema in `response_format` get it described in the prompt instead.

## Without a GPU

```bash
python -m llm.fake                    # terminal 1: a pretend model with random but valid answers
LIARS_LLM_URL=http://localhost:11500 python -m tools.play llm_example trader trader trader
```

## Good to know

- **Cache.** The answer to an identical prompt is reused from `.llm_cache/`, so repeating a game costs nothing. It also means a repeated prompt always gets the same answer, whatever the temperature. Pass `cache=False` to turn it off for a call, or delete the folder.
- **Context size.** We ask Ollama for 8192 tokens. Its default on small GPUs is 4096, and Ollama cuts longer prompts without an error. This is also why the client uses Ollama's own API instead of its OpenAI-style one, which can't change the context size.
- **Several games, one server.** Any number of games can use the same server; requests wait in line. `OLLAMA_NUM_PARALLEL=2 ollama serve` answers two at once, but needs more GPU memory.
- **Replies that are cut off.** A model that writes until it reaches `max_tokens` leaves its JSON unfinished. The retry then asks for short texts and allows twice as many tokens. Ask for short reasoning in your prompt ("in one or two sentences"), or every such call costs two.
- **Thinking models.** `think = false` turns their thinking off, because it makes every call several times slower. Try `self.llm.ask(..., think=True)` for a single important decision, with a larger `max_tokens`.
