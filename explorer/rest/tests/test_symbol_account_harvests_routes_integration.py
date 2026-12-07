import pytest
from symbolchain.symbol.Network import Address

from rest import create_app

from .test.EnvTestUtils import rest_settings_env
from .test.SymbolAccountListTestUtils import account_address
from .test.SymbolAccountTestUtils import ACCOUNT_ADDRESS, OTHER_ADDRESS
from .test.SymbolBlockTestUtils import create_symbol_block, create_symbol_receipt, create_symbol_sync_state
from .test.SymbolDatabaseTestUtils import symbol_test_database
from .test.SymbolRestConfigTestUtils import write_symbol_rest_config

NATIVE_MOSAIC_ID = '72C0212E67A08BCE'
HARVESTS_PATH = '/api/symbol/account/harvests'


def _create_harvest_receipt(height, amount, address):
	return create_symbol_receipt(height, 'harvestFee', 'balanceChange', target_address=address, mosaic_id=NATIVE_MOSAIC_ID, amount=amount)


@pytest.fixture(name='harvests_client')
def fixture_harvests_client(tmp_path):
	sync_state = create_symbol_sync_state(last_synced_height=3, finalized_height=2)
	blocks = [create_symbol_block(height) for height in (1, 2, 3)]
	with symbol_test_database(sync_state, blocks) as (config, puller):
		puller.upsert_receipts_for_height(1, [_create_harvest_receipt(1, 9000000, OTHER_ADDRESS)], 9000000)
		puller.upsert_receipts_for_height(2, [_create_harvest_receipt(2, 42, ACCOUNT_ADDRESS)], 42)
		puller.upsert_receipts_for_height(3, [
			_create_harvest_receipt(3, 1000000, ACCOUNT_ADDRESS),
			_create_harvest_receipt(3, 234567, ACCOUNT_ADDRESS)
		], 1234567)

		config_path = write_symbol_rest_config(tmp_path, config, NATIVE_MOSAIC_ID)
		with rest_settings_env(config_path):
			app = create_app()

		try:
			yield app.test_client(), puller
		finally:
			app.extensions['symbol_database'].close()


def test_harvests_sums_rewards_by_block(harvests_client):
	# Arrange: only persisted receipts establish harvest history for this address.
	client, _ = harvests_client

	# Act:
	response = client.get(HARVESTS_PATH, query_string={'address': str(Address(ACCOUNT_ADDRESS))})

	# Assert:
	assert 200 == response.status_code
	assert [
		{'height': 3, 'timestamp': '2026-01-03 00:00:00', 'amount': 1.234567, 'type': 'harvesting'},
		{'height': 2, 'timestamp': '2026-01-02 00:00:00', 'amount': 0.000042, 'type': 'harvesting'}
	] == response.json
	assert all(isinstance(item['amount'], float) for item in response.json)


def test_harvests_empty_for_new_address(harvests_client):
	# Arrange:
	client, _ = harvests_client
	address = str(Address(account_address(20)))

	# Act:
	response = client.get(HARVESTS_PATH, query_string={'address': address})

	# Assert:
	assert 200 == response.status_code
	assert [] == response.json


def test_harvests_rejects_dirty_page(harvests_client):
	# Arrange:
	client, puller = harvests_client
	puller.upsert_sync_state(create_symbol_sync_state(last_synced_height=3, finalized_height=2, dirty_state_from_height=3))

	# Act: even a page containing only the earlier height requires a safe unbounded range.
	response = client.get(HARVESTS_PATH, query_string={'address': str(Address(ACCOUNT_ADDRESS)), 'limit': 1, 'sort': 'ASC'})

	# Assert:
	assert 503 == response.status_code
	assert {'status': 503, 'message': 'Symbol backend data is unavailable'} == response.json
