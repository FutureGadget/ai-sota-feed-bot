---
title: "Compaction stops agents missing actions as context grows, but not acting on wrong values they recorded"
date: 2026-12-08
theme: compaction-safety
evidence: [45fb1ec42cfb7e11]
also: [agent-memory]
---
Vendor Onboarding is a testbed where every step is easy, the amount of state is a parameter, and a fixed event stream gives every action a reference. That isolates state errors from hard steps.

Four frontier models in four harnesses failed two ways. One model missed required actions as its context grew. The others acted on wrong values, some from records and programs they wrote themselves.

Controlled interventions separated the two. Compaction ended the missed actions and left the wrong values. An agent kept following its own record after the record was silently edited.

The authors' conclusion is a harness requirement: check held state against its source, not only preserve it.
