# Repositories

How a devflow skill works with a repository: **the profile says how, `local/` says where.** `devflow ctx` gives the profile of the current folder (`profile`: name, path, whether it exists).

- **Name.** A repository is known by its name in the git remote (`origin`), or its folder name when there is no remote: `devflow projects name [--dir <folder>]`. Never use the folder name directly: people clone with other names.
- **Profile (how).** `<vault>/devflow/projects/<name>.md`, shared by the team: commands, environments, resources, deploy, logs, tests already failing, rejected improvements, diagrams. `devflow projects profile [--dir <folder>]` returns its path, whether it exists and the local folder. Before running or reading anything of a repository (tests, lint, build, coverage, a resource, a database, an environment), read its profile and use what it says. Something missing: ask the user and write it in the profile, in the section the template (`devflow/projects/README.md`) gives it. Never guess a command.
- **Local folder (where).** `<vault>/local/projects.json`, this machine only and outside git: `devflow projects where <name>` (exit 1 when unknown); record a new one with `devflow projects add <name> <path>`. The setup fills it by discovering the repositories under the folders the user names (`devflow projects discover`).
- **Team or repository.** A rule for every repository goes to `devflow/conventions.md`; a rule for one repository goes to its profile.
