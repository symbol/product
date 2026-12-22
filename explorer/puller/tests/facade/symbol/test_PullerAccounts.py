# pylint: disable=duplicate-code,too-many-lines
import asyncio
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

from common.tests.AccountRefreshTestUtils import seed_account_refresh_state, wait_for_backend_exit
from psycopg2 import Error as PsycopgError
from symbolchain.sc import ReceiptType, TransactionType
from symbolchain.symbol.Network import Address
from symbollightapi.model.Exceptions import NodeException

from puller.db.AccountRetentionConfiguration import AccountRetentionConfiguration
from puller.db.SymbolDatabase import RollbackRefreshEntries, SymbolDatabase
from puller.facade.SymbolPuller import ACCOUNT_BATCH_FETCH_SIZE
from puller.model.symbol.Account import create_account_row
from puller.model.symbol.Block import create_block_row
from puller.model.symbol.format import address_from_public_key
from tests.test.SymbolTestConstants import SIGNER_ADDRESS

from .account_retention_test_utils import AccountRetentionPollingFlagGate
from .puller_test_utils import (
	BENEFICIARY_ADDRESS,
	NATIVE_MOSAIC_ID,
	RECIPIENT_ADDRESS,
	DelegatingSymbolDatabase,
	FakeConnector,
	SymbolPullerTestBase,
	create_account_item,
	create_amount_statement_item,
	create_node_block,
	create_node_transaction,
	create_resolution_statement,
	create_symbol_puller,
	create_sync_state,
	create_transaction_page,
	set_symbol_connector,
	statement_path,
	transaction_path
)

ACCOUNT_RESTRICTION_TARGET_SIGNER_PUBLIC_KEY = '01' * 32
ACCOUNT_RESTRICTION_TARGET_SIGNER_ADDRESS = '98A991D03CBA797AED52A061E6BF2F7F238D8A85CF8E8A85'
ACCOUNT_REFRESH_PATH = 'accounts?pageSize=100&orderBy=id&order=desc'


class MalformedAccountsBatchConnector(FakeConnector):
	async def post(self, url_path, request_payload, *_):
		self.paths.append(url_path)
		if 'accounts' == url_path:
			return {'data': []}

		raise KeyError(url_path)


class EmptyMosaicRestrictionConnector(FakeConnector):
	async def get(self, url_path, *args):
		if url_path.startswith('restrictions/mosaic?'):
			self.paths.append(url_path)
			return {
				'pagination': {'pageNumber': 1, 'pageSize': 100},
				'data': []
			}

		return await super().get(url_path, *args)


class MissingConfiguredAccountConnector(EmptyMosaicRestrictionConnector):
	def __init__(self, missing_address, *args, missing_addresses=(), **kwargs):
		super().__init__(*args, **kwargs)
		self.missing_addresses = {missing_address, *missing_addresses}

	async def post(self, url_path, request_payload, *args):
		response = await super().post(url_path, request_payload, *args)
		if 'accounts' != url_path:
			return response

		return [item for item in response if item['account']['address'] not in self.missing_addresses]


def _address_hex(index):
	return f'98{index:046X}'


def _strip_id(rest_record):
	return {key: value for key, value in rest_record.items() if 'id' != key}


def _account_page(start, stop):
	return [create_account_item(_address_hex(index), f'id-{index}') for index in range(start, stop)]


def _account_refresh_paths(connector):
	return [path for path in connector.paths if path.startswith('accounts?')]


def _expected_importance_percentage(importance, total_importance):
	return (Decimal(importance) / Decimal(total_importance)).quantize(Decimal('0.00000000000000000001'))


class FailingAccountsConnector(FakeConnector):
	async def get(self, url_path, *args):
		if url_path.startswith(f'{ACCOUNT_REFRESH_PATH}&offset='):
			self.paths.append(url_path)
			raise RuntimeError('page 2 failed')

		return await super().get(url_path, *args)


class RepeatingAccountsConnector(FakeConnector):
	async def get(self, url_path, *args):
		if url_path.startswith(f'{ACCOUNT_REFRESH_PATH}&offset='):
			if url_path in self.paths:
				raise AssertionError('The refresh requested the same account offset twice')

			self.paths.append(url_path)
			return {'data': self.account_pages[1]}

		return await super().get(url_path, *args)


class RefreshFailureError(RuntimeError):
	"""Identifies the refresh operation error independently from state persistence errors."""


class FailureStateRecordingError(RuntimeError):
	"""Identifies the failure-state persistence error in the test adapter."""


class RefreshFailureConnector(FakeConnector):
	def __init__(self, refresh_error):
		super().__init__(1, {}, account_pages={1: []})
		self.refresh_error = refresh_error

	async def get(self, url_path, *args):
		if ACCOUNT_REFRESH_PATH == url_path:
			raise self.refresh_error

		return await super().get(url_path, *args)


class FailureStateRecordingDatabase(DelegatingSymbolDatabase):
	def __init__(self, database):
		super().__init__(database)
		self.failure_state_errors = []

	def mark_account_refresh_failed(self, _refresh_run_id, last_error):
		self.failure_state_errors.append(last_error)
		raise FailureStateRecordingError('failure-state persistence failed')


class RetentionFailureDatabase(DelegatingSymbolDatabase):
	def prune_account_refresh_generations(self):  # pylint: disable=no-self-use
		raise RuntimeError('private retention error detail')


class MalformedAccountsConnector(FakeConnector):
	async def get(self, url_path, *args):
		if ACCOUNT_REFRESH_PATH == url_path:
			self.paths.append(url_path)
			return {'pagination': {'pageSize': 100}}

		return await super().get(url_path, *args)


class SymbolPullerAccountsTest(SymbolPullerTestBase):  # pylint: disable=too-many-public-methods
	@staticmethod
	def _address_text(address_hex=BENEFICIARY_ADDRESS):
		return str(Address.from_decoded_address_hex_string(address_hex))

	def _account_by_address_text(self, *address_hex_values):
		return {
			self._address_text(address_hex): create_account_item(address_hex=address_hex)
			for address_hex in address_hex_values
		}

	def _fetch_account_current_state(self, address_hex=BENEFICIARY_ADDRESS):
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT importance, importance_percentage, is_harvesting_active, is_eligible_for_harvesting, last_seen_height
			FROM symbol_accounts
			WHERE address = %s
			''',
			(bytes.fromhex(address_hex),))

		return cursor.fetchone()

	def _fetch_account_count(self, address_hex=BENEFICIARY_ADDRESS):
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'SELECT COUNT(*) FROM symbol_accounts WHERE address = %s',
			(bytes.fromhex(address_hex),))

		return cursor.fetchone()[0]

	@staticmethod
	def _create_rollback_sync_state(status='repairing'):
		return {
			'status': status,
			'chain_height': 1,
			'finalized_height': 0,
			'finalized_hash': b'finalized',
			'finalized_epoch': 0,
			'finalized_point': 0,
			'last_synced_height': 0,
			'last_synced_block_hash': b'last',
			'dirty_state_from_height': None
		}

	@staticmethod
	def _raw_network_timestamp(days_ago=0):
		return str(int(((datetime.now(timezone.utc) - timedelta(days=days_ago)).timestamp() - 100) * 1000))

	def _create_block(self, height, days_ago=0, **block_overrides):
		return create_node_block(height, timestamp=self._raw_network_timestamp(days_ago), **block_overrides)

	def _sync_blocks(self, blocks, account_item=None, multisig_by_address=None):
		address_text = self._address_text()
		connector = FakeConnector(
			max(int(block['block']['height']) for block in blocks),
			{0: blocks},
			account_by_address={address_text: account_item or create_account_item()},
			multisig_by_address=multisig_by_address)

		self._sync_with_connector(connector)

		return connector

	def test_refresh_dirty_accounts_for_batch_upserts_beneficiary_account_once_per_batch(self):
		# Arrange:
		address_text = self._address_text()
		blocks = [self._create_block(1), self._create_block(2)]

		# Act:
		connector = self._sync_blocks(blocks, create_account_item(importance='321'))

		# Assert:
		self.assertEqual(1, connector.paths.count('accounts'))
		self.assertEqual([{'addresses': [address_text]}], connector.post_payloads)
		self.assertEqual((321, 0, True, True, 2), self._fetch_account_current_state())

	def test_refresh_dirty_accounts_for_batch_does_not_mark_transaction_participant_as_inactive_harvester(self):
		# Arrange:
		account_row, mosaic_rows = self._create_current_account_row(address_hex=RECIPIENT_ADDRESS, importance='100')
		account_row['is_harvesting_active'] = True
		self.puller.symbol_db.upsert_account_current_state(account_row, mosaic_rows)
		connector = FakeConnector(
			1,
			{0: [self._create_block(1, days_ago=8, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): create_transaction_page([create_node_transaction(1)])
			},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS, RECIPIENT_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(
			(100, 0, True, True, 1),
			self._fetch_account_current_state(RECIPIENT_ADDRESS))

	def test_refresh_dirty_accounts_for_batch_resolves_namespace_alias_transaction_participant(self):
		# Arrange:
		alias_address = '99065A28385EB5AE88000000000000000000000000000000'
		beneficiary_address_text = self._address_text()
		resolved_address_text = self._address_text(RECIPIENT_ADDRESS)
		connector = FakeConnector(
			1,
			{0: [self._create_block(1, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(1, recipientAddress=alias_address)],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS, RECIPIENT_ADDRESS),
			address_resolutions_by_height={
				1: [create_resolution_statement(1, alias_address, [{
					'source': {'primaryId': 1, 'secondaryId': 0},
					'resolved': RECIPIENT_ADDRESS
				}])]
			})

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT encode(transaction.recipient_address, 'hex'), encode(address.address, 'hex'), address.role
			FROM symbol_transactions transaction
			JOIN symbol_transaction_addresses address ON address.transaction_id = transaction.id
			WHERE address.role = 'recipient'
			''')
		self.assertEqual([{
			'addresses': [beneficiary_address_text, resolved_address_text]
		}], connector.post_payloads)
		self.assertEqual((
			RECIPIENT_ADDRESS.lower(),
			RECIPIENT_ADDRESS.lower(),
			'recipient'
		), cursor.fetchone())
		self.assertEqual(1, self._fetch_account_count(RECIPIENT_ADDRESS))

	def test_refresh_dirty_accounts_for_batch_prefers_beneficiary_timestamp_when_address_is_also_transaction_participant(self):
		# Arrange: BENEFICIARY_ADDRESS is only a transaction participant at height 1 (old block, outside the
		# harvesting-active window) and the block beneficiary at height 2 (recent block, inside the window) —
		# if the wrong source's timestamp were used, is_harvesting_active would come out False.
		connector = FakeConnector(
			2,
			{0: [
				self._create_block(1, days_ago=8, transactions_count=1, total_transactions_count=1),
				self._create_block(2, transactions_count=0, total_transactions_count=0)
			]},
			transactions_by_path={transaction_path(1, 2): create_transaction_page([
				create_node_transaction(1, recipientAddress=BENEFICIARY_ADDRESS)
			])},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, connector.paths.count('accounts'))
		self.assertEqual([{'addresses': [self._address_text()]}], connector.post_payloads)
		self.assertEqual(True, self._fetch_account_current_state()[2])

	def test_refresh_dirty_accounts_for_batch_deduplicates_repeated_transaction_participant_addresses(self):
		# Arrange:
		beneficiary_address_text = self._address_text(BENEFICIARY_ADDRESS)
		participant_address_text = self._address_text(RECIPIENT_ADDRESS)
		connector = FakeConnector(
			1,
			{0: [self._create_block(1, transactions_count=2, total_transactions_count=2)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [
						create_node_transaction(
							1,
							transaction_hash=f'{index:064X}',
							transaction_id=f'transaction-{index}')
						for index in range(2)
					],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS, RECIPIENT_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, connector.paths.count('accounts'))
		self.assertEqual(
			sorted([beneficiary_address_text, participant_address_text]),
			sorted(connector.post_payloads[0]['addresses']))

	def test_refresh_dirty_accounts_for_batch_ignores_missing_mosaic_restriction_target(self):
		# Arrange:
		connector = MissingConfiguredAccountConnector(
			RECIPIENT_ADDRESS,
			1,
			{0: [self._create_block(1, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value,
						targetAddress=RECIPIENT_ADDRESS,
						mosaicId=NATIVE_MOSAIC_ID)],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS))

		# Act:
		blocks, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([1], blocks)
		self.assertEqual(1, sync_state['last_synced_height'])
		self.assertEqual([{'addresses': [self._address_text(BENEFICIARY_ADDRESS)]}], connector.post_payloads)
		self.assertEqual(1, self._fetch_account_count(BENEFICIARY_ADDRESS))
		self.assertEqual(0, self._fetch_account_count(RECIPIENT_ADDRESS))

	def test_refresh_dirty_accounts_for_batch_persists_mosaic_restriction_target_relation(self):
		# Arrange:
		connector = EmptyMosaicRestrictionConnector(
			1,
			{0: [self._create_block(1, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value,
						targetAddress=RECIPIENT_ADDRESS,
						mosaicId=NATIVE_MOSAIC_ID)],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS, RECIPIENT_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			"SELECT encode(address, 'hex'), role FROM symbol_transaction_addresses WHERE role = 'target'"
		)
		self.assertEqual([(RECIPIENT_ADDRESS.lower(), 'target')], cursor.fetchall())

	def test_refresh_dirty_accounts_for_batch_skips_account_restriction_targets_but_persists_transaction_and_relations(self):
		# Arrange:
		block_beneficiary_address = _address_hex(1)
		addition_target_address = _address_hex(2)
		deletion_target_address = _address_hex(3)
		connector = MissingConfiguredAccountConnector(
			addition_target_address,
			1,
			{0: [self._create_block(
				1,
				beneficiaryAddress=block_beneficiary_address,
				transactions_count=1,
				total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
						restrictionFlags=1,
						restrictionAdditions=[addition_target_address],
						restrictionDeletions=[deletion_target_address])],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(block_beneficiary_address, SIGNER_ADDRESS),
			missing_addresses=(deletion_target_address,))

		# Act:
		blocks, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([1], blocks)
		self.assertEqual(1, sync_state['last_synced_height'])
		self.assertEqual(1, connector.paths.count('accounts'))
		self.assertEqual([{
			'addresses': [self._address_text(block_beneficiary_address), self._address_text(SIGNER_ADDRESS)]
		}], connector.post_payloads)
		self.assertEqual(1, self._fetch_account_count(block_beneficiary_address))
		self.assertEqual(1, self._fetch_account_count(SIGNER_ADDRESS))
		self.assertEqual(0, self._fetch_account_count(addition_target_address))
		self.assertEqual(0, self._fetch_account_count(deletion_target_address))

		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute('SELECT type FROM symbol_transactions')
		self.assertEqual([(TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,)], cursor.fetchall())
		cursor.execute(
			"SELECT encode(address, 'hex'), role FROM symbol_transaction_addresses ORDER BY role, address"
		)
		self.assertEqual([
			(SIGNER_ADDRESS.lower(), 'signer'),
			(addition_target_address.lower(), 'target'),
			(deletion_target_address.lower(), 'target')
		], cursor.fetchall())

	def _assert_account_restriction_target_is_requested_with_eligible_recipient(self, transactions):
		# Arrange:
		block_beneficiary_address = _address_hex(1)
		connector = FakeConnector(
			1,
			{0: [self._create_block(
				1,
				beneficiaryAddress=block_beneficiary_address,
				transactions_count=2,
				total_transactions_count=2)]},
			transactions_by_path={
				transaction_path(1, 1): create_transaction_page(transactions)
			},
			account_by_address=self._account_by_address_text(block_beneficiary_address, SIGNER_ADDRESS, RECIPIENT_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, connector.paths.count('accounts'))
		self.assertEqual([{
			'addresses': [
				self._address_text(block_beneficiary_address),
				self._address_text(SIGNER_ADDRESS),
				self._address_text(RECIPIENT_ADDRESS)
			]
		}], connector.post_payloads)
		self.assertEqual(1, self._fetch_account_count(RECIPIENT_ADDRESS))
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			"SELECT role FROM symbol_transaction_addresses WHERE address = decode(%s, 'hex') ORDER BY role",
			(RECIPIENT_ADDRESS,))
		self.assertEqual([('recipient',), ('target',)], cursor.fetchall())

	def _assert_account_restriction_target_is_requested_with_separate_transfer_signer(
		self, transactions, block_beneficiary_address, expected_account_addresses
	):
		# Arrange:
		target_signer_address = ACCOUNT_RESTRICTION_TARGET_SIGNER_ADDRESS
		self.assertEqual(
			bytes.fromhex(target_signer_address),
			address_from_public_key(
				bytes.fromhex(ACCOUNT_RESTRICTION_TARGET_SIGNER_PUBLIC_KEY),
				self.puller.symbol_facade.network)
		)
		self.assertNotEqual(block_beneficiary_address, target_signer_address)
		self.assertNotEqual(RECIPIENT_ADDRESS, target_signer_address)
		connector = FakeConnector(
			1,
			{0: [self._create_block(
				1,
				beneficiaryAddress=block_beneficiary_address,
				transactions_count=2,
				total_transactions_count=2)]},
			transactions_by_path={
				transaction_path(1, 1): create_transaction_page(transactions)
			},
			account_by_address=self._account_by_address_text(
				block_beneficiary_address,
				SIGNER_ADDRESS,
				ACCOUNT_RESTRICTION_TARGET_SIGNER_ADDRESS,
				RECIPIENT_ADDRESS)
		)

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, connector.paths.count('accounts'))
		target_signer_address_text = self._address_text(target_signer_address)
		self.assertEqual([{
			'addresses': [self._address_text(address) for address in expected_account_addresses]
		}], connector.post_payloads)
		self.assertEqual(1, connector.post_payloads[0]['addresses'].count(target_signer_address_text))
		self.assertEqual(1, self._fetch_account_count(target_signer_address))

		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT transaction.type, address.role
			FROM symbol_transactions AS transaction
			JOIN symbol_transaction_addresses AS address ON address.transaction_id = transaction.id
			WHERE address.address = decode(%s, 'hex')
			ORDER BY address.role::text
			''',
			(target_signer_address,))
		self.assertEqual([
			(TransactionType.TRANSFER.value, 'signer'),
			(TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value, 'target')
		], cursor.fetchall())

	def test_refresh_dirty_accounts_for_batch_keeps_account_restriction_target_with_later_transfer_signer(self):
		# Arrange:
		block_beneficiary_address = _address_hex(1)
		transactions = [
			create_node_transaction(
				1,
				transaction_hash='A' * 64,
				transaction_id='account-restriction-first',
				block_index=0,
				type=TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
				restrictionFlags=1,
				restrictionAdditions=[ACCOUNT_RESTRICTION_TARGET_SIGNER_ADDRESS],
				restrictionDeletions=[]),
			create_node_transaction(
				1,
				transaction_hash='B' * 64,
				transaction_id='transfer-second',
				block_index=1,
				type=TransactionType.TRANSFER.value,
				signerPublicKey=ACCOUNT_RESTRICTION_TARGET_SIGNER_PUBLIC_KEY,
				recipientAddress=RECIPIENT_ADDRESS)
		]

		# Act / Assert:
		self._assert_account_restriction_target_is_requested_with_separate_transfer_signer(
			transactions,
			block_beneficiary_address,
			[
				block_beneficiary_address,
				SIGNER_ADDRESS,
				ACCOUNT_RESTRICTION_TARGET_SIGNER_ADDRESS,
				RECIPIENT_ADDRESS
			])

	def test_refresh_dirty_accounts_for_batch_keeps_account_restriction_target_with_earlier_transfer_signer(self):
		# Arrange:
		block_beneficiary_address = _address_hex(1)
		transactions = [
			create_node_transaction(
				1,
				transaction_hash='A' * 64,
				transaction_id='transfer-first',
				block_index=0,
				type=TransactionType.TRANSFER.value,
				signerPublicKey=ACCOUNT_RESTRICTION_TARGET_SIGNER_PUBLIC_KEY,
				recipientAddress=RECIPIENT_ADDRESS),
			create_node_transaction(
				1,
				transaction_hash='B' * 64,
				transaction_id='account-restriction-second',
				block_index=1,
				type=TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
				restrictionFlags=1,
				restrictionAdditions=[ACCOUNT_RESTRICTION_TARGET_SIGNER_ADDRESS],
				restrictionDeletions=[])
		]

		# Act / Assert:
		self._assert_account_restriction_target_is_requested_with_separate_transfer_signer(
			transactions,
			block_beneficiary_address,
			[
				block_beneficiary_address,
				ACCOUNT_RESTRICTION_TARGET_SIGNER_ADDRESS,
				RECIPIENT_ADDRESS,
				SIGNER_ADDRESS
			])

	def test_refresh_dirty_accounts_for_batch_requests_account_restriction_target_when_recipient_follows_restriction(self):
		self._assert_account_restriction_target_is_requested_with_eligible_recipient([
			create_node_transaction(
				1,
				transaction_hash='A' * 64,
				transaction_id='account-restriction-first',
				block_index=0,
				type=TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
				restrictionFlags=1,
				restrictionAdditions=[RECIPIENT_ADDRESS],
				restrictionDeletions=[]),
			create_node_transaction(
				1,
				transaction_hash='B' * 64,
				transaction_id='transfer-second',
				block_index=1,
				type=TransactionType.TRANSFER.value,
				recipientAddress=RECIPIENT_ADDRESS)
		])

	def test_refresh_dirty_accounts_for_batch_requests_account_restriction_target_when_recipient_precedes_restriction(self):
		self._assert_account_restriction_target_is_requested_with_eligible_recipient([
			create_node_transaction(
				1,
				transaction_hash='A' * 64,
				transaction_id='transfer-first',
				block_index=0,
				type=TransactionType.TRANSFER.value,
				recipientAddress=RECIPIENT_ADDRESS),
			create_node_transaction(
				1,
				transaction_hash='B' * 64,
				transaction_id='account-restriction-second',
				block_index=1,
				type=TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
				restrictionFlags=1,
				restrictionAdditions=[RECIPIENT_ADDRESS],
				restrictionDeletions=[])
		])

	def test_refresh_dirty_accounts_for_batch_requests_account_restriction_target_when_it_matches_block_beneficiary(self):
		# Arrange:
		connector = FakeConnector(
			1,
			{0: [self._create_block(
				1,
				beneficiaryAddress=RECIPIENT_ADDRESS,
				transactions_count=1,
				total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
						restrictionFlags=1,
						restrictionAdditions=[RECIPIENT_ADDRESS],
						restrictionDeletions=[])],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(RECIPIENT_ADDRESS, SIGNER_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([{
			'addresses': [self._address_text(RECIPIENT_ADDRESS), self._address_text(SIGNER_ADDRESS)]
		}], connector.post_payloads)
		self.assertEqual(1, self._fetch_account_count(RECIPIENT_ADDRESS))

	def test_refresh_dirty_accounts_for_batch_requests_account_restriction_target_when_it_matches_receipt_address(self):
		# Arrange:
		block_beneficiary_address = _address_hex(1)
		connector = FakeConnector(
			1,
			{0: [self._create_block(
				1,
				beneficiaryAddress=block_beneficiary_address,
				transactions_count=1,
				total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
						restrictionFlags=1,
						restrictionAdditions=[RECIPIENT_ADDRESS],
						restrictionDeletions=[])],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			statement_pages={
				statement_path(1, 1): {
					'data': [create_amount_statement_item(
						1,
						100,
						ReceiptType.LOCK_HASH_EXPIRED.value,
						targetAddress=RECIPIENT_ADDRESS)]
				}
			},
			account_by_address=self._account_by_address_text(block_beneficiary_address, SIGNER_ADDRESS, RECIPIENT_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([{
			'addresses': [
				self._address_text(block_beneficiary_address),
				self._address_text(SIGNER_ADDRESS),
				self._address_text(RECIPIENT_ADDRESS)
			]
		}], connector.post_payloads)
		self.assertEqual(1, self._fetch_account_count(RECIPIENT_ADDRESS))

	def test_refresh_dirty_accounts_for_batch_keeps_account_metadata_target(self):
		# Arrange:
		target_address = '98AB1234567890ABCDEF1234567890ABCDEF1234567890AB'
		connector = FakeConnector(
			1,
			{0: [self._create_block(1, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.ACCOUNT_METADATA.value,
						targetAddress=target_address,
						scopedMetadataKey='0000000000000001',
						valueSizeDelta=1,
						value='AA')],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS, target_address))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([{
			'addresses': [self._address_text(BENEFICIARY_ADDRESS), self._address_text(target_address)]
		}], connector.post_payloads)

	def test_refresh_dirty_accounts_for_batch_keeps_target_when_it_matches_transaction_signer(self):
		# Arrange: the target row is excluded, but the same address's signer row remains dirty.
		block_beneficiary_address = _address_hex(1)
		connector = EmptyMosaicRestrictionConnector(
			1,
			{0: [self._create_block(1, beneficiaryAddress=block_beneficiary_address, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value,
						targetAddress=SIGNER_ADDRESS,
						mosaicId=NATIVE_MOSAIC_ID)],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(block_beneficiary_address, SIGNER_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([{
			'addresses': [self._address_text(block_beneficiary_address), self._address_text(SIGNER_ADDRESS)]
		}], connector.post_payloads)

	def test_refresh_dirty_accounts_for_batch_keeps_target_when_it_matches_block_beneficiary(self):
		# Arrange: the target row is excluded, but the same address remains as the block beneficiary.
		connector = EmptyMosaicRestrictionConnector(
			1,
			{0: [self._create_block(1, beneficiaryAddress=RECIPIENT_ADDRESS, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value,
						targetAddress=RECIPIENT_ADDRESS,
						mosaicId=NATIVE_MOSAIC_ID)],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			account_by_address=self._account_by_address_text(SIGNER_ADDRESS, RECIPIENT_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([{
			'addresses': [self._address_text(RECIPIENT_ADDRESS), self._address_text(SIGNER_ADDRESS)]
		}], connector.post_payloads)

	def test_refresh_dirty_accounts_for_batch_keeps_mosaic_restriction_target_when_it_is_receipt_address(self):
		# Arrange:
		target_address_text = self._address_text(RECIPIENT_ADDRESS)
		connector = EmptyMosaicRestrictionConnector(
			1,
			{0: [self._create_block(1, transactions_count=1, total_transactions_count=1)]},
			transactions_by_path={
				transaction_path(1, 1): {
					'data': [create_node_transaction(
						1,
						type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value,
						targetAddress=RECIPIENT_ADDRESS,
						mosaicId=NATIVE_MOSAIC_ID)],
					'pagination': {'pageNumber': 1, 'pageSize': ACCOUNT_BATCH_FETCH_SIZE}
				}
			},
			statement_pages={
				statement_path(1, 1): {
					'data': [create_amount_statement_item(
						1,
						100,
						ReceiptType.LOCK_HASH_EXPIRED.value,
						targetAddress=RECIPIENT_ADDRESS)]
				}
			},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS, RECIPIENT_ADDRESS))

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([{
			'addresses': [self._address_text(BENEFICIARY_ADDRESS), target_address_text]
		}], connector.post_payloads)

	def test_refresh_dirty_accounts_for_batch_includes_balance_change_receipt_target_address_without_matching_transaction(self):
		# Arrange:
		connector = FakeConnector(
			1,
			{0: [self._create_block(1)]},
			statement_pages={
				statement_path(1, 1): {
					'data': [create_amount_statement_item(
						1,
						100,
						ReceiptType.LOCK_HASH_EXPIRED.value,
						targetAddress=RECIPIENT_ADDRESS)]
				}
			})

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, self._fetch_account_count(RECIPIENT_ADDRESS))

	def test_refresh_dirty_accounts_for_batch_includes_balance_transfer_receipt_sender_and_recipient_addresses(self):
		# Arrange:
		recipient_address = '980202020202020202020202020202020202020202020202'
		connector = FakeConnector(
			1,
			{0: [self._create_block(1)]},
			statement_pages={
				statement_path(1, 1): {
					'data': [create_amount_statement_item(
						1,
						100,
						ReceiptType.MOSAIC_RENTAL_FEE.value,
						senderAddress=RECIPIENT_ADDRESS,
						recipientAddress=recipient_address)]
				}
			})

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(
			sorted([
				self._address_text(BENEFICIARY_ADDRESS),
				self._address_text(RECIPIENT_ADDRESS),
				self._address_text(recipient_address)
			]),
			sorted(connector.post_payloads[0]['addresses']))

	def test_refresh_dirty_accounts_for_batch_deduplicates_receipt_target_address_already_dirty_from_beneficiary(self):
		# Arrange:
		beneficiary_address_text = self._address_text()
		connector = FakeConnector(
			1,
			{0: [self._create_block(1)]},
			statement_pages={
				statement_path(1, 1): {
					'data': [create_amount_statement_item(
						1,
						100,
						ReceiptType.HARVEST_FEE.value,
						targetAddress=BENEFICIARY_ADDRESS)]
				}
			})

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, connector.paths.count('accounts'))
		self.assertEqual([{'addresses': [beneficiary_address_text]}], connector.post_payloads)

	def test_refresh_dirty_accounts_for_batch_ignores_receipts_without_address_fields(self):
		# Arrange:
		beneficiary_address_text = self._address_text()
		connector = FakeConnector(
			1,
			{0: [self._create_block(1)]},
			statement_pages={
				statement_path(1, 1): {'data': [create_amount_statement_item(1, 100)]}
			})

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, connector.paths.count('accounts'))
		self.assertEqual([{'addresses': [beneficiary_address_text]}], connector.post_payloads)

	def test_refresh_dirty_accounts_for_batch_chunks_account_fetches(self):
		# Arrange:
		participant_addresses = [
			f'98{index:046X}'
			for index in range(1, ACCOUNT_BATCH_FETCH_SIZE + 2)
		]
		transactions = [
			create_node_transaction(
				1,
				transaction_hash=f'{index:064X}',
				transaction_id=f'transaction-{index}',
				recipientAddress=address)
			for index, address in enumerate(participant_addresses)
		]
		connector = FakeConnector(
			1,
			{0: [self._create_block(
				1,
				transactions_count=ACCOUNT_BATCH_FETCH_SIZE + 1,
				total_transactions_count=ACCOUNT_BATCH_FETCH_SIZE + 1)]},
			transactions_by_path={
				transaction_path(1, 1): create_transaction_page(transactions[:ACCOUNT_BATCH_FETCH_SIZE]),
				transaction_path(1, 1, 2): create_transaction_page(transactions[ACCOUNT_BATCH_FETCH_SIZE:], 2)
			})

		# Act:
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(2, connector.paths.count('accounts'))
		self.assertEqual([ACCOUNT_BATCH_FETCH_SIZE, 2], [len(payload['addresses']) for payload in connector.post_payloads])

	def test_refresh_dirty_accounts_for_batch_rejects_malformed_accounts_batch_response(self):
		# Arrange:
		connector = MalformedAccountsBatchConnector(1, {0: [self._create_block(1)]})

		# Act / Assert:
		self._assert_sync_rejects_node_response(connector, ValueError, 'Malformed Symbol accounts batch response')

	def test_refresh_dirty_accounts_for_batch_rejects_missing_accounts_batch_item(self):
		# Arrange:
		address_text = self._address_text()
		connector = FakeConnector(
			1,
			{0: [self._create_block(1)]},
			account_by_address={address_text: create_account_item(address_hex=RECIPIENT_ADDRESS)})

		# Act / Assert:
		self._assert_sync_rejects_node_response(connector, ValueError, 'Missing Symbol accounts batch item for address')

	def test_refresh_dirty_accounts_for_batch_uses_latest_beneficiary_block_when_recent_block_is_second(self):
		# Arrange:
		account_row, mosaic_rows = self._create_current_account_row()
		account_row['is_harvesting_active'] = False
		self.puller.symbol_db.upsert_account_current_state(account_row, mosaic_rows)
		blocks = [self._create_block(1, days_ago=8), self._create_block(2)]

		# Act:
		self._sync_blocks(blocks, create_account_item(importance='321'))

		# Assert:
		self.assertEqual((321, 0, True, True, 2), self._fetch_account_current_state())

	def test_refresh_dirty_accounts_for_batch_preserves_importance_percentage(self):
		# Arrange:
		account_row, mosaic_rows = self._create_current_account_row(importance='100')
		account_row['importance_percentage'] = 0.5
		self.puller.symbol_db.upsert_account_current_state(account_row, mosaic_rows)
		blocks = [self._create_block(1)]

		# Act:
		self._sync_blocks(blocks, create_account_item(importance='200'))

		# Assert:
		self.assertEqual((200, Decimal('0.5'), True, True, 1), self._fetch_account_current_state())

	def test_refresh_dirty_accounts_for_batch_leaves_old_harvesting_active_value_unchanged(self):
		# Arrange:
		account_row, mosaic_rows = self._create_current_account_row()
		account_row['is_harvesting_active'] = False
		self.puller.symbol_db.upsert_account_current_state(account_row, mosaic_rows)
		blocks = [self._create_block(1, days_ago=8)]

		# Act:
		self._sync_blocks(blocks, create_account_item(importance='200'))

		# Assert:
		self.assertEqual(False, self._fetch_account_current_state()[2])

	def test_refresh_dirty_accounts_for_batch_upserts_multisig(self):
		# Arrange:
		address_text = self._address_text()
		blocks = [self._create_block(1)]
		multisig_by_address = {
			address_text: {
				'multisig': {
					'minApproval': 2,
					'minRemoval': 1,
					'cosignatoryAddresses': ['AA' * 24],
					'multisigAddresses': ['BB' * 24]
				}
			}
		}

		# Act:
		self._sync_blocks(blocks, multisig_by_address=multisig_by_address)

		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute('SELECT min_approval, min_removal, cosignatory_addresses, multisig_addresses FROM symbol_multisig')

		result = cursor.fetchone()
		self.assertEqual(2, result[0])
		self.assertEqual(1, result[1])
		self.assertEqual([bytes.fromhex('AA' * 24)], [bytes(value) for value in result[2]])
		self.assertEqual([bytes.fromhex('BB' * 24)], [bytes(value) for value in result[3]])

	def test_refresh_dirty_accounts_for_batch_deletes_multisig_when_node_returns_not_found(self):
		# Arrange:
		account_row, mosaic_rows = self._create_current_account_row()
		self.puller.symbol_db.upsert_account_current_state(account_row, mosaic_rows)
		self.puller.symbol_db.upsert_multisig(bytes.fromhex(BENEFICIARY_ADDRESS), {
			'address': bytes.fromhex(BENEFICIARY_ADDRESS),
			'min_approval': 1,
			'min_removal': 1,
			'cosignatory_addresses': [],
			'multisig_addresses': [],
			'updated_at_height': 2
		})
		blocks = [self._create_block(1)]

		# Act:
		self._sync_blocks(blocks)

		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute('SELECT COUNT(*) FROM symbol_multisig')

		self.assertEqual((0,), cursor.fetchone())

	def test_refresh_dirty_accounts_for_batch_does_not_upsert_account_when_multisig_fetch_fails(self):
		# Arrange:
		address_text = self._address_text()
		connector = FakeConnector(
			1,
			{0: [self._create_block(1)]},
			account_by_address={address_text: create_account_item()},
			multisig_by_address={address_text: {'code': 'InternalError', 'message': 'boom'}})
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(NodeException, 'InternalError: boom'):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual([], self._fetch_block_heights(self.puller.symbol_db))
		self.assertEqual(0, self._fetch_account_count())

	def test_get_native_mosaic_info_is_memoized(self):
		# Arrange:
		connector = FakeConnector(1, {0: [self._create_block(1)]})

		# Act:
		self._sync_with_connector(connector)
		self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(1, connector.paths.count('network/properties'))
		self.assertEqual(1, connector.paths.count(f'mosaics/{NATIVE_MOSAIC_ID}'))

	def test_refresh_accounts_publishes_node_address_height_for_snapshot(self):
		# Arrange: address height and node chain height are intentionally different.
		account = create_account_item(_address_hex(0), addressHeight='17')
		set_symbol_connector(self.puller, FakeConnector(101, {}, account_pages={1: [account]}))

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert: the published snapshot retains the DTO value and the observed snapshot height separately.
		database = self.puller.symbol_db
		state = database.get_account_refresh_state()
		self.assertEqual(
			(state['last_successful_run_id'], state['last_successful_run_id']),
			(state['valid_run_id'], state['height_ready_run_id']))
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT address_height, snapshot_height FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s',
			(state['last_successful_run_id'],))
		self.assertEqual([(17, 101)], cursor.fetchall())

	def test_refresh_accounts_pages_all_accounts_and_assigns_search_order_across_pages(self):
		# Arrange:
		page1 = [
			_strip_id(create_account_item(_address_hex(index), f'id-{index}', importance=str(index + 1)))
			for index in range(99)
		]
		page1.append(create_account_item(_address_hex(99), 'id-99', importance='100'))
		page2 = [_strip_id(create_account_item(_address_hex(100), 'id-100', importance='101'))]
		connector = FakeConnector(101, {}, account_pages={1: page1, 2: page2})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		self.assertEqual([
			ACCOUNT_REFRESH_PATH,
			f'{ACCOUNT_REFRESH_PATH}&offset=id-99'
		], _account_refresh_paths(connector))
		run_id = self._assert_refresh_published(2)
		self.assertEqual(
			[(bytes.fromhex(_address_hex(index)), index) for index in range(101)],
			self._fetch_refresh_search_order(run_id))

	def test_refresh_accounts_chains_offsets_when_three_pages_are_needed(self):
		# Arrange:
		connector = FakeConnector(201, {}, account_pages={
			1: _account_page(0, 100),
			2: _account_page(100, 200),
			3: _account_page(200, 201)
		})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		self.assertEqual([
			ACCOUNT_REFRESH_PATH,
			f'{ACCOUNT_REFRESH_PATH}&offset=id-99',
			f'{ACCOUNT_REFRESH_PATH}&offset=id-199'
		], _account_refresh_paths(connector))
		run_id = self._assert_refresh_published(3)
		self.assertEqual(
			[(bytes.fromhex(_address_hex(index)), index) for index in range(201)],
			self._fetch_refresh_search_order(run_id))

	def test_refresh_accounts_publishes_after_empty_page_when_account_count_is_exact_page_size(self):
		# Arrange:
		connector = FakeConnector(100, {}, account_pages={1: _account_page(0, 100), 2: []})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		self.assertEqual([
			ACCOUNT_REFRESH_PATH,
			f'{ACCOUNT_REFRESH_PATH}&offset=id-99'
		], _account_refresh_paths(connector))
		run_id = self._assert_refresh_published(2)
		self.assertEqual(100, len(self._fetch_refresh_search_order(run_id)))

	def test_refresh_accounts_publishes_when_short_page_has_no_id(self):
		# Arrange:
		account = _strip_id(create_account_item(_address_hex(0)))
		connector = FakeConnector(1, {}, account_pages={1: [account]})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		self.assertEqual([ACCOUNT_REFRESH_PATH], _account_refresh_paths(connector))
		run_id = self._assert_refresh_published(1)
		self.assertEqual([(bytes.fromhex(_address_hex(0)), 0)], self._fetch_refresh_search_order(run_id))

	def _assert_refresh_snapshot_importance_percentages(self, run_id, expected):
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute('''
			SELECT address, importance_percentage, xmin::text
			FROM symbol_account_refresh_accounts
			WHERE refresh_run_id = %s
			ORDER BY account_search_order, address
		''', (run_id,))
		rows = cursor.fetchall()
		self.assertEqual(expected, [(bytes(address), percentage) for address, percentage, _ in rows])

		return {version for _, _, version in rows}

	def test_refresh_accounts_passes_previous_total_to_snapshot_pages(self):
		# Arrange:
		account_pages = {
			1: [create_account_item(_address_hex(index), f'id-{index}', importance='1') for index in range(100)],
			2: [create_account_item(_address_hex(100), 'id-100', importance='100')]
		}
		first_connector = FakeConnector(101, {}, account_pages=account_pages)
		set_symbol_connector(self.puller, first_connector)
		asyncio.run(self.puller.refresh_accounts())
		self._assert_refresh_published(2)
		second_connector = FakeConnector(102, {}, account_pages=account_pages)
		set_symbol_connector(self.puller, second_connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		second_run_id = self._assert_refresh_published(2)
		snapshot_versions = self._assert_refresh_snapshot_importance_percentages(second_run_id, [
			*((bytes.fromhex(_address_hex(index)), Decimal('0.005')) for index in range(100)),
			(bytes.fromhex(_address_hex(100)), Decimal('0.5'))
		])
		cursor = self.puller.symbol_db.connection.cursor()
		# Rank rows carry the version a snapshot row would receive if finalize rewrote it.
		cursor.execute('SELECT DISTINCT xmin::text FROM symbol_account_list_ranks WHERE refresh_run_id = %s', (second_run_id,))
		rank_versions = {version for version, in cursor.fetchall()}
		self.assertEqual(1, len(rank_versions))
		self.assertTrue(snapshot_versions.isdisjoint(rank_versions))

	def test_refresh_accounts_without_previous_run_finalizes_percentages(self):
		# Arrange:
		page = [
			create_account_item(_address_hex(0), 'id-0', importance='100'),
			create_account_item(_address_hex(1), 'id-1', importance='300')
		]
		connector = FakeConnector(10, {}, account_pages={1: page})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		self._assert_refresh_snapshot_importance_percentages(self._assert_refresh_published(1), [
			(bytes.fromhex(_address_hex(0)), Decimal('0.25')),
			(bytes.fromhex(_address_hex(1)), Decimal('0.75'))
		])

	def _assert_refresh_published(self, expected_last_scanned_page):
		state = self.puller.symbol_db.get_account_refresh_state()
		run_id = state['last_successful_run_id']
		self.assertIsNotNone(run_id)
		self.assertEqual(
			('healthy', expected_last_scanned_page, run_id, run_id),
			(state['status'], state['last_scanned_page'], state['valid_run_id'], state['height_ready_run_id']))
		return run_id

	def _fetch_refresh_search_order(self, run_id):
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT address, account_search_order
			FROM symbol_account_refresh_accounts
			WHERE refresh_run_id = %s
			ORDER BY account_search_order
			''',
			(run_id,))
		return [(bytes(address), search_order) for address, search_order in cursor.fetchall()]

	def _assert_complete_refresh_state(self, state):
		# Assert:
		self.assertEqual('healthy', state['status'])
		self.assertEqual(2, state['last_scanned_page'])
		self.assertEqual(101, state['last_completed_height'])
		self.assertIsNotNone(state['last_started_at'])
		self.assertIsNotNone(state['last_completed_at'])
		self.assertIsNone(state['last_error'])

	def _assert_complete_current_account_state(self):
		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT address, importance, importance_percentage, is_harvesting_active, is_eligible_for_harvesting, last_seen_height
			FROM symbol_accounts
			ORDER BY last_seen_height, address
			''')
		actual_results = [
			(bytes(address), importance, importance_percentage, is_active, is_eligible, last_seen_height)
			for address, importance, importance_percentage, is_active, is_eligible, last_seen_height in cursor.fetchall()
		]
		expected_results = [
			(bytes.fromhex(_address_hex(index)), index + 1, _expected_importance_percentage(index + 1, 5253), False, True, 101)
			for index in range(100)
		]
		expected_results.extend([
			(bytes.fromhex(_address_hex(100)), 101, _expected_importance_percentage(101, 5253), False, True, 101),
			(bytes.fromhex(_address_hex(101)), 102, _expected_importance_percentage(102, 5253), False, False, 101)
		])

		self.assertEqual(expected_results, actual_results)

	def _assert_complete_account_snapshot(self, refresh_run_id):
		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT address, account_search_order, importance, importance_percentage, snapshot_height
			FROM symbol_account_refresh_accounts
			WHERE refresh_run_id = %s
			ORDER BY account_search_order
			''',
			(refresh_run_id,))
		actual_results = [
			(bytes(address), search_order, importance, importance_percentage, snapshot_height)
			for address, search_order, importance, importance_percentage, snapshot_height in cursor.fetchall()
		]
		expected_results = [
			(bytes.fromhex(_address_hex(index)), index, index + 1, _expected_importance_percentage(index + 1, 5253), 101)
			for index in range(100)
		]
		expected_results.extend([
			(bytes.fromhex(_address_hex(100)), 100, 101, _expected_importance_percentage(101, 5253), 101),
			(bytes.fromhex(_address_hex(101)), 101, 102, _expected_importance_percentage(102, 5253), 101)
		])

		self.assertEqual(expected_results, actual_results)

	def _assert_complete_mosaic_snapshot(self, refresh_run_id):
		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT address, mosaic_id, amount
			FROM symbol_account_refresh_mosaics
			WHERE refresh_run_id = %s
			ORDER BY address, mosaic_id
			''',
			(refresh_run_id,))
		actual_results = sorted((bytes(address), mosaic_id, amount) for address, mosaic_id, amount in cursor.fetchall())
		expected_results = [
			(bytes.fromhex(_address_hex(index)), NATIVE_MOSAIC_ID, (index + 1) * 20_000 * 10 ** 6)
			for index in range(100)
		]
		expected_results.extend([
			(bytes.fromhex(_address_hex(100)), NATIVE_MOSAIC_ID, 40_000 * 10 ** 6),
			(bytes.fromhex(_address_hex(100)), 'E74B99BA41F4AFEE', 2000)
		])

		self.assertEqual(expected_results, actual_results)

	def _assert_complete_rank_results(self, refresh_run_id):
		# Assert:
		expected_rank_addresses = {
			'ID': [bytes.fromhex(_address_hex(index)) for index in range(102)],
			'IMPORTANCE': [bytes.fromhex(_address_hex(index)) for index in reversed(range(102))],
			f'BALANCE:{NATIVE_MOSAIC_ID}': [
				bytes.fromhex(_address_hex(index))
				for index in sorted(
					range(101),
					key=lambda value: (
						-(40_000 if 100 == value else (value + 1) * 20_000),
						_address_hex(value)))
			]
		}
		cursor = self.puller.symbol_db.connection.cursor()
		for rank_scope, expected_addresses in expected_rank_addresses.items():
			expected_rank_address_pairs = list(enumerate(expected_addresses))  # rank is 0-based
			cursor.execute(
				'''
				SELECT rank, address
				FROM symbol_account_list_ranks
				WHERE refresh_run_id = %s AND rank_scope = %s
				ORDER BY rank
				''',
				(refresh_run_id, rank_scope))
			self.assertEqual(
				expected_rank_address_pairs,
				[(rank, bytes(address)) for rank, address in cursor.fetchall()])

	def test_refresh_accounts_persists_complete_two_page_snapshot_and_rank_results(self):
		# Arrange:
		page1 = [
			create_account_item(
				_address_hex(index),
				f'id-{index}',
				importance=str(index + 1),
				mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': str((index + 1) * 20_000 * 10 ** 6)}])
			for index in range(100)
		]
		page2 = [
			create_account_item(
				_address_hex(100),
				'id-100',
				importance='101',
				mosaics=[
					{'id': NATIVE_MOSAIC_ID, 'amount': str(40_000 * 10 ** 6)},
					{'id': 'E74B99BA41F4AFEE', 'amount': '2000'}
				]),
			create_account_item(
				_address_hex(101),
				'id-101',
				importance='102',
				mosaics=[])
		]
		connector = FakeConnector(101, {}, account_pages={1: page1, 2: page2})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		state = self.puller.symbol_db.get_account_refresh_state()
		self._assert_complete_refresh_state(state)
		self._assert_complete_current_account_state()
		self._assert_complete_account_snapshot(state['last_successful_run_id'])
		self._assert_complete_mosaic_snapshot(state['last_successful_run_id'])
		self._assert_complete_rank_results(state['last_successful_run_id'])

	def test_rollback_stales_published_account_generation_and_refresh_publishes_new_generation(self):
		# Arrange:
		database = self.puller.symbol_db
		self._seed_blocks(database, [1, 2, 3], {2: 'D' * 64})
		database.upsert_sync_state(create_sync_state(last_synced_height=3))
		old_page = [create_account_item(
			_address_hex(1),
			'account-generation-old',
			importance='101',
			mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': str(20_000 * 10 ** 6)}])]
		set_symbol_connector(self.puller, FakeConnector(3, {}, account_pages={1: old_page}))
		asyncio.run(self.puller.refresh_accounts())
		old_state = database.get_account_refresh_state()
		old_run_id = old_state['last_successful_run_id']
		self.assertEqual('healthy', old_state['status'])
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT importance, snapshot_height FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s',
			(old_run_id,))
		self.assertEqual([(101, 3)], cursor.fetchall())
		cursor.execute(
			'SELECT mosaic_id, amount FROM symbol_account_refresh_mosaics WHERE refresh_run_id = %s',
			(old_run_id,))
		self.assertEqual([(NATIVE_MOSAIC_ID, 20_000 * 10 ** 6)], cursor.fetchall())

		replacement_block = create_node_block(2, block_hash='B' * 64)
		terminal_block = create_node_block(3, previous_hash='B' * 64)
		sync_connector = FakeConnector(
			3,
			{1: [replacement_block, terminal_block]},
			block_by_height={1: create_node_block(1), 2: replacement_block, 3: terminal_block},
			finalized_height=3,
			transactions_by_path={transaction_path(2, 3): create_transaction_page([])},
			statement_pages={statement_path(2, 3): {'data': []}},
			account_by_address=self._account_by_address_text(BENEFICIARY_ADDRESS))

		# Act: public sync repairs the fork and invalidates the completed account generation.
		set_symbol_connector(self.puller, sync_connector)
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		stale_state = database.get_account_refresh_state()
		self.assertEqual('stale', stale_state['status'])
		self.assertEqual(old_run_id, stale_state['last_successful_run_id'])
		cursor.execute(
			'SELECT COUNT(*) FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s', (old_run_id,))
		self.assertEqual(1, cursor.fetchone()[0])

		# Act: a new complete account refresh publishes the next generation.
		new_page = [create_account_item(
			_address_hex(1),
			'account-generation-new',
			importance='202',
			mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': str(30_000 * 10 ** 6)}])]
		set_symbol_connector(self.puller, FakeConnector(3, {}, account_pages={1: new_page}))
		asyncio.run(self.puller.refresh_accounts())

		# Assert: the old rows remain inspectable and the newly published generation is complete.
		new_state = database.get_account_refresh_state()
		self.assertEqual('healthy', new_state['status'])
		self.assertNotEqual(old_run_id, new_state['last_successful_run_id'])
		self.assertEqual(3, new_state['last_completed_height'])
		cursor.execute(
			'SELECT importance, snapshot_height FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s',
			(new_state['last_successful_run_id'],))
		self.assertEqual([(202, 3)], cursor.fetchall())
		cursor.execute(
			'SELECT mosaic_id, amount FROM symbol_account_refresh_mosaics WHERE refresh_run_id = %s',
			(new_state['last_successful_run_id'],))
		self.assertEqual([(NATIVE_MOSAIC_ID, 30_000 * 10 ** 6)], cursor.fetchall())
		cursor.execute(
			'SELECT COUNT(*) FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s', (old_run_id,))
		self.assertEqual(1, cursor.fetchone()[0])

	def test_refresh_accounts_rolls_back_failed_page_and_records_original_database_error(self):
		# Arrange:
		seed_account_refresh_state(self.puller.symbol_db, {
			'status': 'healthy',
			'last_successful_run_id': 'previous-run',
			'last_completed_height': 10
		})
		invalid_mosaic_item = create_account_item(
			_address_hex(1),
			mosaics=[{'id': 'F' * 17, 'amount': '1'}])
		connector = FakeConnector(1, {}, account_pages={1: [invalid_mosaic_item]})
		set_symbol_connector(self.puller, connector)

		# Act:
		with self.assertRaises(PsycopgError) as error_context:
			asyncio.run(self.puller.refresh_accounts())

		# Assert:
		state = self.puller.symbol_db.get_account_refresh_state()
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute('SELECT COUNT(*) FROM symbol_accounts')
		current_count = cursor.fetchone()
		cursor.execute('SELECT COUNT(*) FROM symbol_account_refresh_accounts')
		snapshot_count = cursor.fetchone()
		self.assertEqual('previous-run', state['last_successful_run_id'])
		self.assertEqual('unhealthy', state['status'])
		self.assertEqual(str(error_context.exception), state['last_error'])
		self.assertEqual((0,), current_count)
		self.assertEqual((0,), snapshot_count)

	def test_refresh_accounts_preserves_original_error_when_failure_state_recording_fails(self):
		# Arrange:
		refresh_error = RefreshFailureError('refresh request failed')
		connector = RefreshFailureConnector(refresh_error)
		set_symbol_connector(self.puller, connector)
		database = self.puller.symbol_db
		failure_state_database = FailureStateRecordingDatabase(database)
		self.puller.symbol_db = failure_state_database

		try:
			# Act:
			with self.assertRaisesRegex(RefreshFailureError, 'refresh request failed') as context:
				asyncio.run(self.puller.refresh_accounts())
		finally:
			self.puller.symbol_db = database

		# Assert:
		self.assertIs(refresh_error, context.exception)
		self.assertEqual([str(refresh_error)], failure_state_database.failure_state_errors)

	def test_refresh_accounts_keeps_successful_publication_when_retention_fails(self):
		# Arrange:
		seed_account_refresh_state(self.puller.symbol_db, {'last_successful_run_id': 'old'})
		logger = Mock()
		puller = create_symbol_puller(self.config_ini, 'testnet', cleanup_logger=logger)
		set_symbol_connector(puller, FakeConnector(1, {}, account_pages={1: []}))
		database = self.puller.symbol_db
		puller.symbol_db = RetentionFailureDatabase(database)

		# Act:
		asyncio.run(puller.refresh_accounts())

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual('healthy', state['status'])
		self.assertNotEqual('old', state['last_successful_run_id'])
		self.assertEqual('old', state['previous_successful_run_id'])
		self.assertIsNone(state['running_run_id'])
		self.assertIsNotNone(state['last_completed_at'])
		logger.error.assert_called_once_with(
			'Symbol account snapshot retention failed after successful workflow: error_type=RuntimeError sqlstate=None')

	def test_refresh_accounts_rejects_concurrent_workflow_without_changing_its_owner(self):
		# Arrange: another database session has acquired the exclusion before refresh starts.
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		set_symbol_connector(self.puller, FakeConnector(1, {}, account_pages={1: []}))
		with other.workflow_lock():
			other.begin_account_refresh('other-owner', datetime(2026, 1, 1, tzinfo=timezone.utc))

			# Act: attempt refresh while the other session owns the lock.
			with self.assertRaisesRegex(RuntimeError, 'Another Symbol workflow'):
				asyncio.run(self.puller.refresh_accounts())

			# Assert: the active run and its status are unchanged.
			state = self.puller.symbol_db.get_account_refresh_state()
			self.assertEqual('other-owner', state['running_run_id'])
			self.assertEqual('refreshing', state['status'])

		# Act: once exclusion is released, the next refresh can complete.
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		state = self.puller.symbol_db.get_account_refresh_state()
		self.assertEqual('healthy', state['status'])
		self.assertIsNone(state['running_run_id'])
		self.assertNotEqual('other-owner', state['last_successful_run_id'])

	def test_sync_block_headers_releases_lock_after_failed_operation(self):
		# Arrange: another session holds the lock while this sync attempts to start.
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		set_symbol_connector(self.puller, FakeConnector(1, {}))
		with other.workflow_lock():
			# Act: the first sync is rejected while the other session owns the lock.
			with self.assertRaisesRegex(RuntimeError, 'Another Symbol workflow'):
				asyncio.run(self.puller.sync_block_headers())

		# Act: the next sync obtains the lock but fails because its block page is absent.
		with self.assertRaises(KeyError):
			asyncio.run(self.puller.sync_block_headers())

		# Assert: the failed facade operation released the session lock.
		with other.workflow_lock():
			self.assertIsNotNone(other.connection)

	def test_sync_block_headers_advances_retention_after_migration(self):
		# Arrange: a successful previous publication enables cleanup of an abandoned rank.
		database = self.puller.symbol_db
		seed_account_refresh_state(database, {'last_successful_run_id': 'published', 'is_retention_ready': True})
		cursor = database.connection.cursor()
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			VALUES ('abandoned', 'ID', 0, %s)
		''', (bytes([1]) * 24,))
		database.connection.commit()
		set_symbol_connector(self.puller, FakeConnector(1, {0: [create_node_block(1)]}))

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		cursor.execute('SELECT refresh_run_id FROM symbol_account_list_ranks')
		self.assertEqual([], cursor.fetchall())
		self.assertEqual('published', database.get_account_refresh_state()['last_successful_run_id'])

	def test_sync_block_headers_reclaims_refresh_owner_after_connection_loss(self):
		# Arrange: a refresh process acquired the session lock, wrote pages and then died.
		database = self.puller.symbol_db
		completed_at = datetime(2025, 12, 31)
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous', 'is_retention_ready': True,
			'valid_run_id': 'published', 'height_ready_run_id': 'published', 'last_completed_at': completed_at
		})
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		cursor = other.connection.cursor()
		cursor.execute('SELECT pg_try_advisory_lock(%s, %s)', (0x53594D42, 0x41434354))
		self.assertEqual((True,), cursor.fetchone())
		other.connection.commit()
		other.begin_account_refresh('abandoned', datetime(2026, 1, 1, tzinfo=timezone.utc))
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			VALUES ('abandoned', 'ID', 0, %s)
		''', (bytes([1]) * 24,))
		other.connection.commit()
		backend_pid = other.connection.get_backend_pid()
		other.connection.close()
		wait_for_backend_exit(database, backend_pid)
		set_symbol_connector(self.puller, FakeConnector(1, {0: [create_node_block(1)]}))

		# Act: sync acquires the released lock, reclaims the stale owner, and runs retention.
		asyncio.run(self.puller.sync_block_headers())

		# Assert: published and previous IDs remain intact while the abandoned run is removed.
		state = database.get_account_refresh_state()
		self.assertEqual(('published', 'previous', None, 'unhealthy', 'published', 'published', completed_at), (
			state['last_successful_run_id'], state['previous_successful_run_id'], state['running_run_id'], state['status'],
			state['valid_run_id'], state['height_ready_run_id'], state['last_completed_at']))
		self.assertEqual(1, database.get_sync_state()['last_synced_height'])
		cursor = database.connection.cursor()
		cursor.execute('SELECT refresh_run_id FROM symbol_account_list_ranks')
		self.assertEqual([], cursor.fetchall())

	def test_sync_block_headers_rejects_refresh_without_clearing_owner(self):
		# Arrange: an independent session holds the workflow lock and owns the running refresh.
		database = self.puller.symbol_db
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous', 'is_retention_ready': True
		})
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		set_symbol_connector(self.puller, FakeConnector(1, {0: [create_node_block(1)]}))
		with other.workflow_lock():
			other.begin_account_refresh('active-owner', datetime(2026, 1, 1, tzinfo=timezone.utc))
			before = database.get_account_refresh_state()

			# Act: synchronization attempts to start while the refresh still owns the lock.
			with self.assertRaisesRegex(RuntimeError, 'Another Symbol workflow'):
				asyncio.run(self.puller.sync_block_headers())

			# Assert: rejection preserves the owner and the complete refresh state.
			self.assertEqual('active-owner', before['running_run_id'])
			self.assertEqual(before, database.get_account_refresh_state())

		# Act: after the owner releases the lock, synchronization may proceed.
		asyncio.run(self.puller.sync_block_headers())

		# Assert: the subsequent workflow acquired the lock and reclaimed the abandoned owner.
		self.assertIsNone(database.get_account_refresh_state()['running_run_id'])
		self.assertEqual('healthy', database.get_sync_state()['status'])

	def test_refresh_accounts_rejects_concurrent_cleanup_and_can_retry(self):  # pylint: disable=too-many-statements
		# Arrange: a trigger holds an actual cleanup DELETE at a PostgreSQL release flag.
		database = self.puller.symbol_db
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous', 'is_retention_ready': True
		})
		cursor = database.connection.cursor()
		for run_id in ('abandoned', 'published', 'previous'):
			cursor.execute('''
				INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
				VALUES (%s, 'ID', 0, %s)
			''', (run_id, bytes([1]) * 24))

		database.connection.commit()
		gate = self.exit_stack.enter_context(AccountRetentionPollingFlagGate(database, self.db_config, 'abandoned'))
		started = threading.Event()
		worker_state = {}
		worker_errors = []

		def prune_in_separate_session():
			try:
				with SymbolDatabase(
					self.db_config, retention_config=AccountRetentionConfiguration(120000, 1000), retention_time_budget_seconds=120
				) as worker_database:
					worker_state['connection'] = worker_database.connection
					worker_state['pid'] = worker_database.connection.get_backend_pid()
					started.set()
					with worker_database.workflow_lock():
						worker_database.prune_account_refresh_generations(batch_size=1, max_batches=1)
			except Exception as error:  # pylint: disable=broad-exception-caught
				worker_errors.append(error)
				started.set()

		set_symbol_connector(self.puller, FakeConnector(1, {}, account_pages={1: []}))
		worker = threading.Thread(target=prune_in_separate_session, daemon=True)
		# Act: start cleanup and wait until the actual DELETE is blocked.
		worker.start()
		try:
			self.assertTrue(started.wait(5))
			self.assertFalse(worker_errors)
			gate.wait_for_worker_sleep(worker_state['pid'])

			# Act: attempt publication while cleanup owns the workflow lock.
			with self.assertRaisesRegex(RuntimeError, 'Another Symbol workflow'):
				asyncio.run(self.puller.refresh_accounts())

			# Assert: the rejected attempt did not change ownership or publication.
			state = database.get_account_refresh_state()
			self.assertEqual(('published', 'previous', None), (
				state['last_successful_run_id'], state['previous_successful_run_id'], state['running_run_id']))
		finally:
			gate.stop_worker(worker, worker_state.get('connection'))

		# Assert: the completed cleanup removed only the unprotected generation.
		self.assertFalse(worker.is_alive(), 'cleanup worker did not finish')
		self.assertFalse(worker_errors)
		cursor.execute('SELECT refresh_run_id FROM symbol_account_list_ranks ORDER BY refresh_run_id')
		self.assertEqual([('previous',), ('published',)], cursor.fetchall())

		# Act: retry publication after cleanup releases the exclusion.
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual('published', state['previous_successful_run_id'])
		self.assertIsNone(state['running_run_id'])
		self.assertNotEqual('published', state['last_successful_run_id'])

	def test_rollback_re_raises_database_error(self):
		# Arrange:
		database = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		sync_state = self._create_rollback_sync_state(status='invalid')

		# Act:
		with self.assertRaises(PsycopgError):
			database.repair_rollback_from_height(
				1,
				sync_state,
				RollbackRefreshEntries())

	def test_refresh_accounts_can_restart_with_new_successful_run(self):  # pylint: disable=too-many-locals
		# Arrange:
		first_mosaic_amount = 20_000 * 10 ** 6
		second_mosaic_amount = 30_000 * 10 ** 6
		page = [create_account_item(
			_address_hex(1),
			'id-1',
			importance='10',
			mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': str(first_mosaic_amount)}])]
		connector = FakeConnector(1, {}, account_pages={1: page})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())
		first_run_id = self.puller.symbol_db.get_account_refresh_state()['last_successful_run_id']
		page[0]['account']['mosaics'][0]['amount'] = str(second_mosaic_amount)
		asyncio.run(self.puller.refresh_accounts())
		second_run_id = self.puller.symbol_db.get_account_refresh_state()['last_successful_run_id']

		# Assert:
		expected_address = bytes.fromhex(_address_hex(1))

		def fetch_run_results(refresh_run_id):
			cursor = self.puller.symbol_db.connection.cursor()
			cursor.execute(
				'''
				SELECT refresh_run_id, address, account_search_order
				FROM symbol_account_refresh_accounts
				WHERE refresh_run_id = %s
				ORDER BY account_search_order
				''',
				(refresh_run_id,))
			account_results = [
				(run_id, bytes(address), account_search_order)
				for run_id, address, account_search_order in cursor.fetchall()
			]
			cursor.execute(
				'''
				SELECT refresh_run_id, address, mosaic_id, amount
				FROM symbol_account_refresh_mosaics
				WHERE refresh_run_id = %s
				ORDER BY address, mosaic_id
				''',
				(refresh_run_id,))
			mosaic_results = [
				(run_id, bytes(address), mosaic_id, amount)
				for run_id, address, mosaic_id, amount in cursor.fetchall()
			]
			cursor.execute(
				'''
				SELECT refresh_run_id, rank_scope, rank, address
				FROM symbol_account_list_ranks
				WHERE refresh_run_id = %s
				ORDER BY rank_scope, rank
				''',
				(refresh_run_id,))
			rank_results = [
				(run_id, rank_scope, rank, bytes(address))
				for run_id, rank_scope, rank, address in cursor.fetchall()
			]
			return account_results, mosaic_results, rank_results

		first_results = fetch_run_results(first_run_id)
		second_results = fetch_run_results(second_run_id)
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT address, mosaic_id, amount
			FROM symbol_account_mosaics
			ORDER BY address, mosaic_id
			''')
		current_mosaic_results = [
			(bytes(address), mosaic_id, amount)
			for address, mosaic_id, amount in cursor.fetchall()
		]

		self.assertNotEqual(first_run_id, second_run_id)
		first_expected_account_results = [(first_run_id, expected_address, 0)]
		first_expected_mosaic_results = [
			(first_run_id, expected_address, NATIVE_MOSAIC_ID, first_mosaic_amount)
		]
		first_expected_rank_results = [
			(first_run_id, f'BALANCE:{NATIVE_MOSAIC_ID}', 0, expected_address),
			(first_run_id, 'ID', 0, expected_address),
			(first_run_id, 'IMPORTANCE', 0, expected_address)
		]
		self.assertEqual(
			(first_expected_account_results, first_expected_mosaic_results, first_expected_rank_results),
			first_results)
		second_expected_account_results = [(second_run_id, expected_address, 0)]
		second_expected_mosaic_results = [
			(second_run_id, expected_address, NATIVE_MOSAIC_ID, second_mosaic_amount)
		]
		second_expected_rank_results = [
			(second_run_id, f'BALANCE:{NATIVE_MOSAIC_ID}', 0, expected_address),
			(second_run_id, 'ID', 0, expected_address),
			(second_run_id, 'IMPORTANCE', 0, expected_address)
		]
		self.assertEqual(
			(second_expected_account_results, second_expected_mosaic_results, second_expected_rank_results),
			second_results)
		self.assertEqual(
			[(expected_address, NATIVE_MOSAIC_ID, second_mosaic_amount)],
			current_mosaic_results)

	def test_refresh_accounts_rejects_malformed_accounts_page_response(self):
		# Arrange:
		connector = MalformedAccountsConnector(1, {})
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(ValueError, 'Malformed Symbol accounts page response'):
			asyncio.run(self.puller.refresh_accounts())

		# Assert:
		self.assertEqual([ACCOUNT_REFRESH_PATH], _account_refresh_paths(connector))
		self.assertEqual('unhealthy', self.puller.symbol_db.get_account_refresh_state()['status'])

	def _assert_refresh_rejects_unusable_cursor_id(self, id_field):
		# Arrange:
		previous_run_id = self._publish_previous_refresh()
		last_account = _strip_id(create_account_item(_address_hex(99))) | id_field
		page = [*_account_page(0, 99), last_account]
		connector = FakeConnector(101, {}, account_pages={1: page})
		set_symbol_connector(self.puller, connector)

		# Act:
		with self.assertRaises(ValueError) as context:
			asyncio.run(self.puller.refresh_accounts())

		# Assert:
		expected_error = 'Malformed Symbol accounts page response'
		self.assertEqual(expected_error, str(context.exception))
		self.assertEqual([ACCOUNT_REFRESH_PATH], _account_refresh_paths(connector))
		self._assert_refresh_failed(previous_run_id, expected_error, 1)

	def test_refresh_accounts_rejects_full_page_when_last_item_has_no_id(self):
		self._assert_refresh_rejects_unusable_cursor_id({})

	def test_refresh_accounts_rejects_full_page_when_last_item_id_is_empty(self):
		self._assert_refresh_rejects_unusable_cursor_id({'id': ''})

	def test_refresh_accounts_rejects_full_page_when_last_item_id_is_null(self):
		self._assert_refresh_rejects_unusable_cursor_id({'id': None})

	def test_refresh_accounts_rejects_full_page_when_last_item_id_is_not_string(self):
		self._assert_refresh_rejects_unusable_cursor_id({'id': 7})

	def test_refresh_accounts_rejects_offset_when_cursor_does_not_advance(self):
		# Arrange:
		previous_run_id = self._publish_previous_refresh()
		connector = RepeatingAccountsConnector(101, {}, account_pages={1: _account_page(0, 100)})
		set_symbol_connector(self.puller, connector)

		# Act:
		with self.assertRaises(ValueError) as context:
			asyncio.run(self.puller.refresh_accounts())

		# Assert:
		expected_error = 'Symbol accounts page cursor did not advance'
		self.assertEqual(expected_error, str(context.exception))
		self.assertEqual([
			ACCOUNT_REFRESH_PATH,
			f'{ACCOUNT_REFRESH_PATH}&offset=id-99'
		], _account_refresh_paths(connector))
		self._assert_refresh_failed(previous_run_id, expected_error, 2)

	def test_refresh_accounts_recomputes_harvesting_active_for_every_visited_account(self):
		# Arrange:
		active_address = _address_hex(1)
		inactive_address = _address_hex(2)
		account_row, mosaic_rows = self._create_current_account_row(inactive_address, importance='100')
		account_row['is_harvesting_active'] = True
		self.puller.symbol_db.upsert_account_current_state(account_row, mosaic_rows)
		self.puller.symbol_db.upsert_blocks([
			self._create_block_row(1, inactive_address, datetime.now(timezone.utc) - timedelta(days=8)),
			self._create_block_row(2, active_address, datetime.now(timezone.utc) - timedelta(days=1))
		])
		connector = FakeConnector(2, {}, account_pages={
			1: [
				create_account_item(active_address, 'active', importance='100'),
				create_account_item(inactive_address, 'inactive', importance='100')
			]
		})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.refresh_accounts())

		# Assert:
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute('SELECT address, is_harvesting_active FROM symbol_accounts ORDER BY address')

		self.assertEqual([
			(bytes.fromhex(active_address), True),
			(bytes.fromhex(inactive_address), False)
		], [(bytes(address), is_active) for address, is_active in cursor.fetchall()])

	def test_refresh_accounts_marks_failed_run_unhealthy_without_changing_previous_successful_run(self):
		# Arrange:
		previous_run_id = self._publish_previous_refresh()
		connector = FailingAccountsConnector(101, {}, account_pages={1: _account_page(0, 100)})
		set_symbol_connector(self.puller, connector)

		# Act:
		with self.assertRaisesRegex(RuntimeError, 'page 2 failed'):
			asyncio.run(self.puller.refresh_accounts())

		# Assert:
		self.assertEqual([
			ACCOUNT_REFRESH_PATH,
			f'{ACCOUNT_REFRESH_PATH}&offset=id-99'
		], _account_refresh_paths(connector))
		self._assert_refresh_failed(previous_run_id, 'page 2 failed', 1)
		self.assertEqual(100, self._count_refresh_snapshots_at_height(101))

	def _publish_previous_refresh(self):
		connector = FakeConnector(10, {}, account_pages={1: [create_account_item()]})
		set_symbol_connector(self.puller, connector)
		asyncio.run(self.puller.refresh_accounts())
		return self.puller.symbol_db.get_account_refresh_state()['last_successful_run_id']

	def _assert_refresh_failed(self, previous_run_id, expected_error, expected_last_scanned_page):
		state = self.puller.symbol_db.get_account_refresh_state()
		self.assertEqual(
			('unhealthy', expected_error, expected_last_scanned_page),
			(state['status'], state['last_error'], state['last_scanned_page']))
		self.assertEqual(
			(previous_run_id, previous_run_id, previous_run_id),
			(state['last_successful_run_id'], state['valid_run_id'], state['height_ready_run_id']))
		self.assertEqual(
			[(bytes.fromhex(BENEFICIARY_ADDRESS), 0)],
			self._fetch_refresh_search_order(state['last_successful_run_id']))

	def _count_refresh_snapshots_at_height(self, snapshot_height):
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'SELECT COUNT(*) FROM symbol_account_refresh_accounts WHERE snapshot_height = %s',
			(snapshot_height,))
		return cursor.fetchone()[0]

	def _create_current_account_row(self, address_hex=BENEFICIARY_ADDRESS, **overrides):
		return create_account_row(
			create_account_item(address_hex, **overrides),
			self.puller.symbol_facade.network,
			1,
			NATIVE_MOSAIC_ID,
			6)

	def _create_block_row(self, height, beneficiary_address, timestamp):
		return create_block_row(
			create_node_block(height, beneficiaryAddress=beneficiary_address),
			0,
			self.puller.symbol_facade.network
		) | {'timestamp': timestamp}
