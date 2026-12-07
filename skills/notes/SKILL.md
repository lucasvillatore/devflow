---
name: notes
description: (Experimental) Write down an idea or remark for the retro of an Issue - from the user's rough text and what was happening in the session, drafts a note with its context, asks at most two questions, and after the user's ok appends it to the Issue's notes file, which /devflow:retro always reads. The note never turns into action in the session. Use when the user runs /devflow:notes.
disable-model-invocation: true
argument-hint: "<the idea, as rough as it comes>"
---

# Notes

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Write in the configured language.

**Experimental**: the user is still testing it.

The user writes fast and rough; months later, at the retro, they must understand what they meant. The note carries the context the rough text leaves out. Capturing is all this skill does: no solution, no suggestion, no change to anything but the notes file. If the user wants to act on the idea, they ask for it afterwards.

## Steps

1. **Workspace.** The Issue or workspace already used in this session (`<plugin>/references/workspace.md`). None: ask once which one. A folder that does not exist yet is created as that reference says.

2. **Understand.** Read the argument against the session: what was happening right before (the skill, file, page, command or answer the remark is about) and what the user said about it. Fill in what the rough text implies: which file, which section, which behavior. When something a reader would need is still unclear, ask at most two short questions in one message; otherwise do not ask.

3. **Draft and show.** In the configured language:

   ```
   ## YYYY-MM-DD HH:MM · <short title>

   **Context:** <what was happening in the session, with names: skill, file, section, command>

   **The note:**
   - <what the user meant, one point per idea, in their sense; no opinion, no solution>

   > Original: <the argument, exactly as typed>
   ```

   Headings and labels in the configured language (pt-BR: `**Contexto:**`, `**A nota:**`, `> Original:`). A one-idea note can have a single point. Show it and wait: the user corrects or says ok.

4. **Append.** The file is the one with `type: Notes` in the workspace; when there is none, create `notes.md` (named in the configured language: `notas.md` in pt-BR) from `<plugin>/templates/issue/<language>/notes.md`. Append the note at the end. Never edit or remove a note already in the file. Do not add a `log.md` entry.

## Answer

One line with the path of the file, then go back to what the session was doing.
