"""SheetsClient credential selection (#492).

The explicit service-account JSON or file still wins. With neither configured
(or the file absent) it falls back to application default credentials, like
`gcs.py` and `cloud_spend.py`, so the Cloud Run service's attached service
account can replace an exported key. Everything is mocked: no Google call, no
credential file is read.
"""

import os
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


# --- Only a genuinely missing key file selects ADC (repair round 1) ---------
#
# os.path.exists() is False for a file that is present but cannot be reached
# (unreadable parent directory, a path component that is a regular file), which
# would quietly authenticate as the attached service account instead of failing.
# These use the real loader (only gspread and ADC are mocked) so what is asserted
# is what an operator would see.

_running_as_root = hasattr(os, 'geteuid') and os.geteuid() == 0


def _build_real_loader(credentials_file):
    with patch('app.sheets.gspread.authorize') as authorize, \
         patch('app.sheets.google.auth.default') as adc:
        adc.return_value = (MagicMock(name='adc-creds'), 'some-project')
        with pytest.raises(Exception) as excinfo:
            SheetsClient(credentials_file=credentials_file, spreadsheet_id='sheet')
    adc.assert_not_called()
    authorize.assert_not_called()
    return excinfo.value


def test_a_path_component_that_is_a_regular_file_raises_not_adc(tmp_path):
    blocker = tmp_path / 'credentials'
    blocker.write_text('i am a file, not a directory')
    error = _build_real_loader(str(blocker / 'service-account.json'))
    assert isinstance(error, NotADirectoryError)


def test_a_directory_in_place_of_the_key_file_raises_not_adc(tmp_path):
    error = _build_real_loader(str(tmp_path))
    assert isinstance(error, IsADirectoryError)


@pytest.mark.skipif(_running_as_root, reason='root ignores file modes')
def test_an_unreadable_key_file_raises_not_adc(tmp_path):
    key = tmp_path / 'sa.json'
    key.write_text('{}')
    key.chmod(0)
    try:
        error = _build_real_loader(str(key))
    finally:
        key.chmod(0o600)
    assert isinstance(error, PermissionError)


@pytest.mark.skipif(_running_as_root, reason='root ignores directory modes')
def test_an_untraversable_parent_directory_raises_not_adc(tmp_path):
    parent = tmp_path / 'credentials'
    parent.mkdir()
    (parent / 'sa.json').write_text('{}')
    parent.chmod(0)
    try:
        error = _build_real_loader(str(parent / 'sa.json'))
    finally:
        parent.chmod(0o700)
    assert isinstance(error, PermissionError)


def test_a_permission_error_reaching_the_key_file_raises_not_adc():
    """Mocked variant of the two chmod tests above, for runs as root."""
    with patch('app.sheets.os.stat', side_effect=PermissionError('denied')), \
         patch('app.sheets.gspread.authorize'), \
         patch('app.sheets.Credentials'), \
         patch('app.sheets.google.auth.default') as adc:
        with pytest.raises(PermissionError):
            SheetsClient(credentials_file='/some/dir/sa.json', spreadsheet_id='sheet')
    adc.assert_not_called()


def test_empty_json_still_allows_the_adc_fallback():
    authorize, sa_credentials, adc, adc_creds = _build(credentials_file='', credentials_json='')
    adc.assert_called_once_with(scopes=SCOPES)
    authorize.assert_called_once_with(adc_creds)


def test_missing_adc_raises_default_credentials_error():
    import google.auth.exceptions as auth_exceptions

    with patch('app.sheets.gspread.authorize'), \
         patch('app.sheets.google.auth.default',
               side_effect=auth_exceptions.DefaultCredentialsError('no ADC')):
        with pytest.raises(auth_exceptions.DefaultCredentialsError):
            SheetsClient(credentials_file='', spreadsheet_id='sheet')
