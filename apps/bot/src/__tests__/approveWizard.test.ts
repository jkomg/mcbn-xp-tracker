import { describe, expect, it, vi } from 'vitest';

// approveWizard.ts imports config.ts, which validates process.env at load.
vi.mock('../config', () => ({ config: {} }));

import {
  APPROVE_CLAN_SELECT_ID,
  APPROVE_CONSENT_SELECT_ID,
  APPROVE_SECT_SELECT_ID,
  APPROVE_TYPE_SELECT_ID,
  applyApproveSelection,
  isApproveReady,
  isApproveWizardStringSelect,
  resolveApprovalRoles,
} from '../approveWizard';
import {
  CHARACTER_TYPES,
  CONSENT_LEVELS,
  KINDRED_CLANS,
  approvalRoleNames,
  cubbyCategoryForAge,
} from '../characterOnboarding';
import { CUBBY_CATEGORY_NAMES } from '../services/cubbyChannels';

type Selection = { type: string | null; sect: string | null; clan: string | null; consentLevel: string | null };

function blank(): Selection {
  return { type: null, sect: null, clan: null, consentLevel: null };
}

describe('approvalRoleNames', () => {
  it('grants type, sect and clan roles', () => {
    expect(approvalRoleNames({ type: 'neonate', sect: 'Camarilla', clan: 'Brujah' })).toEqual([
      'Kindred',
      'Camarilla',
      'Brujah',
    ]);
  });

  it('maps Hecata to Family once, and Ministry and Caitiff to their server names', () => {
    expect(approvalRoleNames({ type: 'ancilla', sect: 'Hecata', clan: 'Hecata' })).toEqual(['Kindred', 'Family']);
    expect(approvalRoleNames({ type: 'fledgling', sect: 'Anarch', clan: 'The Ministry' })).toEqual([
      'Kindred',
      'Anarch',
      'Ministry',
    ]);
    expect(approvalRoleNames({ type: 'neonate', sect: 'Autarkis', clan: 'Caitiff' })).toEqual([
      'Kindred',
      'Autarkis',
      'Clanless',
    ]);
  });

  it('gives mortals and ghouls their type role and no clan role; NA gives no sect role', () => {
    expect(approvalRoleNames({ type: 'mortal', sect: 'NA', clan: 'Mortal' })).toEqual(['Mortals']);
    expect(approvalRoleNames({ type: 'ghoul', sect: 'Camarilla', clan: 'Ghoul' })).toEqual(['Ghouls', 'Camarilla']);
  });

  it('has a role for every Kindred clan offered', () => {
    for (const clan of KINDRED_CLANS) {
      expect(approvalRoleNames({ type: null, sect: null, clan })).toHaveLength(1);
    }
  });
});

describe('character types', () => {
  it('route every type to an existing cubby category', () => {
    for (const t of CHARACTER_TYPES) {
      expect(CUBBY_CATEGORY_NAMES).toContain(t.cubbyCategory);
    }
    expect(cubbyCategoryForAge('Ghoul')).toBe('mortal character cubbies');
    expect(cubbyCategoryForAge('Neonate')).toBe('neonate character cubbies');
    expect(cubbyCategoryForAge('Elder')).toBeNull();
  });
});

describe('applyApproveSelection', () => {
  it('fixes the clan for mortals and ghouls and ignores clan picks for them', () => {
    const s = blank();
    applyApproveSelection(s, APPROVE_TYPE_SELECT_ID, 'ghoul');
    expect(s.clan).toBe('Ghoul');
    applyApproveSelection(s, APPROVE_CLAN_SELECT_ID, 'Brujah');
    expect(s.clan).toBe('Ghoul');
  });

  it('clears a forced clan when switching to Kindred but keeps a real clan pick', () => {
    const s = blank();
    applyApproveSelection(s, APPROVE_TYPE_SELECT_ID, 'mortal');
    applyApproveSelection(s, APPROVE_TYPE_SELECT_ID, 'neonate');
    expect(s.clan).toBeNull();
    applyApproveSelection(s, APPROVE_CLAN_SELECT_ID, 'Toreador');
    applyApproveSelection(s, APPROVE_TYPE_SELECT_ID, 'ancilla');
    expect(s.clan).toBe('Toreador');
  });

  it('requires type, sect, clan and a known consent level', () => {
    const s = blank();
    applyApproveSelection(s, APPROVE_TYPE_SELECT_ID, 'fledgling');
    applyApproveSelection(s, APPROVE_SECT_SELECT_ID, 'Anarch');
    applyApproveSelection(s, APPROVE_CLAN_SELECT_ID, 'Gangrel');
    expect(isApproveReady(s)).toBe(false);
    applyApproveSelection(s, APPROVE_CONSENT_SELECT_ID, 'Level 9');
    expect(s.consentLevel).toBeNull();
    applyApproveSelection(s, APPROVE_CONSENT_SELECT_ID, 'No Consent Required');
    expect(s.consentLevel).toBeNull();
    applyApproveSelection(s, APPROVE_CONSENT_SELECT_ID, 'Level 2');
    expect(s.consentLevel).toBe('Level 2');
    expect(isApproveReady(s)).toBe(true);
  });

  it('routes the consent menu and no longer the free-form roles menu', () => {
    expect(isApproveWizardStringSelect(APPROVE_CONSENT_SELECT_ID)).toBe(true);
    expect(isApproveWizardStringSelect('approve:roles:select')).toBe(false);
  });
});

describe('resolveApprovalRoles', () => {
  it('splits roles into found and missing by case-insensitive name', () => {
    const guildRoles = new Map([
      ['kindred', { id: '1', name: 'Kindred' }],
      ['camarilla', { id: '2', name: 'Camarilla' }],
    ]);
    expect(resolveApprovalRoles({ type: 'neonate', sect: 'Camarilla', clan: 'Tremere', guildRoles })).toEqual({
      found: [
        { id: '1', name: 'Kindred' },
        { id: '2', name: 'Camarilla' },
      ],
      missing: ['Tremere'],
    });
  });
});

describe('consent levels contract', () => {
  it('offers only Level 1 and Level 2, with Discord-sized short descriptions', () => {
    expect(CONSENT_LEVELS.map((c) => c.value)).toEqual(['Level 1', 'Level 2']);
    for (const c of CONSENT_LEVELS) {
      expect(c.short.length).toBeLessThanOrEqual(100);
      expect(c.description.length).toBeGreaterThan(0);
    }
  });
});
