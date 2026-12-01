#!/usr/bin/env python3
"""PreToolUse hook: a knowledge base document is written only when an approved kb plan covers it.

Reads the hook payload on stdin. For Write, Edit, MultiEdit and NotebookEdit on a file inside the Vault's
journeys, contexts or glossary folders (not index.md or log.md, which the kb scripts build), it allows
the call only when an approved plan in <vault>/.kb/work/ lists the file (kb_plan.py). Otherwise it
blocks (exit 2) and says how to get the approval. Anything else passes.

Limits: it does not see shell writes (mv, sed, scripts); the approval is a field the kb skills set after
the user approves in the chat.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return
    if payload.get("tool_name") not in TOOLS:
        return
    tool_input = payload.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not path:
        return
    import kb_base
    vault = kb_base.vault_path()
    if not vault or not os.path.exists(os.path.join(vault, ".kb", "base.yaml")):
        return
    path = os.path.abspath(os.path.expanduser(path))
    if os.path.commonpath([path, vault]) != vault:
        return
    rel = os.path.relpath(path, vault)
    cfg = kb_base.load_config(vault)
    top = rel.split(os.sep)[0]
    kb_folders = {kb_base.folder_of(cfg, r) for r in kb_base.ROLES} - {None}
    reserved = set(cfg.get("reserved", ["index.md", "log.md"]))
    if top not in kb_folders or os.path.basename(rel) in reserved or not rel.endswith(".md"):
        return
    import kb_plan
    if kb_plan.covered(vault, cfg, rel):
        return
    plugin = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.stderr.write(
        f"Blocked: '{rel}' is a knowledge base document and no approved kb plan covers it.\n"
        "Base documents are written only through the kb skills, after the user approves what each change is "
        "(decision, definition, journey). Use /devflow:kb-edit for one document, /devflow:kb-context or "
        "/devflow:kb-journey for more. After the user approves in the chat, record it with:\n"
        f"  python3 {plugin}/scripts/kb_plan.py add --base \"{vault}\" --work \"<short name>\" "
        f"--kind <decision|definition|journey> --target \"{rel}\" --approve\n")
    sys.exit(2)


if __name__ == "__main__":
    main()
