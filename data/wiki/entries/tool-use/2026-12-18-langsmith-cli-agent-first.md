---
title: "Agents now drive most LangSmith CLI traffic; typed exit codes and one-call commands cut tokens 30-78%"
date: 2026-12-18
theme: agent-native-surfaces
evidence: [cd48d5936e1429b7]
also: [agent-cost]
---
LangChain rebuilt its LangSmith CLI after coding agents became most of its traffic, which grew almost 4x in five weeks. The changes target what an agent needs and a person does not:

- **Exit codes with one meaning each** (bad input, auth, not found, conflict, timeout, unavailable, rate limited), and errors that end with the command that fixes them.
- **Safe retries:** `--if-not-exists` on creates; deletes refuse without a terminal unless `--yes` is passed.
- **Predictable output:** one pagination model, JSON everywhere, `[]` never `null`, `--jq` on every command, credentials kept in the OS keychain.
- **One-call jobs** such as `investigate`, which diffs failures against the prior week.

On debugging tasks the named commands used **30-78% fewer tokens** (vendor-reported). Input tokens grew roughly with the square of call count.
