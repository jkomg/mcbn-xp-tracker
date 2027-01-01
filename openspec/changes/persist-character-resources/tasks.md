## 1. Approval and review gates

- [x] 1.1 Resolve first-use setup and preserve existing sheet Willpower and
      Hunger-cap behavior; record Blood Potency automation as awaiting a ruling.
- [x] 1.2 Obtain approval for the proposed two-table additive migration: owner
      instructed implementation after the approach was presented.
- [x] 1.3 Self-review the instruction contract at the owner's explicit request
      (Claude unavailable); create an isolated host worktree from origin/main.

## 2. Web authority

- [x] 2.1 Inventory all approved-sheet writers and resource representations;
      resolve Humanity concurrency and sheet replacement behavior.
- [x] 2.2 Implement guarded models/migration, revision checks, durable operation
      results and atomic audit entries. Verify both migration boot orders.
- [x] 2.3 Add authorized read/edit/roll API entry points and player/staff forms;
      enforce ownership, staff status, CSRF/scopes/replay/rate-limit conventions.
- [x] 2.4 Confirm the sheet mirror integration and document database-only fields.
- [x] 2.5 Test through real routes: ownership failures, initialization, stale edits,
      repeated operations, conflicting operation keys, exhausted resources,
      failed deliveries, rename, sheet replacement and simulated sheet-CAS
      conflicts; re-run the existing XP atomic-approval suites.
      Demonstrate each new regression fails without its fix.

## 3. Consumers

- [x] 3.1 Bind bot resource operations to verified roster identities and remove
      manual values from the authoritative resource-changing path.
- [x] 3.2 Connect roll, Rouse, Willpower reroll and Remorse to persisted outcomes;
      test command entry points and timeout/retry behavior.
- [x] 3.3 Connect the web character sheet to the composed resource view and edits;
      cover both web and Discord observing each other's updates.
- [ ] 3.4 Implement the owner-confirmed Blood Potency reroll rule and test its
      purpose/Discipline-level boundaries. Do not treat storage alone as #636 done.

## 4. Release evidence

- [x] 4.1 Run the exact web coverage, ruff and compileall gates in AGENTS.md,
      bot `npm run check`, and all character-app gates if that app changes.
- [x] 4.2 Update API/user documentation, CHANGELOG and stale after-go-live wording.
- [ ] 4.3 Independent code/process reviews remain pending; the owner requested
      coordinator self-review because Claude is unavailable. Freeze source; resolve findings
      within the two-round bound and retain evidence in .paddock/runs.
- [ ] 4.4 Rebase before pushing; verify CI. Arrange approved dev-guild testing and
      ordered web/bot rollout. Report checks, reviews, CI and deployment separately.
