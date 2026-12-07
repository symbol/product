from rest.model.symbol.format import to_hex


class SymbolNodeView:
	"""Formats one persisted Symbol node."""

	def __init__(self, record):
		self.record = record

	def to_dict(self):
		"""Returns the Symbol node DTO consumed by the frontend."""

		record = self.record
		return {
			'mainPublicKey': to_hex(record.main_public_key),
			'nodePublicKey': None if record.node_public_key is None else to_hex(record.node_public_key),
			'endpoint': record.endpoint,
			'name': record.name,
			'version': record.version,
			'height': record.height,
			'finalizedHeight': record.finalized_height,
			'balance': float(record.balance),
			'roles': record.roles,
			'isHealthy': record.is_healthy,
			'isSslEnabled': record.is_ssl_enabled,
			'restVersion': record.rest_version
		}
