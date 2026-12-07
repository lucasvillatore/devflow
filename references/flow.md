# devflow

This machine uses the devflow workflow. Vocabulary: an **Issue** is the tracker item (e.g. `ABC-123`); a **Task** is an internal unit of work planned from it (one file, one deliverable, one commit). Never mix the two.

Areas, in the usual order (each can be used on its own):

1. **issue**: pick the Issue and load its context.
2. **planning**: interview until no decision is open, then split into Tasks.
3. **development**: implement one Task at a time: ready for development → in development → code review → ready for test → testing → done. There is no development skill yet: ask for the implementation directly. Task files change only through `scripts/tasks.py` (`references/tasks.md`), never by hand.
4. **delivery**: open the pull request.
5. **investigate**: read data, logs and infrastructure (read-only by default).
6. **knowledge**: the knowledge base in `<vault>/knowledge/` (journeys, contexts, rules, glossary): how the product behaves.

Every artifact of a piece of work lives in its **workspace**: `<vault>/issues/<ISSUE-KEY>/`, or `<vault>/issues/<name>/` for work without an Issue (`devflow ctx` gives the Vault path and the workspace). Components exchange files there; they never depend on each other.

Team conventions and repository profiles live in the Vault under `devflow/` (the conventions are imported below); what belongs to this person and machine (AWS profiles, where each repository is cloned) lives in `local/`.
