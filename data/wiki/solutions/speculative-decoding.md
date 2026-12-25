---
slug: speculative-decoding
kind: solution
title: "Speculative decoding: draft cheaply, verify in parallel"
area: latency
status: active
obstacles: [agent-latency]
related_storylines: []
evidence: []
updated: 2026-12-04
themes:
  - key: serving-default
    title: Speculation as a production serving default
    summary: Speculation now ships with the model; open drafters arrive alongside trillion-parameter releases and in vLLM day-0 support, so self-hosters rarely train their own.
  - key: draft-methods
    title: Picking and tuning the draft method per model and accelerator
    summary: The draft method is a per-workload choice tuned at the serving budget; recent work raises acceptance for structured output, calibrated drafts, and repetitive text, and overlaps drafting with verification.
  - key: agent-context
    title: Speculation for long agent contexts
    summary: Drafter acceptance drops with distance to the needed text; research answers include shared caches and letting drafter and verifier see different context.
---

## TL;DR
Generate several candidate tokens cheaply with a small *draft* model (or a
lightweight head), then let the full model verify them in a single parallel
forward pass. Accepted tokens come "for free," so latency drops without
changing the output distribution. It attacks the strictly sequential,
one-token-at-a-time decode that dominates an agent's wall-clock.

## State of the art
Speculative decoding is now part of how open models ship. Trillion-parameter
releases such as Kimi K3.1 Pro arrive with published DSpark and DFlash2
drafters, and vLLM ships speculation in a new model's day-0 support.

**The draft method is a per-workload choice.** Native MTP heads, EAGLE-3,
parallel drafters (DFlash, DSpark), and draft-model-free suffix decoding all
run in vLLM on NVIDIA and AMD. Typical speedups are 1.6-2.9x; vendor
headlines of up to 15x are ceilings, not planning figures.

**Acceptance rate is the number to tune, and agent output is easy to
predict.** Recent methods raise acceptance without a bigger drafter:
grammar-forced tokens act as a free second draft for JSON and tool calls,
temperature-scaling the drafter adds up to ~10%, and GPU suffix decoding
exploits repeated code and tool output while staying ahead of plain decoding
at 256 concurrent requests. The best setting depends on the draft budget:
sharpness tuned for a 256-node tree costs 3-7% more target calls on a
sampled chain, so benchmark a drafter at the budget you serve.

**Mean throughput hides tail regressions.** In a batch, one request's drafts
lengthen the step for all; SGLang's default slowed about a quarter of requests
while raising throughput 13%. Per-request delay caps keep the gain and cut
regressions below 1%.

**Lossy variants carry a security cost.** Relaxed acceptance raises jailbreak
and injection success faster than it lowers utility, so lossless verification
stays the safe default.

**The open problem is long agent context.** Drafter acceptance falls with
the distance back to the text it needs, and drafter KV memory competes with
the target. Drafters that share the target's cache and sparse attention, and
asymmetric schemes where drafter and verifier see different context, are the
current research answers, not yet framework defaults.

## Trade-offs
Lossless by construction: the full model still verifies every token, so
quality is unchanged. The win depends entirely on **acceptance rate**. If draft
and target disagree often (out-of-distribution inputs, a poorly matched draft
model), you pay for the draft *and* the verify and can come out slower.

It costs extra memory and serving complexity: a second model or draft head to
host and keep in sync with the target. The speedup is real on decode-bound,
long-output work but marginal on short replies or prefill-bound prompts.

Treat it as a serving-layer knob tuned to the actual workload. Workload
characterization ([agent latency](/topic/agent-latency)) and speculation are
complementary, not alternatives.

## Why it matters for platform engineers
It is one of the few latency levers that doesn't force a quality trade: the
output matches what the target model would produce alone, so it is safe to
enable broadly once the draft pairing is tuned.

For agent traffic, the same sequential decode is paid on every loop step, so
the per-call saving compounds across a run. Validate it against your own traces
before reaching for a smaller, lossy model, and add acceptance rate to your
serving dashboards alongside TTFT and throughput.
