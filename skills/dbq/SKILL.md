---
name: dbq
description: Query databases (MongoDB, MySQL, Redis) read-only through `dbq`, which reads the connection from the `pass` store and never prints it. Use whenever the user asks to look at, query, count or investigate data in a database.
---

# Databases through dbq

`dbq <project> <env> <name> [client args]` reads the URI at `<project>/<env>/db/<name>` in `pass` and opens the right client (`mongosh`, `mysql` or `redis-cli`). Extra arguments go to the client. The command is on the PATH while devflow is enabled.

Entries in `pass` follow `<project>/<env>/db/<name>`, with the URI on the first line (`mongodb://`, `mysql://`, `redis://`). Find the database first in the Resources section of the repository profile (`references/projects.md` at the root of this plugin; `python3 <plugin>/scripts/projects.py profile` gives its path), which names the `pass` entry or the `dbq` command of each database per environment; `<plugin>` is two levels above this skill's directory. Otherwise list the entries with `pass ls` (names only), and offer to add the database you used to the profile.

## Queries (always non-interactive)

```bash
dbq shop stg main --eval 'db.orders.countDocuments({status: "paid"})'           # MongoDB
dbq shop stg main --eval 'JSON.stringify(db.orders.find({}, {status:1}).limit(5).toArray())'
dbq shop stg main -e 'SELECT id, status FROM orders ORDER BY id DESC LIMIT 5'   # MySQL
dbq shop stg cache --scan --pattern 'session:*' | head -20                      # Redis
```

## Rules

- **Never** run `pass show` nor print a URI or password. Use only `dbq`.
- **Read-only by default.** Before any write (`insert`, `update`, `delete`, `drop`, `UPDATE`, `DELETE`, `ALTER`, `TRUNCATE`, `SET`, `DEL`, `FLUSH*`...), show the exact command and ask for explicit confirmation, above all in production.
- Always limit results (`LIMIT`, `.limit()`, `| head`); prefer counts and aggregations to dumping collections.
- When the environment is unclear, use a test environment before production, or ask.
- `pass could not read` (or `dbq` hangs): the GPG agent is locked. Ask the user to unlock the store in their terminal (e.g. typing `! pass show <entry> >/dev/null` at the prompt) and try again. Do not look for another entry name.
- `is not in the pass store`: the name is wrong; run `pass ls` and check the name with the user.
