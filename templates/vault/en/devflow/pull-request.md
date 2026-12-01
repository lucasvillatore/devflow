# Pull request format

Used by `open-pr`. Edit freely: the skill follows this file.

- Language: English. Section titles, labels and the PR text follow this language.
- Reference: the example at the end of this file

## Title

`<type>(<KEY>): <what changes, lowercase>`, with a conventional commit type (`feat`, `fix`, `refactor`, `test`, `chore`). E.g. `feat(ABC-123): free shipping by region at checkout`.

## Body

```markdown
[<KEY>](<Issue link>): <1 to 3 sentences: the problem and what this PR changes, in domain language>

## Summary

<smallest visual that makes the point, with the short text it supports>

## <extra sections, only when there are any>

## Evidence

- **Before:** <output/test/behavior before>
  **After:** <output/test/behavior after>

<test output and other evidence>

## Merge Danger

**Door:** <one-way or two-way>

<how to roll back, if two-way>

**Blast Radius:** <one word>

- <consequence of the merge, one bullet each>
```

### Summary

Pick the **smallest view** that shows the change; one or two are enough:

- file tree in `diff` (`+`/`-`) for new or changed structure, with a short note per file;
- pseudocode or call tree, in `diff` when the flow already existed;
- a `text` block with the shape of new documents or tables;
- a table when there are cases to compare.

### Extra sections

Include when the branch has them: **manual load/configuration** (what was written, where, whether it is already in staging, scripts outside the repo), **staging tests** (table `ID | Scenario | Expected | Before | After | ✅`). Leave the section out otherwise.

### Evidence

Prefer executed evidence: a test that failed and now passes, command output, a staging table. List new tests by the behavior they cover.

### Merge Danger

- **Door:** two-way when it can be reverted without loss (revert, flag, config); one-way when there is a destructive or hard-to-undo action (deleted data, irreversible migration).
- **Blast Radius:** the affected area in one word. In the bullets: mandatory steps before deploy, behavior changes for consumers, effects in production.

## Example

A complete PR in this format, with made-up data.

**Title:** `feat(ABC-123): free shipping by region at checkout`

**Body:**

````markdown
[ABC-123](https://example.atlassian.net/browse/ABC-123): checkout charged shipping on every order, even in regions with a campaign. This PR applies free shipping when the postal code is in a region with an active campaign.

## Summary

```diff
  src/shipping/
+   free-shipping-region.ts      rule: postal code inside a region with an active campaign
~   shipping-calculator.ts       checks the rule before computing shipping
+   free-shipping-region.spec.ts postal codes inside, outside and on the edge of the region
```

| Postal code | Region in campaign | Shipping before | Shipping after |
| :-- | :-- | :-- | :-- |
| 80000-000 | yes | $39.90 | $0.00 |
| 01000-000 | no | $29.90 | $29.90 |

## Evidence

- **Before:** an order to 80000-000 computed $39.90 of shipping.
  **After:** the same order computes $0.00.

```text
free-shipping-region.spec.ts
  ✓ postal code inside a region with an active campaign
  ✓ postal code outside the region
  ✓ an expired campaign gives no free shipping
```

## Merge Danger

**Door:** two-way

Revert the PR; the rule only reads the campaign table and writes nothing.

**Blast Radius:** checkout

- Orders from regions in campaign get zero shipping as soon as the deploy goes out.
````

