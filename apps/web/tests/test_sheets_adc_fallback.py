"""SheetsClient credential selection (#492).

The explicit service-account JSON or file still wins. With neither configured
(or the file absent) it falls back to application default credentials, like
`gcs.py` and `cloud_spend.py`, so the Cloud Run service's attached service
account can replace an exported key. Everything is mocked: no Google call, no
credential file is read.
"""

from unittest.mock import MagicMock, patch

import pytest

from app.sheets import SCOPES, SheetsClient


def _build(tmp_path=None, **kwargs):
    """Construct a SheetsClient with every Google touchpoint mocked."""
    with patch('app.sheets.gspread.authorize') as authorize, \
         patch('app.sheets.Credentials') as sa_credentials, \
         patch('app.sheets.google.auth.default') as adc:
        adc_creds = MagicMock(name='adc-creds')
        adc.return_value = (adc_creds, 'some-project')
        authorize.return_value = MagicMock()
        SheetsClient(spreadsheet_id='sheet', **kwargs)
    return authorize, sa_credentials, adc, adc_creds


def test_falls_back_to_adc_when_no_json_and_no_file_configured():
    authorize, sa_credentials, adc, adc_creds = _build(credentials_file='')

    adc.assert_called_once_with(scopes=SCOPES)
    authorize.assert_called_once_with(adc_creds)
    sa_credentials.from_service_account_info.assert_not_called()
    sa_credentials.from_service_account_file.assert_not_called()


def test_falls_back_to_adc_when_the_configured_file_does_not_exist(tmp_path):
    missing = str(tmp_path / 'credentials' / 'service-account.json')
    authorize, sa_credentials, adc, adc_creds = _build(credentials_file=missing)

    adc.assert_called_once_with(scopes=SCOPES)
    authorize.assert_called_once_with(adc_creds)
    sa_credentials.from_service_account_file.assert_not_called()


def test_explicit_json_wins_over_adc():
    authorize, sa_credentials, adc, _ = _build(
        credentials_file='', credentials_json='{"type": "service_account"}',
    )

    sa_credentials.from_service_account_info.assert_called_once_with(
        {'type': 'service_account'}, scopes=SCOPES,
    )
    authorize.assert_called_once_with(sa_credentials.from_service_account_info.return_value)
    adc.assert_not_called()
    sa_credentials.from_service_account_file.assert_not_called()


def test_explicit_json_wins_even_when_a_file_also_exists(tmp_path):
    key = tmp_path / 'sa.json'
    key.write_text('{}')
    authorize, sa_credentials, adc, _ = _build(
        credentials_file=str(key), credentials_json='{"type": "service_account"}',
    )

    sa_credentials.from_service_account_info.assert_called_once()
    sa_credentials.from_service_account_file.assert_not_called()
    adc.assert_not_called()


def test_existing_service_account_file_wins_over_adc(tmp_path):
    key = tmp_path / 'sa.json'
    key.write_text('{}')
    authorize, sa_credentials, adc, _ = _build(credentials_file=str(key))

    sa_credentials.from_service_account_file.assert_called_once_with(str(key), scopes=SCOPES)
    authorize.assert_called_once_with(sa_credentials.from_service_account_file.return_value)
    adc.assert_not_called()


def test_a_broken_configured_file_still_raises_instead_of_using_adc(tmp_path):
    """An explicit key that is present but unusable is a misconfiguration, not a
    reason to quietly authenticate as something else."""
    key = tmp_path / 'sa.json'
    key.write_text('not json')
    with patch('app.sheets.gspread.authorize'), \
         patch('app.sheets.Credentials') as sa_credentials, \
         patch('app.sheets.google.auth.default') as adc:
        sa_credentials.from_service_account_file.side_effect = ValueError('bad key')
        with pytest.raises(ValueError):
            SheetsClient(credentials_file=str(key), spreadsheet_id='sheet')
    adc.assert_not_called()
