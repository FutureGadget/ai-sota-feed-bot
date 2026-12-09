---
title: "Google BugFixAgent reverts its own fix to prove the new regression test fails without it"
date: 2026-12-09
theme: merge-gates
evidence: [a1ced6a58527ea25]
---
When one model writes both the patch and its regression test, the test can pass without ever touching the defective path. Google's BugFixAgent closes that hole with a deterministic gate on every submission:

1. Static analysis, then an independent critic pass in a clean context.
2. **Forward check:** with the fix applied, existing tests and the new test pass.
3. **Reverse check:** the fix is reverted, the new test stays, and it must fail.

A test that passes both ways is flagged as vacuous and returned as structured feedback within a bounded retry budget. Passing patches still go to team review; nothing lands unapproved.

Lessons from reviewer rejections go into a knowledge store indexed by error category, not into one global prompt.
