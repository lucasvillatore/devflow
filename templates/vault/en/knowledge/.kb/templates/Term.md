# Template: Term

## What it is

The meaning of a word with its own sense in the business, that an outsider would ask "what is that?" about (the context's language, in DDD). It contains no rules.

**It exists only if** at least two documents cite it (a link or its name in the text) and it does not explain itself. Otherwise the word is explained in the text that uses it. An actor that appears in two or more journeys is also a term.

## Where it lives

- Used in one context only: `Business contexts/<Context>/Glossary/<Term>.md`.
- Used in more than one context: moves up to `Glossary/<Term>.md`, at the root.
- Same word with different meanings: each context has its own file.
- Term without a file yet: listed under "To define" in the glossary's `index.md`.

## Sections

- `# Definition`: one sentence that says what the term is.
- When there are variations: one `##` per group, with one sentence explaining the group, and each variation in a Name/Description block. See `style.md`.
- `# Example`: one sentence that explains how to read the diagrams and one `##` per scenario.

## Does not contain

- Rules, tables, "Avoid".
- Links to who uses the term (see the backlinks). A variation may point to the document it names.
