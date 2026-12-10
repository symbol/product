import pytest
from psycopg2 import errorcodes, errors

from rest.db.SymbolDatabase import NodeRecord, SymbolDatabase

from ..test.SymbolBlockTestUtils import create_symbol_sync_state
from ..test.SymbolNodeTestUtils import (
	create_symbol_api_node,
	create_symbol_peer_node,
	drop_symbol_nodes_table,
	seed_symbol_nodes,
	symbol_node_test_database
)


@pytest.fixture(name='node_database')
def fixture_node_database():
	with symbol_node_test_database() as (database_config, puller_database):
		with SymbolDatabase(database_config) as database:
			yield database, puller_database


def test_get_nodes_returns_ordered_rows(node_database):
	# Arrange: list order differs from both insertion order and main-key order.
	database, puller_database = node_database
	first_peer = create_symbol_peer_node()
	second_peer = first_peer._replace(list_order=1, main_public_key=bytes.fromhex('ef' * 32), name='Second peer', height=12325)
	api_node = create_symbol_api_node()
	seed_symbol_nodes(puller_database, second_peer, api_node, first_peer)

	# Act:
	nodes = database.get_nodes()

	# Assert:
	assert [first_peer, second_peer, api_node] == nodes
	assert all(isinstance(node, NodeRecord) for node in nodes)


def test_get_nodes_returns_empty_list(node_database):
	# Arrange:
	database, _ = node_database

	# Act:
	nodes = database.get_nodes()

	# Assert:
	assert [] == nodes


@pytest.mark.parametrize('expected_count', [0, 3])
def test_get_node_count_counts_all_rows(node_database, expected_count):
	# Arrange: two rows with the same key are counted separately.
	database, puller_database = node_database
	peer_node = create_symbol_peer_node()
	records = (peer_node, peer_node._replace(list_order=1, name='Duplicate peer'), create_symbol_api_node())
	seed_symbol_nodes(puller_database, *records[:expected_count])

	# Act:
	count = database.get_node_count()

	# Assert:
	assert expected_count == count
	assert isinstance(count, int)


@pytest.mark.parametrize('status, dirty_height', [
	pytest.param('healthy', 2, id='dirty'),
	pytest.param('repairing', 2, id='repairing'),
	pytest.param('unhealthy', None, id='unhealthy')
])
def test_node_reads_ignore_sync_state(node_database, status, dirty_height):
	# Arrange:
	database, puller_database = node_database
	puller_database.upsert_sync_state(create_symbol_sync_state(2, 1, status=status, dirty_state_from_height=dirty_height))
	peer_node = create_symbol_peer_node()
	seed_symbol_nodes(puller_database, peer_node)

	# Act:
	nodes = database.get_nodes()
	count = database.get_node_count()

	# Assert:
	assert [peer_node] == nodes
	assert 1 == count


@pytest.mark.parametrize('method', ['get_nodes', 'get_node_count'])
def test_node_reads_raise_without_table(node_database, method):
	# Arrange:
	database, puller_database = node_database
	drop_symbol_nodes_table(puller_database)
	read_snapshot = getattr(database, method)

	# Act + Assert:
	with pytest.raises(errors.lookup(errorcodes.UNDEFINED_TABLE)):
		read_snapshot()
