# Review checklist

The reviewer checks each item and reports the file, the line and the suggested fix.

## Structure

- [ ] The frontmatter has every required field, and the `type` exists in the configuration.
- [ ] The sections follow the type's template, in order.
- [ ] The document is in the right folder: journey in `Journeys/`, standalone rule and lifecycle at the context root, term in the context's `Glossary/` (at the root only the terms shared by several contexts).
- [ ] The document is listed in the folder's `index.md`, with the same description as the frontmatter.

## Content

- [ ] Each fact has a single owner. Nothing repeats another document: link to it.
- [ ] No behavior without a business decision appears as a rule. It is under "To be confirmed".
- [ ] The rule's `nature` matches its text: invariant says "always/never" about two or more concepts, condition holds at the moment of an action, policy says "when X, do Y", calculation derives a value.
- [ ] The rule is a business decision, not a bug fix nor a term's definition. If someone from the business would say "of course, that is what X means", it is not a rule: it goes to the term, to a broader rule or to the Issue.
- [ ] Nothing contradicts another document of the base.
- [ ] Examples are concrete, with values, and show different scenarios.

## Writing

- [ ] Policy comes first. No "If X, the system does Y" sentences.
- [ ] No system, service, queue, endpoint, table or class names.
- [ ] The description does not repeat the content.
- [ ] Name/Description blocks only for values and states. Non-terminal before terminal.
- [ ] No tables (only the lifecycle's transitions table), no `#` links, no Citations, no "Where it applies".

## Names

- [ ] The file name is a business name, first letter capitalized, with spaces.
- [ ] A rule's name states the policy.
- [ ] No folder has a system name.

## Journey

- [ ] A person walks the path. A process the business runs on its own is a context, not a journey.
- [ ] Each step has one sentence and at most one link.
- [ ] Every gap is under "Open points".

## Lifecycle

- [ ] The concept changes state in some journey. A concept without states is a term.
- [ ] Non-terminal states come before terminal ones, in Name/Description blocks.
- [ ] The transitions table has the columns From, Action, Who, To, Condition, and every state appears in it.
- [ ] A condition that holds only at the moment of the action stays in the table, not in a rule. A rule that applies in the transition is linked in the cell.
- [ ] Each invariant holds for this concept alone and ends with its tolerance. No mechanism (lock, index): that is engineering.
