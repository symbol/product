from contextlib import contextmanager

import pytest

from rest import create_app

from .test.EnvTestUtils import rest_settings_env
from .test.SymbolNodeTestUtils import (
	create_symbol_api_node,
	create_symbol_peer_node,
	drop_symbol_nodes_table,
	expected_symbol_api_node_dto,
	expected_symbol_peer_node_dto,
	seed_symbol_nodes,
	symbol_node_test_database
)
from .test.SymbolRestConfigTestUtils import write_symbol_rest_config


@contextmanager
def _create_symbol_client(tmp_path, database_config):
	config_path = write_symbol_rest_config(tmp_path, database_config, '72C0212E67A08BCE')
	with rest_settings_env(config_path):
		app = create_app()

	try:
		yield app.test_client()
	finally:
		app.extensions['symbol_database'].close()


@pytest.fixture(name='node_client')
def fixture_node_client(tmp_path):
	with symbol_node_test_database() as (database_config, puller_database):
		peer_node = create_symbol_peer_node()
		api_node = create_symbol_api_node()._replace(list_order=1)
		# Insert the API node first and leave the block sync state uninitialized.
		seed_symbol_nodes(puller_database, api_node, peer_node)
		with _create_symbol_client(tmp_path, database_config) as client:
			yield client


def test_node_list_returns_ordered_dtos(node_client):
	# Act:
	response = node_client.get('/api/symbol/nodes')

	# Assert:
	assert 200 == response.status_code
	assert [expected_symbol_peer_node_dto(), expected_symbol_api_node_dto()] == response.json


def test_node_detail_uses_main_key(node_client):
	# Arrange: the API main key also appears as the peer node public key.
	main_public_key = 'ab' * 32

	# Act:
	response = node_client.get(f'/api/symbol/node/{main_public_key}')

	# Assert:
	assert 200 == response.status_code
	assert expected_symbol_api_node_dto() == response.json


def test_node_detail_returns_404(node_client):
	# Arrange:
	unknown_main_public_key = 'EF' * 32

	# Act:
	response = node_client.get(f'/api/symbol/node/{unknown_main_public_key}')

	# Assert:
	assert 404 == response.status_code
	assert {'status': 404, 'message': 'Resource not found'} == response.json


def test_node_statistics_returns_count(node_client):
	# Act:
	response = node_client.get('/api/symbol/node/statistics')

	# Assert:
	assert 200 == response.status_code
	assert {'total': 2} == response.json


def test_node_list_503s_without_table(tmp_path):
	# Arrange: the app starts against a database where node storage is unavailable.
	with symbol_node_test_database() as (database_config, puller_database):
		drop_symbol_nodes_table(puller_database)
		with _create_symbol_client(tmp_path, database_config) as client:
			# Act:
			response = client.get('/api/symbol/nodes')

	# Assert:
	assert 503 == response.status_code
	assert {'status': 503, 'message': 'Symbol backend data is unavailable'} == response.json
