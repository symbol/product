from contextlib import ExitStack
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from rest.db.SymbolDatabase import AccountHarvestQuery, AccountHarvestRecord, SortOrder, SymbolDatabase
from rest.db.SymbolDatabaseCommon import SymbolDataUnavailable

from ..test.SymbolAccountListTestUtils import NATIVE_MOSAIC_ID, account_address
from ..test.SymbolBlockTestUtils import create_symbol_block, create_symbol_receipt, create_symbol_sync_state
from ..test.SymbolDatabaseTestUtils import PausingAfterSyncStateReadSymbolDatabase, read_during_database_snapshot, symbol_test_database

TARGET_ADDRESS = account_address(1)
OTHER_ADDRESS = account_address(2)
DEFAULT_QUERY = AccountHarvestQuery(TARGET_ADDRESS, 10, 0, SortOrder.DESC, False)
FIRST_HARVEST = AccountHarvestRecord(1, datetime(2026, 1, 1), 100)
SECOND_HARVEST = AccountHarvestRecord(2, datetime(2026, 1, 2), 300)
ZERO_HARVEST = AccountHarvestRecord(3, datetime(2026, 1, 3), 0)
UNPUBLISHED_HARVEST = AccountHarvestRecord(4, datetime(2026, 1, 4), 400)


def _create_harvest_fee(height, amount, target_address=TARGET_ADDRESS):
	return create_symbol_receipt(
		height, 'harvestFee', 'balanceChange', target_address=target_address, mosaic_id=NATIVE_MOSAIC_ID, amount=amount)


class SymbolAccountHarvestsDatabaseTest(TestCase):
	def setUp(self):
		stack = ExitStack()
		self.addCleanup(stack.close)
		self.db_config, self.writer = stack.enter_context(symbol_test_database(
			create_symbol_sync_state(3, 1, chain_height=4),
			[create_symbol_block(height) for height in (2, 4, 1, 3)]))
		# Insert receipts out of height order so their generated IDs cannot stand in for height sorting.
		self.writer.upsert_receipts_for_height(2, [
			_create_harvest_fee(2, 125),
			_create_harvest_fee(2, 175),
			_create_harvest_fee(2, 500, OTHER_ADDRESS),
			create_symbol_receipt(
				2, 'lockHashCreated', 'balanceChange', target_address=TARGET_ADDRESS, mosaic_id=NATIVE_MOSAIC_ID, amount=600)
		], 800)
		self.writer.upsert_receipts_for_height(4, [_create_harvest_fee(4, 400)], 400)
		self.writer.upsert_receipts_for_height(1, [_create_harvest_fee(1, 100)], 100)
		self.writer.upsert_receipts_for_height(3, [_create_harvest_fee(3, 0), _create_harvest_fee(3, 0)], 0)
		self.database = stack.enter_context(SymbolDatabase(self.db_config))

	def _assert_harvests_unavailable(self, query, reason):
		# Act:
		with self.assertRaises(SymbolDataUnavailable) as context:
			self.database.get_account_harvests(query)

		# Assert:
		self.assertEqual(f'Symbol account harvest data is unavailable: {reason}', str(context.exception))

	def test_get_account_harvests_returns_only_harvest_fees_for_target_address(self):
		# Act:
		result = self.database.get_account_harvests(DEFAULT_QUERY)

		# Assert:
		self.assertEqual([ZERO_HARVEST, SECOND_HARVEST, FIRST_HARVEST], result)
		for record in result:
			self.assertIsInstance(record, AccountHarvestRecord)

	def test_get_account_harvests_sums_receipts_at_the_same_height(self):
		# Arrange:
		query = DEFAULT_QUERY._replace(offset=1, limit=1)

		# Act:
		result = self.database.get_account_harvests(query)

		# Assert:
		self.assertEqual([SECOND_HARVEST], result)

	def test_get_account_harvests_sorts_both_directions_by_block_height(self):
		# Arrange:
		ascending_query = DEFAULT_QUERY._replace(sort=SortOrder.ASC)

		# Act:
		ascending = self.database.get_account_harvests(ascending_query)
		descending = self.database.get_account_harvests(DEFAULT_QUERY)

		# Assert:
		self.assertEqual([FIRST_HARVEST, SECOND_HARVEST, ZERO_HARVEST], ascending)
		self.assertEqual([ZERO_HARVEST, SECOND_HARVEST, FIRST_HARVEST], descending)

	def test_get_account_harvests_applies_limit_and_offset_to_whole_blocks(self):
		# Arrange:
		first_page_query = DEFAULT_QUERY._replace(limit=2)
		second_page_query = first_page_query._replace(offset=2)

		# Act:
		first_page = self.database.get_account_harvests(first_page_query)
		second_page = self.database.get_account_harvests(second_page_query)

		# Assert:
		self.assertEqual([ZERO_HARVEST, SECOND_HARVEST], first_page)
		self.assertEqual([FIRST_HARVEST], second_page)

	def test_get_account_harvests_excludes_zero_totals_before_paging_when_rewarded_only(self):
		# Arrange:
		unfiltered_query = DEFAULT_QUERY._replace(limit=2)
		rewarded_query = unfiltered_query._replace(rewarded_only=True)

		# Act:
		unfiltered = self.database.get_account_harvests(unfiltered_query)
		rewarded_only = self.database.get_account_harvests(rewarded_query)

		# Assert:
		self.assertEqual([ZERO_HARVEST, SECOND_HARVEST], unfiltered)
		self.assertEqual([SECOND_HARVEST, FIRST_HARVEST], rewarded_only)

	def test_get_account_harvests_returns_empty_pages_for_unknown_address_and_past_the_end(self):
		# Arrange:
		queries = [DEFAULT_QUERY._replace(address=account_address(3)), DEFAULT_QUERY._replace(offset=3)]
		for query in queries:
			with self.subTest(query=query):
				# Act:
				result = self.database.get_account_harvests(query)

				# Assert:
				self.assertEqual([], result)

	def test_get_account_harvests_applies_published_height_before_offset_in_clean_state(self):
		# Arrange:
		query = DEFAULT_QUERY._replace(limit=2, offset=1)

		# Act:
		result = self.database.get_account_harvests(query)

		# Assert:
		self.assertEqual([SECOND_HARVEST, FIRST_HARVEST], result)

	def test_get_account_harvests_rejects_missing_sync_state(self):
		# Arrange:
		with self.writer.connection:
			with self.writer.connection.cursor() as cursor:
				cursor.execute('DELETE FROM symbol_sync_state WHERE id = 1')

		self._assert_harvests_unavailable(DEFAULT_QUERY, 'sync state is unreadable')

	def test_get_account_harvests_rejects_unhealthy_sync_state(self):
		# Arrange:
		self.writer.upsert_sync_state(create_symbol_sync_state(3, 1, status='unhealthy'))

		self._assert_harvests_unavailable(DEFAULT_QUERY, 'sync state is unreadable')

	def test_get_account_harvests_rejects_repairing_state_without_dirty_marker(self):
		# Arrange:
		self.writer.upsert_sync_state(create_symbol_sync_state(3, 1, status='repairing'))

		self._assert_harvests_unavailable(DEFAULT_QUERY, 'unbounded account harvest query range is unsafe')

	def test_get_account_harvests_rejects_dirty_marker_at_or_below_watermark_even_for_clean_page(self):
		# Arrange: only height 1 would be returned, below both dirty markers.
		query = DEFAULT_QUERY._replace(limit=1, offset=2)
		for dirty_height in (2, 3):
			with self.subTest(dirty_height=dirty_height):
				self.writer.upsert_sync_state(create_symbol_sync_state(3, 1, dirty_state_from_height=dirty_height))

				self._assert_harvests_unavailable(query, 'unbounded account harvest query range is unsafe')

	def test_get_account_harvests_allows_repairing_state_with_dirty_marker_above_watermark(self):
		# Arrange:
		self.writer.upsert_sync_state(create_symbol_sync_state(3, 1, status='repairing', dirty_state_from_height=4))

		# Act:
		result = self.database.get_account_harvests(DEFAULT_QUERY)

		# Assert:
		self.assertEqual([ZERO_HARVEST, SECOND_HARVEST, FIRST_HARVEST], result)

	def test_get_account_harvests_rejects_returned_harvest_above_readable_height(self):
		# Arrange:
		self.writer.upsert_sync_state(create_symbol_sync_state(3, 1, dirty_state_from_height=2))

		# Bypass the earlier page-range guard to isolate the row safeguard against real persisted rows.
		with patch('rest.db.SymbolDatabase._is_generic_page_range_unavailable', new=lambda _sync_state: False):
			self._assert_harvests_unavailable(DEFAULT_QUERY, 'returned harvest row is above the readable height')

	def _publish_updated_harvests(self):
		with self.writer.connection:
			with self.writer.connection.cursor() as cursor:
				cursor.execute(
					'UPDATE symbol_sync_state SET last_synced_height = %s, last_synced_block_hash = %s WHERE id = 1',
					(4, bytes([4]) * 32))
				cursor.execute('UPDATE symbol_receipts SET amount = %s WHERE height = %s', (111, 1))
				cursor.execute('UPDATE symbol_blocks SET timestamp = %s WHERE height = %s', (datetime(2026, 1, 1, 12), 1))

	def test_get_account_harvests_reads_watermark_receipts_and_block_timestamps_in_one_snapshot(self):
		# Arrange:
		with PausingAfterSyncStateReadSymbolDatabase(self.db_config) as pausing_database:
			# Act:
			old_snapshot = read_during_database_snapshot(
				pausing_database, lambda: pausing_database.get_account_harvests(DEFAULT_QUERY), self._publish_updated_harvests)
			new_snapshot = self.database.get_account_harvests(DEFAULT_QUERY)

		# Assert:
		self.assertEqual([ZERO_HARVEST, SECOND_HARVEST, FIRST_HARVEST], old_snapshot)
		self.assertEqual([
			UNPUBLISHED_HARVEST, ZERO_HARVEST, SECOND_HARVEST, AccountHarvestRecord(1, datetime(2026, 1, 1, 12), 111)
		], new_snapshot)
