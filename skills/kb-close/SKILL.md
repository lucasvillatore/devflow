---
name: kb-close
description: Close knowledge base documents or a whole business context after the user approves them - moves the status from draft to active, records the decisions in the context's log.md and archives the work folder. Use when the user says a document or context is approved.
argument-hint: "<file, folder or context> [--base <path>]"
---

# Close what was approved

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Then read `<plugin>/references/kb-process.md`.

Use this skill only with the user's explicit approval in the chat for the documents in question.

1. Find the base and list the target's documents with the draft status (`status.draft` in `base.yaml`). Show the list if the target is a folder.
2. Run `devflow kb-verify --base "<base>" --path "<target>"`. With errors, do not close: show the errors.
3. Close the approved documents with the script (it verifies them, moves draft to active, sets the timestamp, writes the entry on top of the context's `log.md` and, with `--archive-work`, archives the work folder):

   `devflow kb-close --base "<base>" "<document>" ... [--decisions "<work folder>/decisions.md" --archive-work "<work folder>"]`

   Pass `--decisions` and `--archive-work` when the documents came from a work folder (`kb-context`, `kb-edit`, `kb-journey`). Never edit the status by hand.
4. Run `devflow kb-index --base "<base>"` (the indexes show the titles and descriptions).
5. Tell the user what became active and what is still a draft.
