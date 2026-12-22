import pytest
from flask import Flask
from psycopg2 import OperationalError

from rest import setup_error_handlers
from rest.routes.symbol import setup_symbol_routes

NODE_ROUTES = (
	('/api/symbol/nodes', ('get_nodes',)),
	('/api/symbol/node/statistics', ('get_node_statistics',))
)


class RecordingNodeFacade:
	def __init__(self, **responses):
		self.responses = responses
		self.calls = []

	def get_nodes(self):
		return self._record_call('get_nodes')

	def get_node_statistics(self):
		return self._record_call('get_node_statistics')

	def _record_call(self, method):
		self.calls.append((method,))
		return self._get_response(method)

	def _get_response(self, method):
		return self.responses[method]


class FailingNodeFacade(RecordingNodeFacade):
	def _get_response(self, method):
		raise OperationalError(f'{method} failed')


def _create_client(facade):
	app = Flask(__name__)
	setup_error_handlers(app)
	setup_symbol_routes(app, facade)
	return app.test_client()


@pytest.mark.parametrize('path', [route[0] for route in NODE_ROUTES])
def test_node_routes_reject_query_params(path):
	# Arrange:
	facade = RecordingNodeFacade()
	client = _create_client(facade)

	# Act:
	response = client.get(path, query_string={'unknown': '1'})

	# Assert:
	assert 400 == response.status_code
	assert {'status': 400, 'message': 'Unsupported query parameter: unknown'} == response.json
	assert not facade.calls


def test_node_statistics_uses_own_route():
	# Arrange:
	facade = RecordingNodeFacade(get_node_statistics={'total': 3})
	client = _create_client(facade)

	# Act:
	response = client.get('/api/symbol/node/statistics')

	# Assert:
	assert 200 == response.status_code
	assert {'total': 3} == response.json
	assert [('get_node_statistics',)] == facade.calls


@pytest.mark.parametrize('path, expected_call', NODE_ROUTES, ids=['list', 'statistics'])
def test_node_routes_return_503(path, expected_call):
	# Arrange:
	facade = FailingNodeFacade()
	client = _create_client(facade)

	# Act:
	response = client.get(path)

	# Assert:
	assert 503 == response.status_code
	assert {'status': 503, 'message': 'Symbol backend data is unavailable'} == response.json
	assert [expected_call] == facade.calls
