from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal

from rest.db.SymbolDatabase import NodeRecord

from .SymbolDatabaseTestUtils import symbol_test_database


def create_symbol_peer_node():
	"""Creates the first snapshot node with all optional fields populated."""

	return NodeRecord(
		list_order=0,
		main_public_key=bytes.fromhex('cd' * 32),
		node_public_key=bytes.fromhex('ab' * 32),
		endpoint='http://peer.example:3000',
		name='Peer node',
		version='1.0.3.9',
		height=12345,
		finalized_height=12300,
		balance=Decimal('804048.972079'),
		roles=3,
		is_healthy=True,
		is_ssl_enabled=False,
		rest_version='2.5.1')


def create_symbol_api_node():
	"""Creates a later snapshot node with unset optional metadata."""

	return NodeRecord(
		list_order=2,
		main_public_key=bytes.fromhex('ab' * 32),
		node_public_key=None,
		endpoint='',
		name='API node',
		version='1.0.3.8',
		height=12365,
		finalized_height=12360,
		balance=Decimal('0'),
		roles=2,
		is_healthy=None,
		is_ssl_enabled=None,
		rest_version=None)


def expected_symbol_peer_node_dto():
	"""Returns the independently specified complete peer node DTO."""

	return {
		'mainPublicKey': 'CD' * 32,
		'nodePublicKey': 'AB' * 32,
		'endpoint': 'http://peer.example:3000',
		'name': 'Peer node',
		'version': '1.0.3.9',
		'height': 12345,
		'finalizedHeight': 12300,
		'balance': 804048.972079,
		'roles': 3,
		'isHealthy': True,
		'isSslEnabled': False,
		'restVersion': '2.5.1'
	}


def expected_symbol_api_node_dto():
	"""Returns the independently specified complete API node DTO."""

	return {
		'mainPublicKey': 'AB' * 32,
		'nodePublicKey': None,
		'endpoint': '',
		'name': 'API node',
		'version': '1.0.3.8',
		'height': 12365,
		'finalizedHeight': 12360,
		'balance': 0.0,
		'roles': 2,
		'isHealthy': None,
		'isSslEnabled': None,
		'restVersion': None
	}


def seed_symbol_nodes(puller_database, *records):
	"""Writes the exact fixture records in their supplied insertion order."""

	synced_at = datetime(2026, 12, 7)
	puller_database.replace_nodes([dict(record._asdict(), synced_at=synced_at) for record in records])


def drop_symbol_nodes_table(puller_database):
	"""Removes the snapshot table from the dedicated test database."""

	with puller_database.connection.cursor() as cursor:
		cursor.execute('DROP TABLE IF EXISTS symbol_nodes')

	puller_database.connection.commit()


@contextmanager
def symbol_node_test_database():
	"""Provides an empty Symbol node snapshot and cleans it up after the test."""

	with symbol_test_database() as (database_config, puller_database):
		try:
			puller_database.replace_nodes([])
			yield database_config, puller_database
		finally:
			drop_symbol_nodes_table(puller_database)
