---
name: dbq
description: Query databases (MongoDB, MySQL, Redis) read-only through `dbq`, which reads the connection from the `pass` store and never prints it. Use whenever the user asks to look at, query, count or investigate data in a database, to configure or add a database, or to test a connection.
---

# Databases through dbq

`dbq <project> <env> <name> [client args]` reads the URI at `<project>/<env>/db/<name>` in `pass` and opens the right client (`mongosh`, `mysql` or `redis-cli`). Extra arguments go to the client. `/devflow:setup` installs the command in `~/.local/bin`; without it on the PATH, ask the user to run `/devflow:setup` and stop.

Entries in `pass` follow `<project>/<env>/db/<name>`, with the URI on the first line (`mongodb://`, `mysql://`, `redis://`). Find the database first in the Resources section of the repository profile (`profile.path` of `devflow ctx`; how profiles work: `<plugin>/references/projects.md`), which names the `pass` entry or the `dbq` command of each database per environment. Otherwise list the entries with `pass ls` (names only), and offer to add the database you used to the profile.

## Queries (always non-interactive)

```bash
dbq shop stg main --eval 'db.orders.countDocuments({status: "paid"})'           # MongoDB
dbq shop stg main --eval 'JSON.stringify(db.orders.find({}, {status:1}).limit(5).toArray())'
dbq shop stg main -e 'SELECT id, status FROM orders ORDER BY id DESC LIMIT 5'   # MySQL
dbq shop stg cache --scan --pattern 'session:*' | head -20                      # Redis
```

## Configure a database

When the user asks to configure or add a database, ask which type it is (MySQL, MongoDB or Redis) if they did not say. Then answer with **only** the command, the URI format of that type and the encoding line; do not explore the repository, write a script or explain further. Fill in the project, environment and name the user gave; leave the rest as placeholders. The user runs the command in their own terminal and pastes the URI there: never ask for the password in the chat.

```
pass insert <project>/<env>/db/<name>
```

| Type | URI |
| :-- | :-- |
| MySQL | `mysql://<user>:<password>@<host>:3306/<database>` |
| MongoDB | `mongodb://<user>:<password>@<host>:27017/<database>?authSource=admin` (Atlas: `mongodb+srv://<user>:<password>@<host>/<database>`) |
| Redis | `redis://<user>:<password>@<host>:6379/0` (no user: `redis://:<password>@<host>:6379/0`; TLS: `rediss://`) |

Encoding line: special characters in the password must be percent-encoded (`@` is `%40`, `/` is `%2F`, `#` is `%23`, `%` is `%25`).

## Test a connection

Run `dbq --test <project> <env> <name>` and tell the user whether it worked, with the reason it gives when it did not. Nothing else: no commands of your own, no investigation unless the user asks. It prints one line, `OK` (exit 0) or `FAILED: <reason>` (exit 1), and gives up on a server that does not answer in 10 seconds.

## Rules

- **Never** run `pass show` nor print a URI or password. Use only `dbq`.
- **Read-only by default.** Before any write (`insert`, `update`, `delete`, `drop`, `UPDATE`, `DELETE`, `ALTER`, `TRUNCATE`, `SET`, `DEL`, `FLUSH*`...), show the exact command and ask for explicit confirmation, above all in production.
- Always limit results (`LIMIT`, `.limit()`, `| head`); prefer counts and aggregations to dumping collections.
- When the environment is unclear, use a test environment before production, or ask.
- `pass could not read` (or `dbq` hangs): the GPG agent is locked. Ask the user to unlock the store in their terminal (e.g. typing `! pass show <entry> >/dev/null` at the prompt) and try again. Do not look for another entry name.
- `is not in the pass store`: the name is wrong; run `pass ls` and check the name with the user.
