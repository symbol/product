from datetime import datetime, timedelta, timezone
from unittest import TestCase

from common.symbol.NativeMosaic import NativeMosaicInfo

from rest.model.symbol.Harvest import SymbolHarvestView


class SymbolHarvestViewTest(TestCase):
	def test_to_dict_formats_timestamp_and_native_reward(self):
		# Arrange:
		timestamp = datetime(2026, 6, 1, 21, 4, 5, 123456, tzinfo=timezone(timedelta(hours=9)))
		harvest = SymbolHarvestView(42, timestamp, 123456)
		native_mosaic_info = NativeMosaicInfo('72C0212E67A08BCE', 3)

		# Act:
		result = harvest.to_dict(native_mosaic_info)

		# Assert:
		self.assertEqual({
			'height': 42,
			'timestamp': '2026-06-01 12:04:05',
			'amount': 123.456,
			'type': 'harvesting'
		}, result)
		self.assertIs(float, type(result['amount']))
