import asyncio
from unittest import TestCase

from symbolchain.sc import AccountRestrictionFlags, TransactionType
from symbolchain.symbol.Network import Address
from symbollightapi.model.Exceptions import HttpException

from puller.facade.SymbolPuller import SymbolPuller
from tests.test.SymbolAccountRestrictionTestUtils import (
	ACCOUNT_RESTRICTION_PATH_PREFIX,
	account_restriction_path,
	account_restriction_response,
	create_account_restriction_item,
	create_expected_restriction_row,
	fetch_account_restriction_rows
)
from tests.test.SymbolTestConstants import RECIPIENT_ADDRESS, SIGNER_ADDRESS

from .puller_test_utils import (
	BoundedDetailConnector,
	FakeConnector,
	NoOpRateLimiter,
	SymbolPullerTestBase,
	create_complete_aggregate_pair,
	create_node_block,
	create_node_transaction,
	create_symbol_puller,
	create_transaction_page,
	set_symbol_connector,
	set_symbol_rate_limiter,
	transaction_path
)

SIGNER = bytes.fromhex(SIGNER_ADDRESS)
RECIPIENT = bytes.fromhex(RECIPIENT_ADDRESS)
EMBEDDED_SIGNER = bytes.fromhex('98A991D03CBA797AED52A061E6BF2F7F238D8A85CF8E8A85')
SIGNER_BASE32 = 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI'
NOT_FOUND = {'code': 'ResourceNotFound', 'message': 'Account has no restrictions'}
ADDRESS_FLAG = AccountRestrictionFlags.ADDRESS.value
ADDRESS_TRANSACTION_TYPE = TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value


def _restriction_requests(connector):
	return [path for path in connector.paths if path.startswith('restrictions/account')]


def _create_address_restriction_connector(height, response, *, end_height=None, should_delete=False):
	end_height = end_height if end_height is not None else height
	transaction = create_node_transaction(
		height,
		type=ADDRESS_TRANSACTION_TYPE,
		restrictionFlags=ADDRESS_FLAG,
		restrictionAdditions=[] if should_delete else [RECIPIENT_ADDRESS],
		restrictionDeletions=[RECIPIENT_ADDRESS] if should_delete else [])
	block = create_node_block(height, transactions_count=1, total_transactions_count=1)
	blocks = [block] + [create_node_block(next_height) for next_height in range(height + 1, end_height + 1)]
	return FakeConnector(
		end_height,
		{height - 1: blocks},
		block_by_height={1: create_node_block(1, transactions_count=1, total_transactions_count=1)},
		transactions_by_path={transaction_path(height, end_height): create_transaction_page([transaction])},
		account_restrictions_by_address={SIGNER_BASE32: response})


class BoundedAccountRestrictionConnector(BoundedDetailConnector):
	DETAIL_PATH_PREFIX = ACCOUNT_RESTRICTION_PATH_PREFIX

	def _get_detail_response(self, url_path):
		return account_restriction_response(self.account_restrictions_by_address, url_path)


class SymbolPullerAccountRestrictionCollectorTest(TestCase):
	@staticmethod
	def _collect(transaction_rows_by_height):
		return SymbolPuller._collect_dirty_account_restriction_addresses_for_batch(  # pylint: disable=protected-access
			transaction_rows_by_height)

	def test_collector_returns_empty_set_when_there_are_no_transactions(self):
		self.assertEqual(set(), self._collect({}))

	def test_collector_returns_signer_for_each_account_restriction_type(self):
		transaction_types = (
			TransactionType.ACCOUNT_ADDRESS_RESTRICTION,
			TransactionType.ACCOUNT_MOSAIC_RESTRICTION,
			TransactionType.ACCOUNT_OPERATION_RESTRICTION)

		for transaction_type in transaction_types:
			with self.subTest(transaction_type=transaction_type):
				row = {'type': transaction_type.value, 'signer_address': SIGNER}

				self.assertEqual({SIGNER}, self._collect({5: [row]}))

	def test_collector_returns_inner_signer_when_restriction_is_embedded(self):
		# Arrange:
		rows = [
			{'type': TransactionType.AGGREGATE_COMPLETE.value, 'signer_address': SIGNER, 'is_embedded': False},
			{'type': ADDRESS_TRANSACTION_TYPE, 'signer_address': EMBEDDED_SIGNER, 'is_embedded': True}
		]

		# Act:
		addresses = self._collect({5: rows})

		# Assert:
		self.assertEqual({EMBEDDED_SIGNER}, addresses)

	def test_collector_ignores_address_restriction_target_relations(self):
		# Arrange:
		row = {
			'type': ADDRESS_TRANSACTION_TYPE,
			'signer_address': SIGNER,
			'address_rows': [{'address': SIGNER, 'role': 'signer'}, {'address': RECIPIENT, 'role': 'target'}]
		}

		# Act:
		addresses = self._collect({5: [row]})

		# Assert:
		self.assertEqual({SIGNER}, addresses)

	def test_collector_ignores_signers_of_unrelated_types(self):
		row = {'type': TransactionType.TRANSFER.value, 'signer_address': SIGNER}

		self.assertEqual(set(), self._collect({5: [row]}))

	def test_collector_deduplicates_signers_across_heights(self):
		# Arrange:
		rows_by_height = {
			5: [{'type': ADDRESS_TRANSACTION_TYPE, 'signer_address': SIGNER}],
			9: [{'type': TransactionType.ACCOUNT_OPERATION_RESTRICTION.value, 'signer_address': SIGNER}]
		}

		# Act:
		addresses = self._collect(rows_by_height)

		# Assert:
		self.assertEqual({SIGNER}, addresses)


class SymbolPullerAccountRestrictionsTest(SymbolPullerTestBase):
	def _fetch(self, connector, addresses=(SIGNER,), observed_height=9):
		set_symbol_connector(self.puller, connector)
		return asyncio.run(self.puller._fetch_dirty_account_restrictions(  # pylint: disable=protected-access
			addresses, observed_height))

	def _seed_synced_restriction(self):
		item = create_account_restriction_item(SIGNER)
		self._sync_with_connector(_create_address_restriction_connector(1, item))

	def test_fetch_returns_full_row_from_one_exact_base32_get(self):
		# Arrange:
		item = create_account_restriction_item(SIGNER)
		expected_row = create_expected_restriction_row(SIGNER, item, 9)
		connector = FakeConnector(1, {}, account_restrictions_by_address={SIGNER_BASE32: item})

		# Act:
		entries = self._fetch(connector)

		# Assert:
		self.assertEqual([{'address': SIGNER, 'row': expected_row}], entries)
		self.assertEqual([f'restrictions/account/{SIGNER_BASE32}'], connector.paths)
		self.assertEqual([], connector.post_requests)

	def test_fetch_returns_delete_entry_without_writes_when_node_reports_not_found(self):
		# Arrange:
		self._seed_synced_restriction()
		before_state = self._fetch_complete_batch_state()
		connector = FakeConnector(1, {}, account_restrictions_by_address={SIGNER_BASE32: NOT_FOUND})

		# Act:
		entries = self._fetch(connector)

		# Assert:
		self.assertEqual([{'address': SIGNER, 'row': None}], entries)
		self.assertEqual(before_state, self._fetch_complete_batch_state())
		self.assertEqual([account_restriction_path(SIGNER)], connector.paths)
		self.assertEqual([], connector.post_requests)

	def test_fetch_rejects_a_non_object_response(self):
		self._assert_fetch_rejects([], ValueError, 'Malformed Symbol account restriction response')

	def test_fetch_rejects_a_missing_account_restrictions_entry(self):
		self._assert_fetch_rejects({}, ValueError, 'Malformed Symbol account restriction response')

	def test_fetch_rejects_a_non_object_account_restrictions_entry(self):
		self._assert_fetch_rejects({'accountRestrictions': []}, ValueError, 'Malformed Symbol account restriction response')

	def test_fetch_rejects_a_response_for_another_address(self):
		self._assert_fetch_rejects(
			create_account_restriction_item(EMBEDDED_SIGNER), ValueError,
			'Symbol account restriction address does not match requested address')

	def test_fetch_propagates_a_non_404_http_failure(self):
		self._assert_fetch_rejects(
			HttpException('HTTP request failed with code 403', 403), HttpException,
			'HTTP request failed with code 403')

	def _assert_fetch_rejects(self, response, exception_type, expected_message):
		# Arrange:
		connector = FakeConnector(1, {}, account_restrictions_by_address={SIGNER_BASE32: response})

		# Act / Assert:
		with self.assertRaisesRegex(exception_type, expected_message):
			self._fetch(connector)

	def test_fetch_limits_concurrency_and_preserves_input_order_across_chunks(self):
		set_symbol_rate_limiter(self.puller, NoOpRateLimiter())
		for address_count in (11, 21):
			with self.subTest(address_count=address_count):
				# Arrange:
				addresses = [bytes([0x98, index]) + bytes(22) for index in reversed(range(address_count))]
				responses = {str(Address(address)): create_account_restriction_item(address) for address in addresses}
				expected_entries = [
					{'address': address, 'row': create_expected_restriction_row(address, responses[str(Address(address))], 9)}
					for address in addresses
				]
				connector = BoundedAccountRestrictionConnector(1, {}, account_restrictions_by_address=responses)

				# Act:
				entries = self._fetch(connector, addresses)

				# Assert:
				self.assertEqual(expected_entries, entries)
				self.assertEqual([account_restriction_path(address) for address in addresses], connector.paths)
				self.assertEqual([], connector.post_requests)
				self.assertEqual(10, connector.max_in_flight_detail_requests)
				self.assertEqual(0, connector.in_flight_detail_requests)

	def test_sync_block_headers_persists_top_level_signer_state_at_batch_end_height(self):
		# Arrange:
		item = create_account_restriction_item(SIGNER)
		expected_row = create_expected_restriction_row(SIGNER, item, 2)
		connector = _create_address_restriction_connector(1, item, end_height=2)

		# Act:
		blocks, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([1, 2], blocks)
		self.assertEqual(2, sync_state['last_synced_height'])
		self.assertIsNone(sync_state['dirty_state_from_height'])
		self.assertEqual([expected_row], fetch_account_restriction_rows(self.puller.symbol_db))
		self.assertEqual([account_restriction_path(SIGNER)], _restriction_requests(connector))

	def test_sync_block_headers_persists_only_inner_signer_state_for_embedded_restriction(self):
		# Arrange:
		mosaic_flag = AccountRestrictionFlags.MOSAIC_ID.value
		mosaic_id = '1234567890ABCDEF'
		transactions = create_complete_aggregate_pair(
			1, 'AB' * 32, 0,
			type=TransactionType.ACCOUNT_MOSAIC_RESTRICTION.value,
			signerPublicKey='01' * 32,
			restrictionFlags=mosaic_flag,
			restrictionAdditions=[mosaic_id],
			restrictionDeletions=[])
		item = create_account_restriction_item(EMBEDDED_SIGNER, [{'restrictionFlags': mosaic_flag, 'values': [mosaic_id]}])
		expected_row = create_expected_restriction_row(EMBEDDED_SIGNER, item, 1)
		connector = FakeConnector(
			1,
			{0: [create_node_block(1, transactions_count=1, total_transactions_count=2)]},
			transactions_by_path={transaction_path(1, 1): create_transaction_page(transactions)},
			account_restrictions_by_address={str(Address(EMBEDDED_SIGNER)): item})

		# Act:
		blocks, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([1], blocks)
		self.assertEqual(1, sync_state['last_synced_height'])
		self.assertEqual([expected_row], fetch_account_restriction_rows(self.puller.symbol_db))
		self.assertEqual([account_restriction_path(EMBEDDED_SIGNER)], _restriction_requests(connector))

	def test_sync_block_headers_deletes_existing_restriction_when_later_batch_reports_not_found(self):
		# Arrange:
		self._seed_synced_restriction()
		sibling_item = create_account_restriction_item(EMBEDDED_SIGNER)
		sibling_row = create_expected_restriction_row(EMBEDDED_SIGNER, sibling_item, 1)
		self.puller.symbol_db.replace_account_restriction(EMBEDDED_SIGNER, sibling_row)
		connector = _create_address_restriction_connector(2, NOT_FOUND, should_delete=True)

		# Act:
		blocks, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([1, 2], blocks)
		self.assertEqual(2, sync_state['last_synced_height'])
		self.assertIsNone(sync_state['dirty_state_from_height'])
		self.assertEqual([sibling_row], fetch_account_restriction_rows(self.puller.symbol_db))
		self.assertEqual([account_restriction_path(SIGNER)], _restriction_requests(connector))

	def test_sync_block_headers_preserves_complete_batch_state_when_restriction_fetch_fails(self):
		# Arrange:
		self._seed_synced_restriction()
		before_state = self._fetch_complete_batch_state()
		connector = _create_address_restriction_connector(2, RuntimeError('Account restriction fetch failed'))

		# Act / Assert:
		with self.assertRaisesRegex(RuntimeError, 'Account restriction fetch failed'):
			self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(before_state, self._fetch_complete_batch_state())
		self.assertEqual([account_restriction_path(SIGNER)], _restriction_requests(connector))

	def test_sync_block_headers_converges_on_restart_after_restriction_fetch_fails(self):
		# Arrange:
		self._seed_synced_restriction()
		before_state = self._fetch_complete_batch_state()
		failing_connector = _create_address_restriction_connector(2, {'accountRestrictions': []})
		item = create_account_restriction_item(SIGNER, [{'restrictionFlags': ADDRESS_FLAG, 'values': [SIGNER_ADDRESS]}])
		expected_row = create_expected_restriction_row(SIGNER, item, 2)
		connector = _create_address_restriction_connector(2, item)

		# Act / Assert: reject malformed node state before committing any part of the batch.
		with self.assertRaisesRegex(ValueError, 'Malformed Symbol account restriction response'):
			self._sync_with_connector(failing_connector)

		with self.puller.symbol_db.connection:
			self.assertEqual(before_state, self._fetch_complete_batch_state())

		# Act: restart from the saved checkpoint against a node serving valid state.
		restart_puller = create_symbol_puller(self.config_ini, 'testnet', connector=connector)
		with restart_puller.symbol_db:
			asyncio.run(restart_puller.sync_block_headers())

		# Assert:
		self.assertEqual([expected_row], fetch_account_restriction_rows(self.puller.symbol_db))
		self.assertEqual([1, 2], self._fetch_block_heights(self.puller.symbol_db))
		sync_state = self.puller.symbol_db.get_sync_state()
		self.assertEqual(2, sync_state['last_synced_height'])
		self.assertIsNone(sync_state['dirty_state_from_height'])
		self.assertEqual([account_restriction_path(SIGNER)], _restriction_requests(connector))
