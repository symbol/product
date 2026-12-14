# pylint: disable=invalid-name

import asyncio
from datetime import datetime

import pytest
from psycopg2 import OperationalError, errorcodes, errors
from symbollightapi.model.Exceptions import HttpException, NodeException

from puller.db.SymbolDatabase import SymbolDatabase
from puller.facade.SymbolNodeSync import SymbolNodeSync
from puller.model.symbol.Node import create_node_row
from tests.test.NodeSyncTestUtils import create_api_node_list, create_peer_node_list

from .puller_test_utils import create_db_config

NODEWATCH_URL = 'https://nodewatch.example'
PEER_PATH = 'api/symbol/nodes/peer'
API_PATH = 'api/symbol/nodes/api'
SYNCED_AT = datetime(2026, 12, 2, 12, 30)


class RecordingNodewatchConnector:
	def __init__(self, responses=None, open_error=None):
		self._responses = responses or {PEER_PATH: [], API_PATH: []}
		self._open_error = open_error
		self.factory_calls = []
		self.paths = []
		self.lifecycle = []

	def create(self, endpoint, timeout_seconds, *, connection_limit):
		self.factory_calls.append((endpoint, timeout_seconds, connection_limit))
		return self

	async def __aenter__(self):
		self.lifecycle.append('open')
		if self._open_error:
			raise self._open_error

		return self

	async def __aexit__(self, *_):
		self.lifecycle.append('close')

	async def get(self, path):
		self.paths.append(path)
		response = self._responses[path]
		if isinstance(response, Exception):
			raise response

		return response


class BlockingNodewatchConnector(RecordingNodewatchConnector):
	def __init__(self, peer_error):
		super().__init__({PEER_PATH: peer_error, API_PATH: []})
		self._api_started = asyncio.Event()
		self._api_gate = asyncio.Event()

	async def get(self, path):
		if PEER_PATH == path:
			await self._api_started.wait()
			return await super().get(path)

		self._api_started.set()
		try:
			await self._api_gate.wait()
		finally:
			self.lifecycle.append('api-finished')

		return await super().get(path)


@pytest.fixture(name='node_database')
def initialized_node_database(tmp_path, database_config):
	"""Creates the schema through the Symbol schema owner and opens an independent reader."""

	with SymbolDatabase(database_config) as database:
		database.create_tables()
		yield create_db_config(tmp_path, database_config), database


def _read_nodes(database):
	with database.connection.cursor() as cursor:
		cursor.execute('SELECT * FROM symbol_nodes ORDER BY list_order')
		return cursor.fetchall()


@pytest.fixture(name='populated_node_database')
def seeded_node_database(node_database):
	"""Seeds a snapshot that a failed sync must preserve."""

	config_file, database = node_database
	database.replace_nodes([create_node_row(create_api_node_list()[0], 0, SYNCED_AT)])
	return config_file, database


async def test_sync_nodes_requests_both_lists_at_trimmed_base_url(node_database):
	# Arrange:
	config_file, _ = node_database
	connector = RecordingNodewatchConnector({PEER_PATH: [], API_PATH: []})
	sync = SymbolNodeSync(f'{NODEWATCH_URL}/', config_file, connector_factory=connector.create)

	# Act:
	async with sync:
		await sync.sync_nodes()

	# Assert:
	assert [(NODEWATCH_URL, 10, 2)] == connector.factory_calls
	assert [API_PATH, PEER_PATH] == sorted(connector.paths)


async def test_sync_nodes_persists_peer_order_then_api_order_with_one_timestamp(node_database):
	# Arrange:
	config_file, database = node_database
	connector = RecordingNodewatchConnector({PEER_PATH: create_peer_node_list(), API_PATH: create_api_node_list()})
	timestamps = iter([SYNCED_AT])
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector.create, lambda: next(timestamps))

	# Act:
	async with sync:
		await sync.sync_nodes()

	# Assert:
	with database.connection.cursor() as cursor:
		cursor.execute('SELECT list_order, main_public_key, synced_at FROM symbol_nodes ORDER BY list_order')
		rows = [(list_order, bytes(main_public_key), synced_at) for list_order, main_public_key, synced_at in cursor.fetchall()]

	assert [
		(0, bytes.fromhex('D20C4BFCE4AA22D8C9FDC5952BA36F41EE2226241362A963223A077FB1942192'), SYNCED_AT),
		(1, bytes.fromhex('119C3736D185D00AD0CA6101E21408F009FB49B410D3B7548509BD7F2B413D8E'), SYNCED_AT),
		(2, bytes.fromhex('E594C21357928A365767BDB75549A538B885BB961C7C10D7411F643DEED50A61'), SYNCED_AT)
	] == rows


async def test_sync_nodes_clears_previous_snapshot_when_both_lists_are_empty(populated_node_database):
	# Arrange:
	config_file, database = populated_node_database
	connector = RecordingNodewatchConnector({PEER_PATH: [], API_PATH: []})
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector_factory=connector.create)

	# Act:
	async with sync:
		await sync.sync_nodes()

	# Assert:
	assert [] == _read_nodes(database)


@pytest.mark.parametrize('invalid_path', [PEER_PATH, API_PATH], ids=['peer', 'api'])
async def test_sync_nodes_keeps_previous_snapshot_when_response_is_not_a_list(populated_node_database, invalid_path):
	# Arrange:
	config_file, database = populated_node_database
	previous_rows = _read_nodes(database)
	responses = {PEER_PATH: create_peer_node_list(), API_PATH: create_api_node_list(), invalid_path: {'nodes': []}}
	connector = RecordingNodewatchConnector(responses)
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector_factory=connector.create)

	# Act:
	with pytest.raises(NodeException, match='^Malformed Nodewatch node list response$'):
		async with sync:
			await sync.sync_nodes()

	# Assert:
	assert previous_rows == _read_nodes(database)


@pytest.mark.parametrize('failing_path', [PEER_PATH, API_PATH], ids=['peer', 'api'])
async def test_sync_nodes_keeps_previous_snapshot_when_fetch_fails(populated_node_database, failing_path):
	# Arrange:
	config_file, database = populated_node_database
	previous_rows = _read_nodes(database)
	fetch_error = HttpException('Nodewatch unavailable', 503)
	responses = {PEER_PATH: create_peer_node_list(), API_PATH: create_api_node_list(), failing_path: fetch_error}
	connector = RecordingNodewatchConnector(responses)
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector_factory=connector.create)

	# Act:
	with pytest.raises(HttpException) as exception:
		async with sync:
			await sync.sync_nodes()

	# Assert:
	assert fetch_error is exception.value
	assert [API_PATH, PEER_PATH] == sorted(connector.paths)
	assert previous_rows == _read_nodes(database)


async def test_sync_nodes_cancels_pending_api_request_when_peer_fetch_fails(populated_node_database):
	# Arrange:
	config_file, database = populated_node_database
	previous_rows = _read_nodes(database)
	fetch_error = NodeException('Nodewatch peer list unavailable')
	connector = BlockingNodewatchConnector(fetch_error)
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector_factory=connector.create)

	# Act:
	with pytest.raises(NodeException) as exception:
		async with sync:
			await asyncio.wait_for(sync.sync_nodes(), timeout=5)

	# Assert:
	assert fetch_error is exception.value
	assert ['open', 'api-finished', 'close'] == connector.lifecycle
	assert previous_rows == _read_nodes(database)


async def test_sync_nodes_propagates_database_error_when_schema_is_missing(tmp_path, database_config):
	# Arrange:
	connector = RecordingNodewatchConnector()
	sync = SymbolNodeSync(NODEWATCH_URL, create_db_config(tmp_path, database_config), connector_factory=connector.create)

	# Act:
	with pytest.raises(errors.lookup(errorcodes.UNDEFINED_TABLE)):
		async with sync:
			await sync.sync_nodes()

	# Assert:
	with SymbolDatabase(database_config) as database:
		with database.connection.cursor() as cursor:
			cursor.execute("SELECT to_regclass('symbol_nodes')")
			assert (None,) == cursor.fetchone()


async def test_lifecycle_opens_and_closes_connector_and_database(node_database):
	# Arrange:
	config_file, _ = node_database
	connector = RecordingNodewatchConnector()
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector_factory=connector.create)

	# Act:
	async with sync:
		connection = sync.symbol_db.connection
		with connection.cursor() as cursor:
			cursor.execute('SELECT COUNT(*) FROM symbol_nodes')
			row_count = cursor.fetchone()

	# Assert:
	assert (0,) == row_count
	assert connection.closed
	assert ['open', 'close'] == connector.lifecycle


async def test_lifecycle_closes_connector_when_database_enter_fails(tmp_path, database_config):
	# Arrange:
	config_file = create_db_config(tmp_path, database_config._replace(database=f'{database_config.database}_absent'))
	connector = RecordingNodewatchConnector()
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector_factory=connector.create)

	# Act:
	with pytest.raises(OperationalError):
		async with sync:
			pytest.fail('entered with a missing database')

	# Assert:
	assert ['open', 'close'] == connector.lifecycle


async def test_lifecycle_leaves_database_unopened_when_connector_open_fails(node_database):
	# Arrange:
	config_file, _ = node_database
	open_error = RuntimeError('connector open failed')
	connector = RecordingNodewatchConnector(open_error=open_error)
	sync = SymbolNodeSync(NODEWATCH_URL, config_file, connector_factory=connector.create)

	# Act:
	with pytest.raises(RuntimeError) as exception:
		async with sync:
			pytest.fail('entered after connector open failed')

	# Assert:
	assert open_error is exception.value
	assert ['open'] == connector.lifecycle
	assert sync.symbol_db.connection is None
