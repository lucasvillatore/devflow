#!/usr/bin/env python3
"""Print the devflow catalog: what devflow is, every Area with its skills and agents, which Areas are on, and what is planned (open issues of the repository, through `gh`; left out when `gh` is missing or fails).

Usage: python3 catalog.py
Standard library only.
"""
import json
import os
import re
import shutil
import subprocess

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def frontmatter(path):
    text = read(path)
    if not text.startswith("---\n"):
        return {}
    block = text[4:text.find("\n---", 4)]
    return dict(re.findall(r"^([\w-]+):\s*(.*)$", block, re.M))


def planned(repository):
    """Open issues of the devflow repository, priority first, or None when gh is missing or fails."""
    slug = re.sub(r"^https://github\.com/|\.git$", "", repository or "")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", slug):
        return None
    try:
        result = subprocess.run([shutil.which("gh") or "gh", "issue", "list", "--repo", slug, "--state", "open", "--limit", "200", "--json", "number,title,labels"],
                                capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        issues = json.loads(result.stdout)
    except ValueError:
        return None
    rows = [(any(label["name"] == "priority" for label in issue.get("labels", [])), issue["number"], issue["title"]) for issue in issues]
    return sorted(rows, key=lambda row: (not row[0], row[1]))


def main():
    areas = json.loads(read(os.path.join(PLUGIN, "components.json")))["areas"]
    plugin = json.loads(read(os.path.join(PLUGIN, ".claude-plugin", "plugin.json")))
    config = json.loads(read(CONFIG)) if os.path.exists(CONFIG) else None
    active = set(config.get("areas", [])) if config else None

    print(read(os.path.join(PLUGIN, "references", "flow.md")).strip())
    print("\n# Catalog\n")
    print("Setup: " + (f"done (Vault: {config['vault']}, language: {config['language']})" if config else "not done yet, run /devflow:setup"))
    for name, area in areas.items():
        state = "required" if area.get("required") else ("on" if active is None or name in active else "off")
        print(f"\n## {name} ({state})")
        skills = area.get("skills", [])
        if not skills:
            print("- nothing yet")
        for skill in skills:
            meta = frontmatter(os.path.join(PLUGIN, "skills", skill, "SKILL.md"))
            who = "user only" if meta.get("disable-model-invocation") == "true" else "user or Claude"
            print(f"- /devflow:{skill} ({who}): {meta.get('description', '')}")
    agents_dir = os.path.join(PLUGIN, "agents")
    if os.path.isdir(agents_dir):
        print("\n## agents (started by the skills, not by the user)")
        for name in sorted(os.listdir(agents_dir)):
            meta = frontmatter(os.path.join(agents_dir, name))
            print(f"- devflow:{meta.get('name', name[:-3])}: {meta.get('description', '')}")
    rows = planned(plugin.get("repository"))
    if rows is not None:
        print("\n## planned (open issues on the repository, not available yet)")
        for priority, number, title in rows:
            print(f"- #{number} {title}" + (" (priority)" if priority else ""))
    print(f"\nRepository (for issues and suggestions): {plugin.get('repository', 'unknown')}")


if __name__ == "__main__":
    main()
