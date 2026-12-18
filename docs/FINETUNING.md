# Fine-tuning a model

A stretch goal. Try better prompts first: they are faster to test, and often enough.

| Step | File | State |
|---|---|---|
| 1. Make training data | `finetune/export.py` | Works |
| 2. Imitate the winners (SFT) | `finetune/train_sft.py` | Stub, for you to write |
| 3. Prefer the better answer (DPO) | `finetune/train_dpo.py` | Stub, for you to write |
| 4. Is it really better? | `finetune/evaluate_finetuned.py` | Stub, for you to write |

`notebooks/finetune_colab.ipynb` goes through the same steps on Colab.

## 1. The data

```bash
python -m tools.evaluate mentees/<name>/agent.py --boards 50 --skip-boards 100 --log-level full --out results/data
python -m finetune.export results/data/logs --out finetune/data
```

- `--skip-boards 100` makes the data on boards 101 and up. **Never train on the boards you evaluate on**, and those are always the first ones.
- `--boards 50` is 200 games. That is quick for rule-based agents, but can take days with a model: start with 5.
- `--log-level full` is needed, because the smaller logs don't keep prompts.
- `--only-llm` leaves out decisions that no language model made. Exporting takes a few seconds per game.

Every line in the files is one example.

**`sft_train.jsonl`**: something the winner of a game decided.

```json
{"messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}],
 "info": {"seed": 15614, "agent": "rule_based", "turn": 9, "method": "choose_action", "prompt": "standard"}}
```

**`dpo_train.jsonl`**: an offer somebody got, with the better and the worse answer.

```json
{"prompt": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
 "chosen": [{"role": "assistant", "content": "{\"type\": \"Accept\"}"}],
 "rejected": [{"role": "assistant", "content": "{\"type\": \"Reject\"}"}],
 "info": {"gain": 0.117, "answered": "Accept", "...": "..."}}
```

- `sft_valid.jsonl` and `dpo_valid.jsonl` look the same, and come from other boards: about 10% of them (`--validation`), and at least one whenever there are two or more. Use them to check your model, never to train it.
- `info` says where an example comes from. Remove it before training.
- `"prompt": "llm"` in `info` means that this is the real prompt and reply of a language model. `"standard"` means that a rule-based agent decided, and we wrote a prompt from what it could see.
- Decisions made by a built-in bot are left out.
- These are the conversational formats of the [TRL library](https://huggingface.co/docs/trl/dataset_formats).

### Know what you are teaching

- **Winners also make bad moves**, and Catan has a lot of luck. Imitating winners is a rough guide, not the truth.
- **"Better" in the DPO pairs is our own yardstick:** the answer that improves the player's hand, by `hand_score` in `catan/value.py`. The `trader` bot decides in the same way, so a perfect student trades like `trader`. Offers from players with 8 points or more are left out.
- **The answers are lopsided.** In a test with 20 games, rejecting was better in 77% of the pairs. A model that always rejects would look good, so balance the data or check both kinds apart.
- **Your agent has to use the same kind of prompt** as the training data. The DPO pairs use the standard prompt, not your agent's.
- **Lies are copied too.** If the winner lied, the model learns to lie. Does a model trained only on honest games win less? That would make a good project.

## 2. What fits where

LoRA trains a small add-on instead of the whole model, which saves a lot of memory. Approximate needs from [Unsloth's Qwen3.5 guide](https://unsloth.ai/docs/fr/modeles/qwen3.5/fine-tune):

| Model | GPU memory for LoRA | Laptop with 8 GB | Colab T4 (16 GB) |
|---|---|---|---|
| Qwen3.5 0.8B | 3 GB | yes | yes |
| Qwen3.5 2B | 5 GB | yes | yes |
| Qwen3.5 4B | 10 GB | no | yes |
| Qwen3.5 9B | 22 GB | no | no |

- We haven't tested any of this ourselves.
- 4-bit training (QLoRA) needs less memory, but [another version of that guide](https://unsloth.ai/docs/zh/mo-xing/qwen3.5/fine-tune) advises against it for Qwen3.5.
- Longer examples need more memory. Ours are about 700 tokens on average and 1,200 at most with standard prompts. Check yours.
- The T4 doesn't support the `bf16` number format well. Use `fp16` there.
- Free Colab sessions end without warning. Save your adapter to Google Drive as you go.
- **Time one training step first,** and multiply. That tells you more than any estimate here.

## 3. Training

1. Train on 50 examples until the model repeats them. If it can't, something is broken.
2. Then use all the data for one pass, and watch the validation loss.
3. Only then try DPO, starting from your SFT adapter.

Libraries: [TRL](https://huggingface.co/docs/trl) with PEFT, or [Unsloth](https://unsloth.ai/docs), which is faster and needs less memory.

## 4. Using and testing your model

Ollama can [import your model](https://docs.ollama.com/import). The safest way is to merge the adapter into the base model, convert the result to GGUF with llama.cpp (or let Unsloth export it), and run `ollama create`. Loading an adapter directly only works for some model families.

Then compare it with the model you started from:

```bash
python scripts/benchmark_llm.py <original> <yours>
LIARS_LLM_MODEL=<yours> python -m tools.evaluate mentees/<name>/agent.py --boards 10
```

- Use the same boards and the same quantization for both.
- Don't evaluate on boards you trained on (see step 1).
- Look beyond the win rate: bad trades, broken promises, invalid JSON. Forty games can't show a small improvement in wins.
