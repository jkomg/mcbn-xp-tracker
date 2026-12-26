# API Contract Package

Shared cross-app contract artifacts used by both `apps/web` and `apps/bot`.

## Files

- `spend_categories.json`: canonical XP spend category list.
  `Ingrained Discipline power` (#530) is offered only to a character
  holding that flaw, in its chosen Discipline; the web app refuses it otherwise.
- `consent_levels.json`: PvP consent. `levels` are what staff can record (Level 1,
  Level 2: stored roster `value`, a Discord-sized `short` line, the full house-rule
  `description`); `baseline` is "No Consent Required", which applies to everyone and
  is never stored. Used by `/lasombra approve`, `/lasombra edit` and the staff
  character page.

## Usage

- Web: loaded via `apps/web/app/shared_contract.py`
- Bot: loaded via `apps/bot/src/sharedContract.ts`
