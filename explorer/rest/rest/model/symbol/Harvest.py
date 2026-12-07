from rest.model.format import format_timestamp
from rest.model.symbol.format import format_amount

HARVESTING_REWARD_TYPE = 'harvesting'


class SymbolHarvestView:
	"""The harvest rewards received by one address in one Symbol block."""

	def __init__(self, height, timestamp, amount):
		"""Stores the aggregated amount and its block coordinates."""

		self.height = height
		self.timestamp = timestamp
		self.amount = amount

	def to_dict(self, native_mosaic_info):
		"""Formats the reward using the network's native mosaic divisibility."""

		return {
			'height': self.height,
			'timestamp': format_timestamp(self.timestamp),
			'amount': format_amount(self.amount, native_mosaic_info.divisibility),
			'type': HARVESTING_REWARD_TYPE
		}
