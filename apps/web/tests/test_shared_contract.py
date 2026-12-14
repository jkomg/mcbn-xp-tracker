from app.models import CONSENT_BASELINE, CONSENT_LEVEL_DETAILS, SPEND_CATEGORIES
from app.xp_rules import XP_COSTS


def test_spend_categories_match_rule_keys():
    assert set(SPEND_CATEGORIES) == set(XP_COSTS.keys())


def test_consent_levels_have_unique_values_and_discord_sized_summaries():
    values = [level['value'] for level in CONSENT_LEVEL_DETAILS]
    assert len(values) == len(set(values)) > 0
    for level in CONSENT_LEVEL_DETAILS:
        assert level['description']
        # Discord select-option descriptions are capped at 100 characters.
        assert 0 < len(level['short']) <= 100
        # The roster column is String(40).
        assert len(level['value']) <= 40
    assert CONSENT_BASELINE['value'] not in values
