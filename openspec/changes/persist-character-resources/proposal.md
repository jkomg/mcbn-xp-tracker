## Why

Issue #636 is required for go-live. On 1 January 2027 the owner explicitly
overruled its after-go-live deferral and approved players editing their own
current resources, staff corrections, and an audit entry for every change.
The shipped Discord roller reports results without persisting resources.

## What Changes

- Share current Hunger, Willpower damage, Humanity and Stains between the web
  character sheet and Discord through the web app.
- Bind resource-changing rolls to an owned roster character. Apply Rouse,
  Willpower reroll and Remorse effects once, with an audit trail.
- Provide player resource editing and staff corrections through the same service.
- Specify Blood Potency Rouse eligibility before automating it; it remains part
  of #636 and is not silently deferred by this proposal.

## Capabilities

### New Capabilities

- `character-resources`: authorized resource reads, edits and roll effects.

### Modified Capabilities

None: this introduces a new spec delta rather than modifying a main spec.

## Impact

Web persistence, API, player/staff controls; bot command adapters and commands;
character sheet integration; regression tests, API docs and release notes.
The owner approved the additive two-table migration approach and implementation.
No packages edits, live Discord changes, deploys or combat work are authorized
by this proposal. Existing unrelated working-tree edits must be preserved.
