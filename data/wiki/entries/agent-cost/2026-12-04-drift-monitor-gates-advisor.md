---
title: "A 3.35B drift scorer calls the stronger advisor on 2% of clean sessions' turns and lifts checks to 99%"
date: 2026-12-04
theme: routing
evidence: [308ba66ffd9d0f8e]
also: [agent-observability]
---
Cheap agents wander from the request while producing plausible work, and reviewing every step with a stronger model costs more than the agent. This paper fine-tunes tiny-aya-global (3.35B) to read the session and emit a 0-100 drift score. Above a threshold, a stronger advisor is called.

On 770 held-out real sessions AUROC is 0.960, with 5.4% false alarms on clean steps. Two frontier models given the same prompt raised 5-6x more false alarms at equal recall. On a live agent over 256 sessions, unrequested files fell from 2.48 per session to 0 and passing task checks rose from 84% to 99%. That used 29% of per-turn review calls on drifting sessions and 2% on clean ones.

Reported misses: deletions, agents that refuse correction, and drift inside a requested file.
