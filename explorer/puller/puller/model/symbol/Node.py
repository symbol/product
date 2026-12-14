from decimal import Decimal


def create_node_row(node_json, list_order, synced_at):
	"""Maps a Nodewatch node to a Symbol database row."""

	node_public_key = node_json['nodePublicKey']
	return {
		'list_order': list_order,
		'main_public_key': bytes.fromhex(node_json['mainPublicKey']),
		'node_public_key': bytes.fromhex(node_public_key) if node_public_key is not None else None,
		'endpoint': node_json['endpoint'],
		'name': node_json['name'],
		'version': node_json['version'],
		'height': node_json['height'],
		'finalized_height': node_json['finalizedHeight'],
		'balance': Decimal(str(node_json['balance'])),
		'roles': node_json['roles'],
		'is_healthy': node_json['isHealthy'],
		'is_ssl_enabled': node_json['isSslEnabled'],
		'rest_version': node_json['restVersion'],
		'synced_at': synced_at
	}
