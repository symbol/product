from unittest.mock import create_autospec

import pytest
from flask import Flask
from psycopg2 import OperationalError
from symbolchain.symbol.Network import Network

from rest import setup_error_handlers
from rest.db.SymbolDatabase import AccountHarvestQuery, SortOrder
from rest.db.SymbolDatabaseCommon import SymbolDataUnavailable
from rest.facade.SymbolRestFacade import SymbolRestFacade
from rest.routes.symbol import setup_symbol_routes

from ...test.SymbolAccountTestUtils import ACCOUNT_ADDRESS

HARVESTS_PATH = '/api/symbol/account/harvests'
ADDRESS_TEXT = 'TD6TLAMJMDD3DC3S6SNFLGH2T5YSUNKNWM7N4VY'
MAINNET_ADDRESS_TEXT = 'ND3I6ZLS22YLJIL7AIQHOAN34AOUSRNK6NTDVKQ'
DEFAULT_QUERY = AccountHarvestQuery(ACCOUNT_ADDRESS, 10, 0, SortOrder.DESC, is_rewarded_only=False)


@pytest.fixture(name='account_harvests_route')
def fixture_account_harvests_route():
	app = Flask(__name__)
	facade = create_autospec(SymbolRestFacade, instance=True)
	facade.network = Network.TESTNET
	facade.get_account_harvests.return_value = []
	setup_error_handlers(app)
	setup_symbol_routes(app, facade)
	return app.test_client(), facade


def _assert_harvests_query(route, query_string, expected_query):
	# Arrange:
	client, facade = route

	# Act:
	response = client.get(HARVESTS_PATH, query_string=query_string)

	# Assert:
	assert 200 == response.status_code
	assert [] == response.json
	facade.get_account_harvests.assert_called_once_with(expected_query)
	actual_query = facade.get_account_harvests.call_args.args[0]
	assert isinstance(actual_query, AccountHarvestQuery)
	assert expected_query.sort is actual_query.sort
	assert expected_query.is_rewarded_only is actual_query.is_rewarded_only


def test_harvests_passes_query_defaults(account_harvests_route):
	_assert_harvests_query(account_harvests_route, f'address={ADDRESS_TEXT}', DEFAULT_QUERY)


@pytest.mark.parametrize('query,expected', [
	('sort=asc&rewardedOnly=TRUE', AccountHarvestQuery(ACCOUNT_ADDRESS, 10, 0, SortOrder.ASC, is_rewarded_only=True)),
	('sort=dEsC&rewardedOnly=FaLsE', AccountHarvestQuery(ACCOUNT_ADDRESS, 10, 0, SortOrder.DESC, is_rewarded_only=False))
])
def test_harvests_normalizes_filters(account_harvests_route, query, expected):
	_assert_harvests_query(account_harvests_route, f'address={ADDRESS_TEXT}&{query}', expected)


@pytest.mark.parametrize('query,expected', [
	('limit=1', AccountHarvestQuery(ACCOUNT_ADDRESS, 1, 0, SortOrder.DESC, is_rewarded_only=False)),
	('limit=100', AccountHarvestQuery(ACCOUNT_ADDRESS, 100, 0, SortOrder.DESC, is_rewarded_only=False)),
	('offset=100000', AccountHarvestQuery(ACCOUNT_ADDRESS, 10, 100000, SortOrder.DESC, is_rewarded_only=False))
])
def test_harvests_accepts_page_bounds(account_harvests_route, query, expected):
	_assert_harvests_query(account_harvests_route, f'address={ADDRESS_TEXT}&{query}', expected)


@pytest.mark.parametrize('query,message', [
	('', 'Address is required'),
	('address=', 'Address is required'),
	('address=invalid', 'Invalid address'),
	(f'address={MAINNET_ADDRESS_TEXT}', 'Invalid address'),
	(f'address={ADDRESS_TEXT}&address={ADDRESS_TEXT}', 'address must not be repeated'),
	(f'address={ADDRESS_TEXT}&limit=1&limit=1', 'limit must not be repeated'),
	(f'address={ADDRESS_TEXT}&offset=0&offset=1', 'offset must not be repeated'),
	(f'address={ADDRESS_TEXT}&sort=ASC&sort=DESC', 'sort must not be repeated'),
	(f'address={ADDRESS_TEXT}&rewardedOnly=true&rewardedOnly=false', 'rewardedOnly must not be repeated'),
	(f'address={ADDRESS_TEXT}&height=2', 'Unsupported query parameter: height'),
	('height=2&limit=bad', 'Unsupported query parameter: height'),
	(f'address={ADDRESS_TEXT}&limit=-1', 'limit must be between 1 and 100'),
	(f'address={ADDRESS_TEXT}&limit=0', 'limit must be between 1 and 100'),
	(f'address={ADDRESS_TEXT}&limit=101', 'limit must be between 1 and 100'),
	(f'address={ADDRESS_TEXT}&offset=-1', 'offset must be between 0 and 100000'),
	(f'address={ADDRESS_TEXT}&offset=100001', 'offset must be between 0 and 100000'),
	(f'address={ADDRESS_TEXT}&limit=1.5', 'limit must be an integer'),
	(f'address={ADDRESS_TEXT}&offset=bad', 'offset must be an integer'),
	(f'address={ADDRESS_TEXT}&sort=height', 'Sort must be either ASC or DESC'),
	(f'address={ADDRESS_TEXT}&rewardedOnly=1', 'rewardedOnly must be true or false')
])
def test_harvests_rejects_invalid_query(account_harvests_route, query, message):
	# Arrange:
	client, facade = account_harvests_route

	# Act:
	response = client.get(HARVESTS_PATH, query_string=query)

	# Assert:
	assert 400 == response.status_code
	assert {'status': 400, 'message': message} == response.json
	assert [] == facade.method_calls


@pytest.mark.parametrize('error', [OperationalError('database unavailable'), SymbolDataUnavailable('unsafe history')])
def test_harvests_maps_backend_failures(account_harvests_route, error):
	# Arrange:
	client, facade = account_harvests_route
	facade.get_account_harvests.side_effect = error

	# Act:
	response = client.get(HARVESTS_PATH, query_string={'address': ADDRESS_TEXT})

	# Assert:
	assert 503 == response.status_code
	assert {'status': 503, 'message': 'Symbol backend data is unavailable'} == response.json
	facade.get_account_harvests.assert_called_once_with(DEFAULT_QUERY)


def test_harvests_dispatches_to_handler(account_harvests_route):
	# Arrange:
	client, facade = account_harvests_route
	items = [{'height': 2, 'timestamp': '2026-01-02 00:00:00', 'amount': 1.23, 'type': 'harvesting'}]
	facade.get_account_harvests.return_value = items

	# Act:
	response = client.get('/api/symbol/account/harvests', query_string={'address': ADDRESS_TEXT})

	# Assert:
	assert 200 == response.status_code
	assert items == response.json
	facade.get_account_harvests.assert_called_once_with(DEFAULT_QUERY)
	facade.try_get_account.assert_not_called()
	facade.try_get_related_metadata.assert_not_called()
