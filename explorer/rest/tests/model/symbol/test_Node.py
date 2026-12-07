import pytest

from rest.model.symbol.Node import SymbolNodeView

from ...test.SymbolNodeTestUtils import (
	create_symbol_api_node,
	create_symbol_peer_node,
	expected_symbol_api_node_dto,
	expected_symbol_peer_node_dto
)


@pytest.mark.parametrize('create_record, expected_dto', [
	pytest.param(create_symbol_peer_node, expected_symbol_peer_node_dto, id='all-fields'),
	pytest.param(create_symbol_api_node, expected_symbol_api_node_dto, id='null-optionals-and-empty-endpoint'),
	pytest.param(lambda: create_symbol_api_node()._replace(node_public_key=b''), expected_symbol_api_node_dto, id='empty-node-key')
])
def test_to_dict_returns_full_node_dto(create_record, expected_dto):
	# Arrange:
	view = SymbolNodeView(create_record())

	# Act:
	result = view.to_dict()

	# Assert:
	assert expected_dto() == result
	assert isinstance(result['balance'], float)
