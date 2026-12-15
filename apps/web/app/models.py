"""Data classes for MCbN XP Tracker entities."""

from dataclasses import dataclass, field
from .shared_contract import load_json


@dataclass
class Character:
    character_name: str
    player_discord: str = ''          # Numeric Discord user ID
    player_discord_name: str = ''     # Human-readable Discord display name
    clan: str = ''
    age_category: str = ''  # Fledgling, Neonate, Ancilla, Elder, Mortal
    sect: str = ''           # Camarilla, Anarch, Hecata, Autarkis
    active: bool = True
    status: str = 'active'  # active | deceased | retired
    creation_xp: int = 0    # Audit baseline XP
    enemy: str = ''
    date_added: str = ''
    notes: str = ''
    ticket_channel_id: str | None = None
    consent_level: str = ''  # PvP consent: one of CONSENT_LEVELS values, '' = not recorded
    # Background/flaw write-ups from character creation (#494); see DbCharacter.
    background_stories: list = field(default_factory=list)

    # Computed fields (not stored in Roster sheet)
    earned_xp: int = 0
    approved_spends: int = 0
    available_xp: int = 0
    last_submission: str = ''


@dataclass
class PlayPeriod:
    period_label: str         # e.g., "Night 53 - 1/27 - 2/8"
    night_number: int = 0
    start_date: str = ''
    end_date: str = ''
    session_number: int = 0
    submissions_open: bool = True
    active: bool = True


@dataclass
class XPClaim:
    row_index: int = 0       # Row number in the sheet (for updates)
    timestamp: str = ''
    character_name: str = ''
    play_period: str = ''

    # Six XP categories - each has a checkbox and link
    posted_once: bool = False
    posted_once_link: str = ''
    hunting_awakening: bool = False
    hunting_awakening_link: str = ''
    scene_with_another: bool = False
    scene_with_another_link: str = ''
    conflict: bool = False
    conflict_link: str = ''
    combat: bool = False
    combat_link: str = ''
    unmitigated_stain: bool = False
    unmitigated_stain_link: str = ''
    wildcard: bool = False
    wildcard_link: str = ''
    wildcard_reason: str = ''
    wildcard_amount: int = 0

    xp_claimed: int = 0
    status: str = 'Pending'  # Pending, Approved, Denied, DUPLICATE
    approved_xp: int = 0
    reviewed_by: str = ''
    review_date: str = ''
    st_notes: str = ''

    @property
    def categories(self) -> list[dict]:
        """Return a list of category dicts for template rendering."""
        return [
            {
                'name': 'Posted at least once',
                'claimed': self.posted_once,
                'link': self.posted_once_link,
            },
            {
                'name': 'Hunting / Awakening scene or Daytime post',
                'claimed': self.hunting_awakening,
                'link': self.hunting_awakening_link,
            },
            {
                'name': 'Scene with another character',
                'claimed': self.scene_with_another,
                'link': self.scene_with_another_link,
            },
            {
                'name': 'Conflict with another character',
                'claimed': self.conflict,
                'link': self.conflict_link,
            },
            {
                'name': 'Combat with another character',
                'claimed': self.combat,
                'link': self.combat_link,
            },
            {
                'name': 'Unmitigated stain',
                'claimed': self.unmitigated_stain,
                'link': self.unmitigated_stain_link,
            },
            {
                'name': f'Wildcard ({self.wildcard_amount} XP): {self.wildcard_reason}' if self.wildcard_reason else f'Wildcard ({self.wildcard_amount} XP)',
                'claimed': self.wildcard,
                'link': self.wildcard_link,
            },
        ]


@dataclass
class SpendRequest:
    row_index: int = 0
    timestamp: str = ''
    character_name: str = ''
    spend_category: str = ''   # Attribute, Skill, Discipline, etc.
    trait_name: str = ''       # e.g., "Strength", "Dominate"
    power_name: str = ''       # specific power/ritual name (discipline spends only)
    current_dots: int = 0
    new_dots: int = 0
    xp_cost: int = 0          # Player-submitted cost
    is_in_clan: bool = False
    justification: str = ''
    status: str = 'Pending'
    verified_cost: int = 0     # Staff-verified cost
    reviewed_by: str = ''
    review_date: str = ''
    st_notes: str = ''
    depends_on: int = 0        # ID of spend that must be approved first (0 = none)
    coterie_id: int = 0        # Coterie this spend is donated toward (0 = none)
    coterie_name: str = ''     # Name of the coterie (denormalized for display)
    # Orphaned donated background this spend buys, if any (0 = none). Set when a
    # member buys a background whose donor left play; the transfer happens on
    # approval.
    purchased_background_id: int = 0


@dataclass
class LedgerEntry:
    """A single line in a character's XP ledger — award or spend."""
    row_index: int = 0
    character_name: str = ''
    date: str = ''            # e.g., "2025-01-27"
    awarded: int = 0          # XP earned (positive only)
    spent: int = 0            # XP spent (positive only)
    reason: str = ''
    entered_by: str = ''      # Staff who entered it
    timestamp: str = ''       # When it was entered (auto)


@dataclass
class AuditEntry:
    timestamp: str = ''
    staff_user: str = ''
    action_type: str = ''
    target_character: str = ''
    details: str = ''


# Constants for dropdown options
CLANS = [
    'Brujah', 'Gangrel', 'Hecata', 'Lasombra', 'Malkavian',
    'Nosferatu', 'Ravnos', 'Salubri', 'Toreador', 'Tremere',
    'Tzimisce', 'Ventrue', 'Banu Haqim', 'The Ministry',
    'Thin-Blood', 'Caitiff',
    'Mortal', 'Ghoul',
]

# 'Ghoul' is a real category the rest of the system already assumed: the
# character creator offers it, packages/rules/cc_xp.json gives it a 0 XP
# budget, and player.py had to union it in by hand to stop ghoul sheets
# falling back to 'ancilla'. It was missing here only because the roster list
# predates the creator.
AGE_CATEGORIES = ['Fledgling', 'Neonate', 'Ancilla', 'Elder', 'Mortal', 'Ghoul']

SECTS = ['Camarilla', 'Anarch', 'Hecata', 'Autarkis', 'NA']

# PvP consent levels (house rule "Consent and Table Standards"). Shared with the
# bot's /lasombra approve and edit wizards through packages/api-contract.
# "No Consent Required" is the baseline every character is under, not a level a
# character can hold; only the levels below are stored.
_CONSENT_CONTRACT = load_json('packages/api-contract/consent_levels.json')
CONSENT_BASELINE = _CONSENT_CONTRACT['baseline']
CONSENT_LEVEL_DETAILS = _CONSENT_CONTRACT['levels']
CONSENT_LEVELS = [level['value'] for level in CONSENT_LEVEL_DETAILS]
CONSENT_LEVEL_DESCRIPTIONS = {level['value']: level['description'] for level in CONSENT_LEVEL_DETAILS}

SPEND_CATEGORIES = load_json('packages/api-contract/spend_categories.json')
