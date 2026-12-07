---
name: kb-verify
description: Run the mechanical checks of the knowledge base - valid YAML frontmatter, fields and types, the folder of each type, template sections, broken links, anchor links, forbidden phrases and terms, generated index sections up to date. Use when asked to verify or validate the base, or after editing documents.
argument-hint: "[file or folder] [--base <path>]"
---

# Verify the base

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop.

1. Find the base (see `<plugin>/references/kb-process.md`).
2. Run the checks:

   `devflow kb-verify --base "<base>" [--path "<file or folder, relative to the base>"]`

3. Show the result to the user: errors first, then warnings.
4. Fix nothing unless asked. If the user asks, fix and run again until there are no errors.

Errors break the base (invalid YAML, broken link, missing required section, a document outside its type's folder, an index whose generated sections are out of date: fix with `devflow kb-index`). Warnings are suspicions (system term, forbidden phrase) and may be false positives.
