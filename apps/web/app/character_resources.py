"""Server-owned play resources. No Sheets mirror for transient play state/receipts."""
import json
import secrets
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.db import (db, CharacterDraft, CharacterResources,
                    CharacterResourceOperation, DbAuditLog, DiscordDisplayName)


class ResourceError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def integer(value, label, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ResourceError(f'{label} must be an integer from 0 to {maximum}')
    return value


def sheet_for(character_id):
    draft = CharacterDraft.query.filter_by(roster_character_id=character_id, status='approved').first()
    try:
        data = json.loads(draft.character_data) if draft else None
        if not isinstance(data, dict):
            raise ValueError()
        integer(data.get('humanity'), 'Humanity', 10)
        integer(data.get('willpower'), 'Willpower total', 20)
    except (ValueError, TypeError):
        raise ResourceError('An approved sheet with Humanity and Willpower is required', 409) from None
    return draft, data


def state(character_id):
    _, data = sheet_for(character_id)
    row = db.session.get(CharacterResources, character_id)
    return dict(initialized=row is not None, revision=row.revision if row else 0,
                hunger=row.hunger if row else None,
                superficial=row.superficial if row else None,
                aggravated=row.aggravated if row else None,
                stains=row.stains if row else None,
                humanity=data['humanity'], willpower=data['willpower'])


def operate(char, actor, payload, source, *, allow_humanity_edit=False, actor_name=None):
    """Caller authenticates actor. Commit state, receipt and audit together."""
    key = payload.get('operationId')
    if not isinstance(key, str) or not 1 <= len(key) <= 100:
        raise ResourceError('operationId is required (maximum 100 characters)')
    reason = payload.get('reason', '')
    if not isinstance(reason, str) or len(reason) > 500:
        raise ResourceError('Reason must be text of at most 500 characters')
    fingerprint = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    prior = db.session.get(CharacterResourceOperation, key)
    if prior:
        if prior.actor != actor or prior.character_id != char.id or prior.fingerprint != fingerprint:
            raise ResourceError('Operation key already used for another request', 409)
        return json.loads(prior.result)
    before = state(char.id)
    revision = integer(payload.get('revision'), 'revision', 2**31 - 1)
    if revision != before['revision']:
        raise ResourceError('Resources changed; reload and try again', 409)
    kind = payload.get('kind')
    if not before['initialized'] and kind != 'edit':
        raise ResourceError('Open your sheet on the website, choose Current resources, and save them once. To roll without saving, leave character blank. Character rolls use saved Hunger, not the typed hunger option.', 409)
    cached_actor = db.session.get(DiscordDisplayName, actor)
    display_name = actor_name or (cached_actor.display_name if cached_actor else '')
    if not display_name and str(char.player_discord or '') == actor:
        display_name = char.player_discord_name
    audit_actor = ('staff:' if allow_humanity_edit else 'player:') + (display_name or actor)
    after = dict(before)
    outcome = {}
    draft, data = sheet_for(char.id)
    loaded = draft.character_data
    if kind == 'edit':
        previous_humanity = integer(payload.get('previousHumanity'), 'previousHumanity', 10)
        if previous_humanity != data['humanity']:
            raise ResourceError('Humanity changed; reload and try again', 409)
        for field, maximum in [('hunger', 5), ('superficial', data['willpower']),
                               ('aggravated', data['willpower']), ('stains', 10)]:
            after[field] = integer(payload.get(field), field, maximum)
        after['humanity'] = integer(payload.get('humanity'), 'humanity', 10)
        if after['humanity'] != before['humanity'] and not allow_humanity_edit:
            raise ResourceError('Humanity is read-only for players; buy increases with XP or ask staff for a correction', 403)
        if after['superficial'] + after['aggravated'] > data['willpower']:
            raise ResourceError('Willpower damage exceeds the track')
    elif kind == 'rouse':
        if after['hunger'] >= 5:
            raise ResourceError('Cannot Rouse at Hunger 5')
        reroll = payload.get('reroll', False)
        if type(reroll) is not bool:
            raise ResourceError('reroll must be a boolean')
        dice = [secrets.randbelow(10) + 1 for _ in range(2 if reroll else 1)]
        passed = max(dice) >= 6
        after['hunger'] += int(not passed)
        outcome = dict(dice=dice, passed=passed)
    elif kind == 'roll':
        pool = integer(payload.get('pool'), 'pool', 30)
        if pool < 1:
            raise ResourceError('Pool must be positive')
        difficulty = payload.get('difficulty')
        if difficulty is not None:
            integer(difficulty, 'difficulty', 15)
            if difficulty < 1:
                raise ResourceError('Difficulty must be positive')
        bp = integer(data.get('bloodPotency'), 'Blood Potency', 10) if payload.get('surge') else None
        if bp is not None:
            pool += 1 if bp == 0 else min(6, (bp+1)//2+1)
        if payload.get('specialty'):
            pool += 1
        if payload.get('rouse') not in (None, 'standard', 'reroll'):
            raise ResourceError('Unknown Rouse mode')
        if payload.get('surge') or payload.get('rouse'):
            if after['hunger'] >= 5:
                raise ResourceError('Cannot Rouse at Hunger 5')
        if payload.get('surge') and payload.get('rouse') and after['hunger'] >= 4:
            raise ResourceError('At this Hunger, make the two Rouse checks separately')
        count = min(pool, after['hunger'])
        outcome = dict(blackDice=[secrets.randbelow(10)+1 for _ in range(pool-count)],
                       hungerDice=[secrets.randbelow(10)+1 for _ in range(count)],
                       pool=pool, difficulty=difficulty, rerolled=None, bloodPotency=bp)
        if payload.get('surge'):
            die = secrets.randbelow(10)+1
            outcome['surge'] = dict(die=die, passed=die >= 6)
            after['hunger'] = min(5, after['hunger'] + int(die < 6))
        if payload.get('rouse'):
            if after['hunger'] >= 5:
                raise ResourceError('Cannot make another Rouse check at Hunger 5')
            dice = [secrets.randbelow(10)+1 for _ in range(2 if payload['rouse'] == 'reroll' else 1)]
            passed = max(dice) >= 6
            outcome['rouse'] = dict(dice=dice, passed=passed)
            after['hunger'] += int(not passed)
    elif kind == 'reroll':
        parent_id = payload.get('rollId')
        parent = db.session.get(CharacterResourceOperation, parent_id) if isinstance(parent_id, str) else None
        if not parent or parent.actor != actor or parent.character_id != char.id:
            raise ResourceError('Roll not found', 404)
        original = json.loads(parent.result)['outcome']
        if json.loads(parent.fingerprint).get('kind') != 'roll':
            raise ResourceError('Only an original pool roll may be rerolled')
        # A deterministic key for each parent prevents a second charge even with
        # another request key. The parent receipt itself remains immutable.
        if key != f'{parent_id}:reroll':
            raise ResourceError('Reroll operationId must be rollId followed by :reroll')
        indices = payload.get('indices')
        black = list(original['blackDice'])
        if (not isinstance(indices, list) or not 1 <= len(indices) <= 3
                or any(type(i) is not int or i < 0 or i >= len(black) for i in indices)
                or len(set(indices)) != len(indices)):
            raise ResourceError('Select one to three distinct regular dice')
        if after['superficial'] + after['aggravated'] >= data['willpower']:
            raise ResourceError('No Willpower available')
        changes = []
        for i in sorted(indices):
            die = secrets.randbelow(10)+1
            changes.append(f'{black[i]}→{die}')
            black[i] = die
        after['superficial'] += 1
        outcome = dict(original, blackDice=black, rerolled=changes)
    elif kind == 'remorse':
        if not after['stains']:
            raise ResourceError('No Stains are marked')
        dice = [secrets.randbelow(10) + 1 for _ in range(max(1, 10-after['humanity']-after['stains']))]
        passed = any(d >= 6 for d in dice)
        after['humanity'] = max(0, after['humanity'] - int(not passed))
        after['stains'] = 0
        outcome = dict(dice=dice, passed=passed)
    else:
        raise ResourceError('Unknown resource operation')
    try:
        # The sheet CAS also detects rated-trait changes racing this operation.
        data['humanity'] = after['humanity']
        changed = db.session.execute(update(CharacterDraft).where(
            CharacterDraft.id == draft.id, CharacterDraft.character_data == loaded,
            CharacterDraft.status == 'approved').values(
                character_data=json.dumps(data), updated_at=datetime.now(timezone.utc)),
            execution_options={'synchronize_session': False}).rowcount
        if changed != 1:
            raise ResourceError('Sheet changed; reload and try again', 409)
        values = {k: after[k] for k in ('hunger', 'superficial', 'aggravated', 'stains')}
        values['revision'] = revision + 1
        if revision == 0:
            db.session.add(CharacterResources(character_id=char.id, **values))
        else:
            changed = db.session.execute(update(CharacterResources).where(
                CharacterResources.character_id == char.id,
                CharacterResources.revision == revision).values(**values),
                execution_options={'synchronize_session': False}).rowcount
            if changed != 1:
                raise ResourceError('Resources changed; reload and try again', 409)
        after.update(initialized=True, revision=revision+1)
        result = dict(resources=after, outcome=outcome)
        db.session.add(CharacterResourceOperation(operation_id=key, character_id=char.id,
                       actor=actor, fingerprint=fingerprint, result=json.dumps(result)))
        db.session.add(DbAuditLog(timestamp=datetime.now(timezone.utc).isoformat(),
            staff_user=audit_actor, action_type='character_resources', target_character=char.character_name,
            details=json.dumps(dict(source=source, actorId=actor, kind=kind, reason=reason, operationId=key, before=before, after=after))))
        if before['humanity'] != after['humanity']:
            db.session.add(DbAuditLog(timestamp=datetime.now(timezone.utc).strftime('%Y%m%d %H:%M:%S'),
                staff_user=audit_actor, action_type='character_humanity_changed', target_character=char.character_name,
                details=f"Humanity changed from {before['humanity']} to {after['humanity']} ({kind}; {source})"))
        db.session.commit()
        return result
    except IntegrityError:
        db.session.rollback()
        raise ResourceError('Concurrent operation; retry with the same operation key', 409) from None
    except Exception:
        db.session.rollback()
        raise
