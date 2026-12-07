from datetime import datetime
from decimal import Decimal
from unittest import TestCase

from puller.model.symbol.Node import create_node_row
from tests.test.NodeSyncTestUtils import create_peer_node_list

SYNCED_AT = datetime(2026, 12, 2, 12, 30)


class NodeTest(TestCase):
	def test_create_node_row_maps_full_peer_item(self):
		# Arrange:
		peer_node = create_peer_node_list()[0]

		# Act:
		row = create_node_row(peer_node, 7, SYNCED_AT)

		# Assert:
		self.assertEqual({
			'list_order': 7,
			'main_public_key': bytes.fromhex('D20C4BFCE4AA22D8C9FDC5952BA36F41EE2226241362A963223A077FB1942192'),
			'node_public_key': bytes.fromhex('205037C8B7BAC22D2AEB1B26039F87C5293802CCFC006D74D5D99294DF548A39'),
			'endpoint': 'https://testnet2.symbol-mikun.net:3001',
			'name': 'mikun_test2',
			'version': '1.0.3.11',
			'height': 3942008,
			'finalized_height': 3941988,
			'balance': Decimal('804048.972079'),
			'roles': 3,
			'is_healthy': True,
			'is_ssl_enabled': True,
			'rest_version': '2.5.2',
			'synced_at': SYNCED_AT
		}, row)

	def test_create_node_row_preserves_null_fields_and_empty_endpoint(self):
		# Arrange:
		peer_node = create_peer_node_list()[1]
		peer_node.update(nodePublicKey=None, isHealthy=None, isSslEnabled=None, restVersion=None)

		# Act:
		row = create_node_row(peer_node, 0, SYNCED_AT)

		# Assert:
		self.assertEqual((None, None, None, None, ''), (
			row['node_public_key'], row['is_healthy'], row['is_ssl_enabled'], row['rest_version'], row['endpoint']))

	def test_create_node_row_converts_balance_to_exact_decimal(self):
		# Arrange:
		peer_node = create_peer_node_list()[0]

		# Act:
		row = create_node_row(peer_node, 0, SYNCED_AT)

		# Assert:
		self.assertIsInstance(row['balance'], Decimal)
		self.assertEqual(Decimal('804048.972079'), row['balance'])

	def test_create_node_row_raises_when_required_key_is_missing(self):
		# Arrange:
		peer_node = create_peer_node_list()[0]
		del peer_node['height']

		# Act:
		with self.assertRaises(KeyError) as exception:
			create_node_row(peer_node, 0, SYNCED_AT)

		# Assert:
		self.assertEqual(('height',), exception.exception.args)
