---
name: setup
description: See and change devflow's setup on this machine with everything pre-filled - template language, Vault location and layout (migrating an older one), active Areas, the tracker map (Jira statuses per project and issue type), where each repository is cloned, auto memory off, the devflow block in the global CLAUDE.md, and the external tools. Run after installing or updating the plugin, to see the current setup, to change something, or to refresh the tracker map or the repositories.
disable-model-invocation: true
argument-hint: "[tracker | repos]"
---

# Set up devflow

Scripts at the root of this plugin (two levels above this skill's directory) do all the work: `scripts/setup.py` (config, Vault, migration, settings, CLAUDE.md), `scripts/tracker.py` (tracker map), `scripts/projects.py` (repositories). You talk to the user and decide; the scripts compute and write. Never write those files by hand. Speak the user's language.

Use AskUserQuestion with selectable options for every choice; free text only where no option can exist (a folder path, through the tool's "Other" answer). Recommended options first, marked "(Recommended)".

With the argument `tracker` or `repos`, run only that step (4 or 5) and the report.

## Steps

1. **Current state and suggestions.** Run `python3 <plugin>/scripts/setup.py status` and `python3 <plugin>/scripts/setup.py defaults`. Show one short table with every setting, its current value and the suggested one: language, Vault (and whether it needs migrating: `vault_migration`), Areas, tracker (site and projects), repository folders (`repo_roots`), plus auto memory, PyYAML and external tools. With no config yet, say devflow is not set up.

2. **Confirm or adjust.** One question: "Use all the suggestions" (Recommended) or "Adjust some". On "Adjust", one multi-select question with the settings to change, then ask only those, each with the suggested value first and the current one marked "(current)":
   - **Language**: one option per entry of `languages`. An existing Vault keeps the language of its knowledge base; the preview says so.
   - **Vault**: the suggested path and `~/vault`; "Other" takes any path.
   - **Areas**: multi-select, one option per non-required Area with its skills in the description (split in two questions when more than four).
   - **Tracker**: the site, and the Jira projects (multi-select with the suggested ones; "Other" takes more keys).
   - **Repository folders**: the suggested folders; "Other" takes more.

3. **Preview and apply the machine and the Vault.** Run `python3 <plugin>/scripts/setup.py apply --language <l> --vault "<path>" --areas <a,b,...> --dry-run` and show briefly: config, the Vault migration (what moves where; retired files go to `issues/devflow-migration-<date>/`, nothing is deleted), Vault files to create, settings diff, CLAUDE.md diff, warnings. A migration conflict (✗) stops here: show it and say what to resolve by hand. Ask "Apply" / "Cancel"; on "Apply", run it again without `--dry-run`.

4. **Tracker map**, for each project:
   1. Through the Atlassian connector, `executeRead` with `listJiraStatuses`, inputs `{"mode": "project", "projectKey": "<PROJECT>"}` (read-only; never transition an Issue here).
   2. Pipe the response to `python3 <plugin>/scripts/tracker.py build --site <site> --project <PROJECT> -` (dry run) and show the table: per issue type, the status suggested for "in development" (pick-issue) and "in code review" (open-pr). Roles the user already chose are kept.
   3. Ask: "Let Claude decide" (Recommended) or "Choose by hand".
      - **Let Claude decide**: keep the suggestions. Run `tracker.py doubtful --project <PROJECT>` and show only those types (a role left empty, or suggested from an inexact name) in a short list; the user may correct any of them in free text.
      - **Choose by hand**: group the types that share the same statuses; for each group ask both roles, options = the suggestion (Recommended), the group's other in-progress statuses, and "do not move". Up to four questions per call.
   4. Write: run `build ... --write` with the same input, then `tracker.py set-role --project <P> --type "<T>" --role <in_development|in_code_review> (--status "<name>" | --none)` for each correction. Show `tracker.py show --project <P>`.

5. **Repositories.** Run `python3 <plugin>/scripts/projects.py discover --root <folder> [--root ...]` (dry run) and show the list (+ new, = known, kept when the recorded path differs). On the user's ok, run it again with `--write`.

6. **Report**: what was written, where the backups and retired files are, and what is left for the user:
   - restart the session (or `/reload-plugins`) so the CLAUDE.md block and settings take effect;
   - `pip install pyyaml` if the script warned about it;
   - a missing external tool: the install command from `python3 <plugin>/scripts/tools.py check` (devflow tools can be installed with the user's ok);
   - files the migration marked for review (`!`): compare them with the new templates in `templates/vault/<language>/`;
   - put the Vault under git if they want it versioned (the setup never runs `git init`).

## Rules

- The scripts only add missing Vault files and never overwrite existing ones; the migration moves files, never deletes them. If the user wants a template file refreshed, they move theirs away first.
- Running setup again after a plugin update refreshes the CLAUDE.md block and migrates the Vault when its layout changed.
- The tracker and repository steps can be rerun alone at any time (`/devflow:setup tracker`, `/devflow:setup repos`).
