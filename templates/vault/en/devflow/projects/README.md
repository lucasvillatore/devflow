# Repository profiles

One file per repository (`<repo>.md`, named after the repository's name in its git remote). devflow skills read and complete these files; when something is missing, they ask and write it. Every field and section is optional: use only what the repository has. Where the repository lives on this machine is not here: it is in `local/projects.json`.

Next to each field or section, who uses it.

```markdown
# <repo>

## Commands

- Default branch: <branch>                         (open-pr)
- Tests of changed files: <command, with {files}>  (open-pr, refactor, investigate-issue)
- Lint of changed files: <command, with {files}>   (open-pr)
- Build: <command>                                 (open-pr)
- Full suite: <command>                            (refactor-plan, investigate-issue)
- Coverage: <command>                              (refactor)
- Complexity limit: 10                             (refactor, refactor-plan)

## Environments

(investigate-issue, awsq, dbq) The environments of this repository, with the names the team uses
(e.g. dev, hml, staging, production), and how to reach each one: URL, branch that deploys,
cloud account or project.

## Resources

(investigate-issue, awsq, dbq) Where the repository runs and keeps things, on any provider
(AWS, GCP, Azure, Kubernetes, Vercel, own servers): services, queues, buckets, databases.
One column per environment declared above.

| Resource | <environment 1> | <environment 2> |
| :-- | :-- | :-- |

## Deploy and configuration

Only what differs from the team conventions (`devflow/conventions.md`).

## Logs

Only what differs from the team conventions.

## Tests already failing

(open-pr, refactor, investigate-issue) Tests that fail for reasons unrelated to the change, with the
date they were checked, so they are not mistaken for a new failure.

## Rejected improvements

(analyze) Improvements the user rejected, with date and reason; analyze does not suggest them again.

## Diagrams

(draw) Mermaid source of technical flows of the repository.
```
