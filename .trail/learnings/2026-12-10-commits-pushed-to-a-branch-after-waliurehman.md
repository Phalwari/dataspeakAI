---
title: "Commits pushed to a branch after its PR merged never reach main; changelog conflicts keep both sides, newest first"
author: Waliurehman
date: 2026-12-10
branch: fix/qa-report-2026-12-10
cost: { minutes: 1, tokens: 1311 }
id: l-e7009a61
scope: repo
status: active
src: agent
---

## Decided
- GitHub does not carry commits pushed after a PR is merged into main. To land them, open a new follow-up PR from the same branch.
- A changelog conflict under the Unreleased heading is resolved by keeping both sides and only deleting the conflict markers: the branch's newer entry first, then main's entries. Never drop either side's entries.

## Watch out
- The changelog conflicts almost every time two branches land on the same day, because every task adds an entry at the top of Unreleased. Code files usually merge cleanly; check with a test merge before assuming a real conflict.
- Do the merge in a temporary worktree when the main checkout has uncommitted work on another branch.

In the code:
- Find commits missing from main: `git log --oneline origin/main..origin/<branch>`
- Test a merge without touching the working tree: `git merge-tree --write-tree --name-only origin/main origin/<branch>`
- The `gh` CLI is not installed on this machine; give the compare URL `https://github.com/Phalwari/dataspeakAI/compare/main...<branch>` instead.
