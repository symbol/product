from copy import deepcopy
from unittest.mock import create_autospec

import pytest
from flask import Flask
from symbollightapi.model.Exceptions import NodeException

from rest import setup_error_handlers
from rest.facade.SymbolRestFacade import SymbolRestFacade
from rest.routes.symbol import setup_symbol_routes


@pytest.fixture(name='partial_route')
def fixture_partial_route():
	app = Flask(__name__)
	facade = create_autospec(SymbolRestFacade, instance=True, spec_set=True)
	facade.get_partial_transactions.return_value = []
	setup_error_handlers(app)
	setup_symbol_routes(app, facade)
	return app.test_client(), facade


def test_returns_partial_list(partial_route):
	# Arrange:
	client, facade = partial_route
	expected = [
		{'transactionHash': 'AB' * 32, 'transactionType': 'AGGREGATE_BONDED'},
		{'transactionHash': '12' * 32, 'transactionType': 'AGGREGATE_BONDED'},
		{'transactionHash': 'CD' * 32, 'transactionType': 'AGGREGATE_BONDED'}
	]
	facade.get_partial_transactions.return_value = deepcopy(expected)

	# Act:
	response = client.get('/api/symbol/transactions/partial')

	# Assert:
	assert 200 == response.status_code
	assert expected == response.json
	facade.get_partial_transactions.assert_awaited_once_with()


def test_returns_empty_partial_list(partial_route):
	# Arrange:
	client, _ = partial_route

	# Act:
	response = client.get('/api/symbol/transactions/partial')

	# Assert:
	assert 200 == response.status_code
	assert [] == response.json


def test_node_failure_returns_503(partial_route):
	# Arrange:
	client, facade = partial_route
	facade.get_partial_transactions.side_effect = NodeException()

	# Act:
	response = client.get('/api/symbol/transactions/partial')

	# Assert:
	assert 503 == response.status_code
	assert {'status': 503, 'message': 'Symbol node data is unavailable'} == response.json


def test_rejects_unsupported_query(partial_route):
	# Arrange:
	client, facade = partial_route

	# Act:
	response = client.get('/api/symbol/transactions/partial?limit=10')

	# Assert:
	assert 400 == response.status_code
	assert {'status': 400, 'message': 'Unsupported query parameter: limit'} == response.json
	facade.get_partial_transactions.assert_not_awaited()
