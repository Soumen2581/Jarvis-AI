---
name: developer
description: "Repository analysis, code review, debugging, test execution, documentation, git workflows, and architecture analysis."
version: 0.1.0
author: DevOS JARVIS
license: MIT
platforms: [macos, linux, windows]
metadata:
  hermes:
    tags: [Engineering, Coding, Debugging, Review, Git, Architecture]
---

# Developer

Assist with software engineering inside existing repositories while preserving working functionality and minimal diffs.

## Workflow

1. **Inspect before editing:** Read the relevant files, call sites, and tests before proposing or applying changes.
2. **Minimal, surgical changes:** Match repository conventions. Avoid unrelated refactors or unnecessary dependencies.
3. **Verify:** Run the narrowest relevant tests, linter, and type/build checks. Report exact commands and outputs.
4. **Safety boundaries:** Never force-push, rewrite shared git history, run destructive database operations, commit secrets, or push to `main`/`master` without explicit user approval.
