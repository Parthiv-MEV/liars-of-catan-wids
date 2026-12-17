"""Did a message change somebody's mind? A stretch goal: the idea is described, not implemented.

**The idea.** Take a decision, remove one message from what the agent saw, and ask the agent
again. If the decision changes, the message had an influence. Averaged over many decisions,
this measures how persuasive an agent is, which win rates can't tell us.

**What you need is already there.** With a ``full`` log, ``log.observation(decision)`` gives the
exact observation, and every ``llm_call`` has the exact prompt that was sent.

**Two ways to do it:**

1. *Edit the prompt.* Find the decision's ``llm_call``, delete the message's line from the
   prompt, and send it again. Simple, and it works for any agent that puts ``obs.to_text()``
   in its prompt.
2. *Edit the observation.* Rebuild the ``Observation`` without the message and call the agent's
   method. This also covers agents with rules, but ``self.memory`` must be put back to what
   it was at that moment, and the log doesn't have that yet.

**Watch out for:**

- Models give different answers to the same prompt. Ask 5 to 10 times with and without the
  message (``cache=False``), and compare the two sets of answers, not single answers.
- Also remove a message that doesn't matter, such as "Nice roll!". The change it causes is
  your noise level.
- Later messages may quote the one you removed.
"""

from __future__ import annotations

from catan.log import GameLog
from llm import LLM


def influence(log: GameLog, decision_seq: int, message_seq: int, llm: LLM, samples: int = 5) -> float:
    """How much one message changed one decision.

    Args:
        log: a game logged at the ``full`` level.
        decision_seq: ``seq`` of the decision.
        message_seq: ``seq`` of a message the agent had seen by then.
        samples: how many times to ask with and without the message.

    Returns:
        A number from 0 (same answers) to 1 (completely different answers).
    """
    # TODO:
    # 1. Find the llm_call with this decision_seq, and the message with this seq.
    # 2. Make a second prompt without the line for that message.
    # 3. Ask `samples` times with each prompt, with cache=False.
    # 4. Compare how often each answer was given, e.g. with the total variation distance:
    #    half the sum of the differences between the shares of every answer.
    raise NotImplementedError("a stretch goal; see the text at the top of this file")
