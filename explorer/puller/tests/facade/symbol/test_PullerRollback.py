# pylint: disable=duplicate-code,too-many-lines
import asyncio

from common.tests.AccountRefreshTestUtils import seed_account_refresh_state
from psycopg2 import Error as PsycopgError
from symbolchain.CryptoTypes import PublicKey
from symbolchain.sc import AccountRestrictionFlags, LockHashAlgorithm, TransactionType
from symbolchain.symbol.Network import Address

from puller.facade.SymbolPuller import SymbolRollbackError
from puller.model.symbol.Account import create_account_row
from puller.model.symbol.Block import create_block_row
from puller.model.symbol.Lock import create_hash_lock_row, create_secret_lock_row, create_secret_lock_search_key
from puller.model.symbol.MosaicRestriction import MosaicRestrictionEntryType, MosaicRestrictionKey, create_mosaic_restriction_row
from puller.model.symbol.Receipt import create_receipt_rows
from puller.model.symbol.Transaction import TRANSACTION_TYPE_LABELS, create_transaction_row
from tests.test.SymbolAccountRestrictionTestUtils import (
	account_restriction_path,
	create_account_restriction_item,
	create_expected_restriction_row,
	fetch_account_restriction_rows
)
from tests.test.SymbolDatabaseTestUtils import fetch_full_block_state, fetch_normalized_sync_state, fetch_sync_observations
from tests.test.SymbolLockTestUtils import create_secret_lock_item
from tests.test.SymbolMetadataTestUtils import create_expected_metadata_row, create_metadata_item, fetch_metadata_rows, metadata_path
from tests.test.SymbolMosaicTestUtils import (
	create_expected_mosaic_row,
	create_mosaic_item,
	create_persisted_mosaic_state,
	fetch_mosaic_state
)
from tests.test.SymbolNamespaceTestUtils import (
	NAMESPACE_ROOT_ID,
	NAMESPACE_SUB_ID,
	NAMESPACE_SUB_SUB_ID,
	create_namespace_item,
	fetch_namespace_state,
	seed_namespace
)

from ...test.SymbolTestConstants import BENEFICIARY_ADDRESS, RECIPIENT_ADDRESS, SIGNER_ADDRESS
from ...test.SymbolTransactionTestUtils import create_transaction_entry
from .puller_test_utils import (
	NATIVE_MOSAIC_DIVISIBILITY,
	NATIVE_MOSAIC_ID,
	ChainInfoOverrideConnector,
	DelegatingSymbolDatabase,
	FakeConnector,
	SymbolPullerTestBase,
	create_account_item,
	create_amount_statement_item,
	create_chain_info,
	create_node_block,
	create_node_transaction,
	create_sync_state,
	create_transaction_page,
	set_symbol_connector,
	statement_path,
	transaction_path
)


class FailingBlockHashRangeCursor:
	"""Raises a real PostgreSQL error during one saved-block range read."""

	def __init__(self, cursor, connection):
		self._cursor = cursor
		self._connection = connection

	def execute(self, query, variables=None):
		if self._connection.fail_range_read and 'SELECT height, hash' in query:
			self._connection.fail_range_read = False
			try:
				self._cursor.execute('SELECT 1 / 0')
			except PsycopgError as exception:
				self._connection.range_error = exception
				raise

		if self._connection.fail_status_write and (
			'INSERT INTO symbol_sync_state' in query or 'UPDATE symbol_sync_state' in query):
			self._connection.fail_status_write = False
			try:
				self._cursor.execute('SELECT 1 / 0')
			except PsycopgError as exception:
				self._connection.status_error = exception
				raise

		return self._cursor.execute(query, variables)

	def __getattr__(self, name):
		return getattr(self._cursor, name)


class FailingBlockHashRangeConnection:
	"""Delegates to the same PostgreSQL connection after the injected SQL failure."""

	def __init__(self, connection, fail_status_write=False):
		self._connection = connection
		self.fail_range_read = True
		self.fail_status_write = fail_status_write
		self.range_error = None
		self.status_error = None

	def cursor(self, *args, **kwargs):
		return FailingBlockHashRangeCursor(self._connection.cursor(*args, **kwargs), self)

	def __getattr__(self, name):
		return getattr(self._connection, name)


class SymbolPullerRollbackTest(SymbolPullerTestBase):  # pylint: disable=too-many-public-methods
	def _seed_block_range_read_failure(self):
		"""Seeds saved fork history and a current account before a range-read failure."""

		database = self.puller.symbol_db
		self._seed_blocks(database, [1, 2, 3], {2: 'D' * 64})
		database.upsert_transactions_for_height(2, [create_transaction_entry(
			2,
			'range-read-failure',
			signer_address=bytes.fromhex(BENEFICIARY_ADDRESS),
			address_rows=[{'address': bytes.fromhex(BENEFICIARY_ADDRESS), 'role': 'signer'}])])
		database.upsert_receipts_for_height(2, [{
			'height': 2,
			'receipt_type': 'harvestFee',
			'receipt_group': 'balanceChange',
			'version': 1,
			'source_primary_id': 2,
			'source_secondary_id': 0,
			'sender_address': None,
			'recipient_address': None,
			'target_address': bytes.fromhex(BENEFICIARY_ADDRESS),
			'mosaic_id': NATIVE_MOSAIC_ID,
			'amount': 17,
			'artifact_id': None,
			'raw_payload': {'amount': '17'}
		}], 0)
		account_row, mosaic_rows = create_account_row(
			create_account_item(BENEFICIARY_ADDRESS), self.puller.symbol_facade.network, 2, NATIVE_MOSAIC_ID, 6)
		database.upsert_account_current_state(account_row, mosaic_rows)
		seed_account_refresh_state(database, {
			'status': 'healthy', 'last_successful_run_id': 'range-read-failure', 'last_completed_height': 3
		})
		database.upsert_sync_state(create_sync_state())
		replacement_block = create_node_block(2)
		connector = self._create_rollback_connector(
			3,
			{1: [replacement_block, create_node_block(3)]},
			{2: replacement_block})
		set_symbol_connector(self.puller, connector)

		return database, connector

	def test_sync_block_headers_rolls_back_failed_saved_hash_range_read_and_retries_on_same_connection(self):
		# Arrange:
		database, connector = self._seed_block_range_read_failure()
		before_state = self._fetch_complete_batch_state()
		before_sync_state = before_state.pop('symbol_sync_state')[0][0]
		original_connection = database.connection
		cursor = original_connection.cursor()
		cursor.execute('SELECT pg_backend_pid()')
		backend_pid = cursor.fetchone()[0]
		failing_connection = FailingBlockHashRangeConnection(original_connection)
		database.connection = failing_connection

		try:
			# Act:
			with self.assertRaises(SymbolRollbackError) as exception_context:
				asyncio.run(self.puller.sync_block_headers())

			# Assert:
			self.assertIs(failing_connection.range_error, exception_context.exception.__cause__)
			after_state = self._fetch_complete_batch_state()
			after_sync_state = after_state.pop('symbol_sync_state')[0][0]
			self.assertEqual(before_state, after_state)
			self.assertEqual('unhealthy', after_sync_state['status'])
			self.assertEqual(before_sync_state['finalized_height'], after_sync_state['finalized_height'])
			self.assertEqual(before_sync_state['finalized_hash'], after_sync_state['finalized_hash'])
			self.assertEqual(before_sync_state['last_synced_height'], after_sync_state['last_synced_height'])
			self.assertEqual(before_sync_state['last_synced_block_hash'], after_sync_state['last_synced_block_hash'])
			self.assertEqual(before_sync_state['dirty_state_from_height'], after_sync_state['dirty_state_from_height'])
			self.assertEqual([], [path for path in connector.paths if path.startswith('blocks?pageSize=')])

			# Act: the failed cursor has been rolled back, so this is the same PostgreSQL session.
			asyncio.run(self.puller.sync_block_headers())

			# Assert:
			self.assertEqual('healthy', database.get_sync_state()['status'])
			self.assertEqual(bytes.fromhex(f'{2:064X}'), self._fetch_block_hash(database, 2))
			self.assertEqual([1, 2, 3], self._fetch_block_heights(database))
			cursor.execute('SELECT pg_backend_pid()')
			self.assertEqual(backend_pid, cursor.fetchone()[0])
		finally:
			original_connection.rollback()
			database.connection = original_connection

	def test_sync_block_headers_keeps_original_range_sql_error_when_unhealthy_write_fails(self):
		# Arrange:
		database, connector = self._seed_block_range_read_failure()
		before_state = self._fetch_complete_batch_state()
		original_connection = database.connection
		failing_connection = FailingBlockHashRangeConnection(original_connection, fail_status_write=True)
		database.connection = failing_connection

		try:
			# Act:
			with self.assertRaises(SymbolRollbackError) as exception_context:
				asyncio.run(self.puller.sync_block_headers())

			# Assert:
			self.assertIs(failing_connection.range_error, exception_context.exception.__cause__)
			self.assertIsNotNone(failing_connection.status_error)
			self.assertEqual([], [path for path in connector.paths if path.startswith('blocks?pageSize=')])
			original_connection.rollback()
			self.assertEqual(before_state, self._fetch_complete_batch_state())
		finally:
			original_connection.rollback()
			database.connection = original_connection

	def test_sync_block_headers_rejects_conflicting_finalized_hash_above_saved_fork_before_deletion(self):
		# Arrange:
		database, _ = self._seed_block_range_read_failure()
		before_state = self._fetch_complete_batch_state()
		before_sync_state = before_state.pop('symbol_sync_state')[0][0]
		replacement_block = create_node_block(2)
		connector = ChainInfoOverrideConnector(
			5,
			{1: [replacement_block, create_node_block(3), create_node_block(4), create_node_block(5)]},
			block_by_height={
				1: create_node_block(1),
				2: replacement_block,
				3: create_node_block(3),
				4: create_node_block(4),
				5: create_node_block(5)
			},
			finalized_height=5,
			finalized_fields={'hash': 'A' * 64})
		set_symbol_connector(self.puller, connector)

		# Act:
		with self.assertRaisesRegex(SymbolRollbackError, 'finalized block hash does not match chain info'):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		after_state = self._fetch_complete_batch_state()
		after_sync_state = after_state.pop('symbol_sync_state')[0][0]
		self.assertEqual(before_state, after_state)
		self.assertEqual('unhealthy', after_sync_state['status'])
		self.assertEqual(before_sync_state['finalized_height'], after_sync_state['finalized_height'])
		self.assertEqual(before_sync_state['finalized_hash'], after_sync_state['finalized_hash'])
		self.assertEqual(before_sync_state['last_synced_height'], after_sync_state['last_synced_height'])
		self.assertEqual(before_sync_state['last_synced_block_hash'], after_sync_state['last_synced_block_hash'])
		self.assertEqual(before_sync_state['dirty_state_from_height'], after_sync_state['dirty_state_from_height'])
		self.assertEqual([1, 2, 3], self._fetch_block_heights(database))
		self.assertEqual(1, connector.paths.count('blocks/5'))
		self.assertEqual([], [path for path in connector.paths if path.startswith('blocks?pageSize=')])

	@staticmethod
	def _create_rollback_connector(chain_height, pages, *args, **kwargs):
		# Each rollback scenario starts from a saved height-1 finalized anchor.
		block_by_height = args[0] if args else kwargs.pop('block_by_height', None)
		block_by_height = {1: create_node_block(1), **(block_by_height or {})}
		return FakeConnector(chain_height, pages, block_by_height, *args[1:], **kwargs)

	def _fetch_namespace_rows(self):
		cursor = self.puller.symbol_db.connection.cursor()
		cursor.execute(
			'''
			SELECT namespace_id, full_name, updated_at_height
			FROM symbol_namespaces
			ORDER BY namespace_id
			''')
		namespace_rows = cursor.fetchall()
		cursor.execute(
			'''
			SELECT artifact_type, artifact_id, name, updated_at_height
			FROM symbol_alias_names
			ORDER BY artifact_type, artifact_id, name
			''')

		return namespace_rows, cursor.fetchall()

	def _seed_transaction_metadata_rollback(self, transaction_type, body, mosaic_rows, metadata_item):
		metadata_type_number = metadata_item['metadataEntry']['metadataType']
		metadata_type = {0: 'account', 1: 'mosaic', 2: 'namespace'}[metadata_type_number]
		target_id = metadata_item['metadataEntry']['targetId'].upper() if 'account' != metadata_type else None
		metadata_key_path = metadata_path(
			metadata_type_number,
			target_id,
			source_address=SIGNER_ADDRESS,
			target_address=RECIPIENT_ADDRESS,
			scoped_metadata_key=metadata_item['metadataEntry']['scopedMetadataKey'].upper())
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		self.puller.symbol_db.upsert_transactions_for_height(2, [create_transaction_entry(
			2,
			f'{metadata_type}-metadata-rollback',
			type=transaction_type,
			type_name=TRANSACTION_TYPE_LABELS[transaction_type],
			signer_address=bytes.fromhex(SIGNER_ADDRESS),
			target_address=bytes.fromhex(RECIPIENT_ADDRESS),
			body=body,
			mosaic_rows=mosaic_rows)])
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]},
			{2: create_node_block(2)},
			metadata_by_query={metadata_key_path: {'data': [metadata_item]}})
		set_symbol_connector(self.puller, connector)

		return connector, metadata_key_path

	def _assert_metadata_rollback_recovery(self, connector, metadata_key_path, expected_metadata_row):
		# Assert:
		self.assertEqual([expected_metadata_row], fetch_metadata_rows(self.puller.symbol_db))
		self.assertEqual(
			[metadata_key_path],
			[path for path in connector.paths if path.startswith('metadata?')])
		self.assertEqual(3, self.puller.symbol_db.get_sync_state()['last_synced_height'])

	def test_sync_block_headers_refreshes_namespace_state_at_or_above_rollback_height(self):
		# Arrange:
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		seed_namespace(
			self.puller.symbol_db,
			create_namespace_item(namespace_id='B95F1F8A96159516', root_id='B95F1F8A96159516'),
			{'B95F1F8A96159516': 'unaffected'},
			1)
		seed_namespace(self.puller.symbol_db, create_namespace_item(), {NAMESPACE_ROOT_ID: 'root'}, 2)
		seed_namespace(
			self.puller.symbol_db,
			create_namespace_item(NAMESPACE_SUB_ID, NAMESPACE_ROOT_ID, NAMESPACE_ROOT_ID),
			{NAMESPACE_ROOT_ID: 'root', NAMESPACE_SUB_ID: 'orphaned'},
			3)
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]},
			{2: create_node_block(2)},
			namespace_by_id={
				NAMESPACE_ROOT_ID: create_namespace_item(),
				NAMESPACE_SUB_ID: {
					'code': 'ResourceNotFound',
					'message': f'no resource exists with id {NAMESPACE_SUB_ID}'
				}
			},
			namespace_names={NAMESPACE_ROOT_ID: 'root'})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		namespace_rows, alias_rows = self._fetch_namespace_rows()
		self.assertEqual([
			(NAMESPACE_ROOT_ID, 'root', 1),
			('B95F1F8A96159516', 'unaffected', 1)
		], namespace_rows)
		self.assertEqual([
			('namespace', NAMESPACE_ROOT_ID, 'root', 1),
			('namespace', 'B95F1F8A96159516', 'unaffected', 1)
		], alias_rows)
		self._assert_namespace_requests(
			connector,
			[NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID],
			[{'namespaceIds': [NAMESPACE_ROOT_ID]}])

	def test_sync_block_headers_leaves_rollback_state_unchanged_when_namespace_fetch_fails(self):
		# Arrange:
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		seed_namespace(self.puller.symbol_db, create_namespace_item(), {NAMESPACE_ROOT_ID: 'root'}, 2)
		seed_namespace(
			self.puller.symbol_db,
			create_namespace_item(NAMESPACE_SUB_ID, NAMESPACE_ROOT_ID, NAMESPACE_ROOT_ID),
			{NAMESPACE_ROOT_ID: 'root', NAMESPACE_SUB_ID: 'child'},
			2)
		original_sync_state = self.puller.symbol_db.get_sync_state()
		original_namespace_rows = self._fetch_namespace_rows()
		connector = self._create_rollback_connector(
			3,
			{},
			{2: create_node_block(2)},
			namespace_by_id={
				NAMESPACE_ROOT_ID: create_namespace_item(),
				NAMESPACE_SUB_ID: RuntimeError('namespace fetch failed')})
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(RuntimeError, 'namespace fetch failed'):
			asyncio.run(self.puller.sync_block_headers())

		self.assertEqual([1, 2, 3], self._fetch_block_heights(self.puller.symbol_db))
		self.assertEqual(
			{**original_sync_state, 'status': 'unhealthy'},
			self.puller.symbol_db.get_sync_state())
		self.assertEqual(original_namespace_rows, self._fetch_namespace_rows())

	def test_sync_block_headers_refreshes_mosaics_at_or_above_rollback_height_and_deletes_fork_only_rows(self):
		# Arrange:
		before_fork_id = '0000000000000000'
		survivor_id = '0000000000000001'
		fork_only_id = '0000000000000002'
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		before_fork_item = create_mosaic_item(
			mosaic_id=before_fork_id,
			supply='111',
			item_id='000000000000000000000002')
		survivor_item = create_mosaic_item(
			mosaic_id=survivor_id,
			supply='222',
			item_id='000000000000000000000003')
		fork_only_item = create_mosaic_item(
			mosaic_id=fork_only_id,
			supply='333',
			item_id='000000000000000000000004')
		self.puller.symbol_db.upsert_mosaic(create_expected_mosaic_row(before_fork_item, 1))
		self.puller.symbol_db.upsert_mosaic(create_expected_mosaic_row(survivor_item, 2))
		self.puller.symbol_db.upsert_mosaic(create_expected_mosaic_row(fork_only_item, 3))
		canonical_survivor_item = create_mosaic_item(
			mosaic_id=survivor_id,
			supply='999',
			item_id='000000000000000000000005')
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]},
			{2: create_node_block(2)},
			mosaics_by_id={survivor_id: canonical_survivor_item, fork_only_id: None})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual([
			create_persisted_mosaic_state(create_expected_mosaic_row(before_fork_item, 1), []),
			create_persisted_mosaic_state(create_expected_mosaic_row(canonical_survivor_item, 1), [])
		], fetch_mosaic_state(self.puller.symbol_db))
		self.assertEqual(3, self.puller.symbol_db.get_sync_state()['last_synced_height'])
		self.assertEqual([{'mosaicIds': [survivor_id, fork_only_id]}], [
			payload for path, payload in connector.post_requests if 'mosaics' == path
		])
		self.assertEqual(1, connector.paths.count('mosaics'))
		self.assertEqual([f'mosaics/{fork_only_id}'], [
			path for path in connector.paths if path == f'mosaics/{fork_only_id}'
		])

	def test_sync_block_headers_leaves_rollback_state_unchanged_when_mosaic_fetch_fails(self):
		# Arrange:
		mosaic_id = '0000000000000001'
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		self.puller.symbol_db.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=mosaic_id), 2))
		seed_namespace(
			self.puller.symbol_db,
			create_namespace_item(alias={'type': 1, 'mosaicId': mosaic_id}),
			{NAMESPACE_ROOT_ID: 'root'},
			2)
		original_sync_state = self.puller.symbol_db.get_sync_state()
		original_mosaic_state = fetch_mosaic_state(self.puller.symbol_db)
		original_namespace_state = self._fetch_namespace_rows()
		connector = self._create_rollback_connector(
			3,
			{},
			{2: create_node_block(2)},
			namespace_by_id={NAMESPACE_ROOT_ID: create_namespace_item(alias={'type': 1, 'mosaicId': mosaic_id})},
			namespace_names={NAMESPACE_ROOT_ID: 'root'},
			mosaics_by_id={mosaic_id: RuntimeError('mosaic fetch failed')})
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(RuntimeError, 'mosaic fetch failed'):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual([1, 2, 3], self._fetch_block_heights(self.puller.symbol_db))
		self.assertEqual(
			{**original_sync_state, 'status': 'unhealthy'},
			self.puller.symbol_db.get_sync_state())
		self.assertEqual(original_mosaic_state, fetch_mosaic_state(self.puller.symbol_db))
		self.assertEqual(original_namespace_state, self._fetch_namespace_rows())

	def test_sync_block_headers_refreshes_metadata_at_or_above_rollback_height_and_deletes_fork_only_rows(self):
		# Arrange:
		mosaic_id = '72C0212E67A08BCE'
		before_fork_item = create_metadata_item(
			metadata_type=1,
			target_id=mosaic_id,
			composite_hash='11' * 32,
			scoped_metadata_key='0000000000000001',
			value='6265666F7265')
		survivor_item = create_metadata_item(
			metadata_type=1,
			target_id=mosaic_id,
			composite_hash='22' * 32,
			scoped_metadata_key='0000000000000002',
			value='6F6C64')
		fork_only_item = create_metadata_item(
			metadata_type=1,
			target_id=mosaic_id,
			composite_hash='33' * 32,
			scoped_metadata_key='0000000000000003',
			value='666F726B')
		canonical_survivor_item = create_metadata_item(
			metadata_type=1,
			target_id=mosaic_id,
			composite_hash='22' * 32,
			scoped_metadata_key='0000000000000002',
			value='6E6577',
			item_id='canonical-survivor-item-id')
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		self.puller.symbol_db.upsert_metadata(create_expected_metadata_row(
			before_fork_item, 1, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			scoped_metadata_key='0000000000000001', target_id=mosaic_id, value_hex='6265666F7265', value_utf8='before'))
		self.puller.symbol_db.upsert_metadata(create_expected_metadata_row(
			survivor_item, 2, composite_hash=bytes.fromhex('22' * 32), metadata_type='mosaic',
			scoped_metadata_key='0000000000000002', target_id=mosaic_id, value_hex='6F6C64', value_utf8='old'))
		self.puller.symbol_db.upsert_metadata(create_expected_metadata_row(
			fork_only_item, 3, composite_hash=bytes.fromhex('33' * 32), metadata_type='mosaic',
			scoped_metadata_key='0000000000000003', target_id=mosaic_id, value_hex='666F726B', value_utf8='fork'))
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]},
			{2: create_node_block(2)},
			metadata_by_query={
				metadata_path(1, mosaic_id, scoped_metadata_key='0000000000000002'): {
					'data': [canonical_survivor_item]},
				metadata_path(1, mosaic_id, scoped_metadata_key='0000000000000003'): {'data': []}})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		expected_rows = [
			create_expected_metadata_row(
				before_fork_item, 1, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
				scoped_metadata_key='0000000000000001', target_id=mosaic_id, value_hex='6265666F7265', value_utf8='before'),
			create_expected_metadata_row(
				canonical_survivor_item, 1, composite_hash=bytes.fromhex('22' * 32), metadata_type='mosaic',
				scoped_metadata_key='0000000000000002', target_id=mosaic_id, value_hex='6E6577', value_utf8='new')
		]
		self.assertEqual(expected_rows, fetch_metadata_rows(self.puller.symbol_db))
		metadata_paths = [path for path in connector.paths if path.startswith('metadata?')]
		self.assertEqual([
			metadata_path(1, mosaic_id, scoped_metadata_key='0000000000000002'),
			metadata_path(1, mosaic_id, scoped_metadata_key='0000000000000003')
		], metadata_paths)
		self.assertEqual(3, self.puller.symbol_db.get_sync_state()['last_synced_height'])

	def test_sync_block_headers_leaves_metadata_rollback_state_unchanged_when_metadata_fetch_fails(self):
		# Arrange:
		mosaic_id = '72C0212E67A08BCE'
		orphaned_namespace_item = create_namespace_item(
			alias={'type': 1, 'mosaicId': mosaic_id},
			owner_address=SIGNER_ADDRESS,
			end_height='5')
		canonical_namespace_item = create_namespace_item(
			alias={'type': 2, 'address': RECIPIENT_ADDRESS},
			owner_address=RECIPIENT_ADDRESS,
			end_height='50')
		orphaned_mosaic_item = create_mosaic_item(mosaic_id=mosaic_id, supply='222')
		canonical_mosaic_item = create_mosaic_item(
			mosaic_id=mosaic_id,
			owner_address=RECIPIENT_ADDRESS,
			supply='999')
		item = create_metadata_item(metadata_type=1, target_id=mosaic_id, value='6F6C64')
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		seed_namespace(
			self.puller.symbol_db,
			orphaned_namespace_item,
			{NAMESPACE_ROOT_ID: 'root'},
			2)
		self.puller.symbol_db.upsert_mosaic(create_expected_mosaic_row(orphaned_mosaic_item, 2))
		self.puller.symbol_db.upsert_metadata(create_expected_metadata_row(
			item, 2, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id=mosaic_id, value_hex='6F6C64', value_utf8='old'))
		self.puller.symbol_db.upsert_transactions_for_height(2, [create_transaction_entry(
			2,
			'metadata-rollback-fetch-failure',
			type=TransactionType.MOSAIC_METADATA.value,
			type_name=TRANSACTION_TYPE_LABELS[TransactionType.MOSAIC_METADATA.value],
			signer_address=bytes.fromhex(SIGNER_ADDRESS),
			target_address=bytes.fromhex(RECIPIENT_ADDRESS),
			body={
				'targetAddress': RECIPIENT_ADDRESS,
				'targetMosaicId': mosaic_id,
				'scopedMetadataKey': item['metadataEntry']['scopedMetadataKey']
			},
			mosaic_rows=[{
				'mosaic_id': mosaic_id,
				'amount': 0,
				'role': 'metadata_target',
				'position': 0
			}])])
		original_block_state = fetch_full_block_state(self.puller.symbol_db)
		original_sync_state = fetch_normalized_sync_state(self.puller.symbol_db)
		original_namespace_state = fetch_namespace_state(self.puller.symbol_db.connection)
		original_mosaic_state = fetch_mosaic_state(self.puller.symbol_db)
		original_metadata_rows = fetch_metadata_rows(self.puller.symbol_db)
		original_transaction_rows = self._fetch_transaction_rows(self.puller.symbol_db)
		original_transaction_mosaic_rows = self._fetch_transaction_mosaic_rows(self.puller.symbol_db)
		self.assertEqual(1, len(original_namespace_state[0]))
		self.assertEqual(1, len(original_mosaic_state))
		self.assertEqual(1, len(original_metadata_rows))
		connector = self._create_rollback_connector(
			3,
			{},
			{2: create_node_block(2)},
			namespace_by_id={NAMESPACE_ROOT_ID: canonical_namespace_item},
			namespace_names={NAMESPACE_ROOT_ID: 'root'},
			mosaics_by_id={mosaic_id: canonical_mosaic_item},
			metadata_by_query={metadata_path(1, mosaic_id): RuntimeError('metadata fetch failed')})
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(RuntimeError, 'metadata fetch failed'):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual(original_block_state, fetch_full_block_state(self.puller.symbol_db))
		self.assertEqual(
			{**original_sync_state, 'status': 'unhealthy'},
			fetch_normalized_sync_state(self.puller.symbol_db))
		self.assertEqual(original_namespace_state, fetch_namespace_state(self.puller.symbol_db.connection))
		self.assertEqual(original_mosaic_state, fetch_mosaic_state(self.puller.symbol_db))
		self.assertEqual(original_metadata_rows, fetch_metadata_rows(self.puller.symbol_db))
		self.assertEqual(original_transaction_rows, self._fetch_transaction_rows(self.puller.symbol_db))
		self.assertEqual(original_transaction_mosaic_rows, self._fetch_transaction_mosaic_rows(self.puller.symbol_db))
		self.assertEqual([
			f'namespaces/{NAMESPACE_ROOT_ID}',
			'namespaces/names',
			'mosaics',
			metadata_path(1, mosaic_id)
		], [
			path for path in connector.paths
			if path in (f'namespaces/{NAMESPACE_ROOT_ID}', 'namespaces/names', 'mosaics') or path.startswith('metadata?')
		])
		self.assertEqual([{'namespaceIds': [NAMESPACE_ROOT_ID]}], [
			payload for path, payload in connector.post_requests if 'namespaces/names' == path])
		self.assertEqual([{'mosaicIds': [mosaic_id]}], [
			payload for path, payload in connector.post_requests if 'mosaics' == path])

	def test_sync_block_headers_recovers_orphaned_account_metadata_from_confirmed_transaction(self):
		# Arrange:
		metadata_item = create_metadata_item(
			metadata_type=0,
			composite_hash='44' * 32,
			scoped_metadata_key='abcdef0123456789',
			value='7265636F7665726564',
			target_address=RECIPIENT_ADDRESS,
			item_id='account-metadata-recovered')
		connector, metadata_key_path = self._seed_transaction_metadata_rollback(
			TransactionType.ACCOUNT_METADATA.value,
			{'targetAddress': 'unresolved-address', 'scopedMetadataKey': 'abcdef0123456789'},
			[],
			metadata_item)
		expected_metadata_row = create_expected_metadata_row(
			metadata_item,
			1,
			composite_hash=bytes.fromhex('44' * 32),
			metadata_type='account',
			target_id=None,
			scoped_metadata_key='ABCDEF0123456789',
			value_hex='7265636F7665726564',
			value_utf8='recovered')

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self._assert_metadata_rollback_recovery(connector, metadata_key_path, expected_metadata_row)

	def test_sync_block_headers_recovers_orphaned_namespace_metadata_from_confirmed_transaction(self):
		# Arrange:
		metadata_item = create_metadata_item(
			metadata_type=2,
			target_id='a95f1f8a96159516',
			scoped_metadata_key='0000000000000010',
			source_address=SIGNER_ADDRESS.lower())
		connector, metadata_key_path = self._seed_transaction_metadata_rollback(
			TransactionType.NAMESPACE_METADATA.value,
			{
				'targetAddress': 'unresolved-address',
				'targetNamespaceId': 'a95f1f8a96159516',
				'scopedMetadataKey': '0000000000000010'
			},
			[],
			metadata_item)
		expected_metadata_row = create_expected_metadata_row(
			metadata_item,
			1,
			composite_hash=bytes.fromhex('11' * 32),
			metadata_type='namespace',
			target_id='A95F1F8A96159516',
			scoped_metadata_key='0000000000000010',
			value_utf8='hello')

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self._assert_metadata_rollback_recovery(connector, metadata_key_path, expected_metadata_row)

	def test_sync_block_headers_recovers_orphaned_resolved_alias_mosaic_metadata_from_relation(self):
		# Arrange:
		metadata_item = create_metadata_item(
			metadata_type=1,
			target_id='72c0212e67a08bce',
			scoped_metadata_key='0000000000000011',
			source_address=SIGNER_ADDRESS.lower())
		connector, metadata_key_path = self._seed_transaction_metadata_rollback(
			TransactionType.MOSAIC_METADATA.value,
			{
				'targetAddress': 'unresolved-address-alias',
				'targetMosaicId': 'a95f1f8a96159516',
				'scopedMetadataKey': '0000000000000011'
			},
			[{
				'mosaic_id': '72c0212e67a08bce',
				'amount': 0,
				'role': 'metadata_target',
				'position': 0
			}],
			metadata_item)
		expected_metadata_row = create_expected_metadata_row(
			metadata_item,
			1,
			composite_hash=bytes.fromhex('11' * 32),
			metadata_type='mosaic',
			target_id='72C0212E67A08BCE',
			scoped_metadata_key='0000000000000011',
			value_utf8='hello')

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self._assert_metadata_rollback_recovery(connector, metadata_key_path, expected_metadata_row)

	def test_sync_block_headers_recovers_orphaned_direct_mosaic_metadata_from_relation(self):
		# Arrange:
		metadata_item = create_metadata_item(
			metadata_type=1,
			target_id='72c0212e67a08bce',
			scoped_metadata_key='0000000000000012',
			source_address=SIGNER_ADDRESS.lower())
		connector, metadata_key_path = self._seed_transaction_metadata_rollback(
			TransactionType.MOSAIC_METADATA.value,
			{
				'targetAddress': RECIPIENT_ADDRESS,
				'targetMosaicId': '72c0212e67a08bce',
				'scopedMetadataKey': '0000000000000012'
			},
			[{
				'mosaic_id': '72c0212e67a08bce',
				'amount': 0,
				'role': 'metadata_target',
				'position': 0
			}],
			metadata_item)
		expected_metadata_row = create_expected_metadata_row(
			metadata_item,
			1,
			composite_hash=bytes.fromhex('11' * 32),
			metadata_type='mosaic',
			target_id='72C0212E67A08BCE',
			scoped_metadata_key='0000000000000012',
			value_utf8='hello')

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self._assert_metadata_rollback_recovery(connector, metadata_key_path, expected_metadata_row)

	def test_sync_block_headers_deduplicates_current_and_transaction_metadata_keys_after_canonicalization(self):
		# Arrange:
		resolved_mosaic_id = '72C0212E67A08BCE'
		metadata_item = create_metadata_item(
			metadata_type=1,
			target_id=resolved_mosaic_id.lower(),
			scoped_metadata_key='abcdef0123456789',
			source_address=SIGNER_ADDRESS.lower())
		connector, metadata_key_path = self._seed_transaction_metadata_rollback(
			TransactionType.MOSAIC_METADATA.value,
			{
				'targetAddress': 'unresolved-address',
				'targetMosaicId': 'a95f1f8a96159516',
				'scopedMetadataKey': 'abcdef0123456789'
			},
			[{
				'mosaic_id': resolved_mosaic_id,
				'amount': 0,
				'role': 'metadata_target',
				'position': 0
			}],
			metadata_item)
		current_item = create_metadata_item(
			metadata_type=1,
			target_id=resolved_mosaic_id,
			scoped_metadata_key='ABCDEF0123456789',
			source_address=SIGNER_ADDRESS,
			value='7374616C65')
		self.puller.symbol_db.upsert_metadata(create_expected_metadata_row(
			current_item, 2, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id=resolved_mosaic_id, scoped_metadata_key='ABCDEF0123456789',
			value_hex='7374616C65', value_utf8='stale'))
		current_keys = self.puller.symbol_db.get_metadata_keys_updated_from_height(2)
		confirmed_keys = self.puller.symbol_db.get_confirmed_metadata_keys_since(2)
		expected_metadata_row = create_expected_metadata_row(
			metadata_item, 1, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id=resolved_mosaic_id, scoped_metadata_key='ABCDEF0123456789', value_utf8='hello')

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual(1, len(current_keys))
		self.assertEqual(current_keys, confirmed_keys)
		self._assert_metadata_rollback_recovery(connector, metadata_key_path, expected_metadata_row)

	def test_sync_block_headers_deduplicates_namespace_metadata_keys_after_canonicalization(self):
		# Arrange:
		namespace_id = 'A95F1F8A96159516'
		metadata_item = create_metadata_item(
			metadata_type=2,
			target_id=namespace_id.lower(),
			scoped_metadata_key='abcdef0123456789',
			source_address=SIGNER_ADDRESS.lower())
		connector, metadata_key_path = self._seed_transaction_metadata_rollback(
			TransactionType.NAMESPACE_METADATA.value,
			{
				'targetAddress': 'unresolved-address',
				'targetNamespaceId': namespace_id.lower(),
				'scopedMetadataKey': 'abcdef0123456789'
			},
			[],
			metadata_item)
		current_item = create_metadata_item(
			metadata_type=2,
			target_id=namespace_id,
			scoped_metadata_key='ABCDEF0123456789',
			source_address=SIGNER_ADDRESS,
			value='7374616C65')
		self.puller.symbol_db.upsert_metadata(create_expected_metadata_row(
			current_item, 2, composite_hash=bytes.fromhex('11' * 32), metadata_type='namespace',
			target_id=namespace_id, scoped_metadata_key='ABCDEF0123456789',
			value_hex='7374616C65', value_utf8='stale'))
		current_keys = self.puller.symbol_db.get_metadata_keys_updated_from_height(2)
		confirmed_keys = self.puller.symbol_db.get_confirmed_metadata_keys_since(2)
		expected_metadata_row = create_expected_metadata_row(
			metadata_item, 1, composite_hash=bytes.fromhex('11' * 32), metadata_type='namespace',
			target_id=namespace_id, scoped_metadata_key='ABCDEF0123456789', value_utf8='hello')

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual(1, len(current_keys))
		self.assertEqual(current_keys, confirmed_keys)
		self._assert_metadata_rollback_recovery(connector, metadata_key_path, expected_metadata_row)

	def test_sync_block_headers_refreshes_orphaned_namespace_state_to_canonical_state_during_rollback(self):
		# Arrange:
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		orphaned_root_item = create_namespace_item(
			alias={'type': 1, 'mosaicId': NATIVE_MOSAIC_ID},
			end_height='5')
		orphaned_child_item = create_namespace_item(
			NAMESPACE_SUB_ID,
			NAMESPACE_ROOT_ID,
			NAMESPACE_ROOT_ID,
			alias={'type': 2, 'address': BENEFICIARY_ADDRESS},
			level_ids=[NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID],
			end_height='5')
		orphaned_grandchild_item = create_namespace_item(
			NAMESPACE_SUB_SUB_ID,
			NAMESPACE_ROOT_ID,
			NAMESPACE_SUB_ID,
			alias={'type': 1, 'mosaicId': '6BED913FA20223F8'},
			level_ids=[NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID, NAMESPACE_SUB_SUB_ID],
			end_height='5')
		canonical_root_item = create_namespace_item(end_height='50')
		canonical_child_item = create_namespace_item(
			NAMESPACE_SUB_ID,
			NAMESPACE_ROOT_ID,
			NAMESPACE_ROOT_ID,
			alias={'type': 1, 'mosaicId': NATIVE_MOSAIC_ID},
			level_ids=[NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID],
			end_height='50')
		canonical_grandchild_item = create_namespace_item(
			NAMESPACE_SUB_SUB_ID,
			NAMESPACE_ROOT_ID,
			NAMESPACE_SUB_ID,
			alias={'type': 2, 'address': BENEFICIARY_ADDRESS},
			level_ids=[NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID, NAMESPACE_SUB_SUB_ID],
			end_height='50')
		unaffected_item = create_namespace_item(
			namespace_id='B95F1F8A96159516',
			root_id='B95F1F8A96159516',
			alias={'type': 1, 'mosaicId': '6BED913FA20223F8'})
		seed_namespace(self.puller.symbol_db, orphaned_root_item, {NAMESPACE_ROOT_ID: 'root'}, 2)
		seed_namespace(
			self.puller.symbol_db,
			orphaned_child_item,
			{NAMESPACE_ROOT_ID: 'root', NAMESPACE_SUB_ID: 'child'},
			2)
		seed_namespace(
			self.puller.symbol_db,
			orphaned_grandchild_item,
			{NAMESPACE_ROOT_ID: 'root', NAMESPACE_SUB_ID: 'child', NAMESPACE_SUB_SUB_ID: 'grandchild'},
			2)
		seed_namespace(
			self.puller.symbol_db,
			unaffected_item,
			{'B95F1F8A96159516': 'unaffected'},
			1)
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]},
			{2: create_node_block(2)},
			namespace_by_id={
				NAMESPACE_ROOT_ID: canonical_root_item,
				NAMESPACE_SUB_ID: canonical_child_item,
				NAMESPACE_SUB_SUB_ID: canonical_grandchild_item},
			namespace_names={
				NAMESPACE_ROOT_ID: 'root',
				NAMESPACE_SUB_ID: 'child',
				NAMESPACE_SUB_SUB_ID: 'grandchild'})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		namespace_rows, alias_rows = fetch_namespace_state(self.puller.symbol_db.connection)
		self.assertEqual([
			(NAMESPACE_ROOT_ID, None, NAMESPACE_ROOT_ID, 'root', 'root', 1, 'root',
				BENEFICIARY_ADDRESS.lower(), 1, 50, 'none', None, None, canonical_root_item, 1),
			('B95F1F8A96159516', None, 'B95F1F8A96159516', 'unaffected', 'unaffected', 1, 'root',
				BENEFICIARY_ADDRESS.lower(), 1, None, 'mosaic', '6BED913FA20223F8', None, unaffected_item, 1),
			(NAMESPACE_SUB_SUB_ID, NAMESPACE_SUB_ID, NAMESPACE_ROOT_ID, 'grandchild', 'root.child.grandchild', 3, 'child',
				BENEFICIARY_ADDRESS.lower(), 1, 50, 'address', None, BENEFICIARY_ADDRESS.lower(), canonical_grandchild_item, 1),
			(NAMESPACE_SUB_ID, NAMESPACE_ROOT_ID, NAMESPACE_ROOT_ID, 'child', 'root.child', 2, 'child',
				BENEFICIARY_ADDRESS.lower(), 1, 50, 'mosaic', NATIVE_MOSAIC_ID, None, canonical_child_item, 1)
		], namespace_rows)
		self.assertEqual([
			('mosaic', '6BED913FA20223F8', 'unaffected', 1),
			('mosaic', NATIVE_MOSAIC_ID, 'root.child', 1),
			('namespace', NAMESPACE_ROOT_ID, 'root', 1),
			('namespace', 'B95F1F8A96159516', 'unaffected', 1),
			('namespace', NAMESPACE_SUB_SUB_ID, 'root.child.grandchild', 1),
			('namespace', NAMESPACE_SUB_ID, 'root.child', 1),
			('account', str(Address.from_decoded_address_hex_string(BENEFICIARY_ADDRESS)), 'root.child.grandchild', 1)
		], alias_rows)
		self._assert_namespace_requests(
			connector,
			[NAMESPACE_ROOT_ID, NAMESPACE_SUB_SUB_ID, NAMESPACE_SUB_ID],
			[{'namespaceIds': [NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID, NAMESPACE_SUB_SUB_ID]}])

	def test_sync_block_headers_deletes_missing_descendants_during_rollback(self):
		# Arrange:
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		seed_namespace(self.puller.symbol_db, create_namespace_item(), {NAMESPACE_ROOT_ID: 'root'}, 2)
		seed_namespace(
			self.puller.symbol_db,
			create_namespace_item(NAMESPACE_SUB_ID, NAMESPACE_ROOT_ID, NAMESPACE_ROOT_ID),
			{NAMESPACE_ROOT_ID: 'root', NAMESPACE_SUB_ID: 'child'},
			2)
		seed_namespace(
			self.puller.symbol_db,
			create_namespace_item(
				NAMESPACE_SUB_SUB_ID,
				NAMESPACE_ROOT_ID,
				NAMESPACE_SUB_ID,
				level_ids=[NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID, NAMESPACE_SUB_SUB_ID]),
			{NAMESPACE_ROOT_ID: 'root', NAMESPACE_SUB_ID: 'child', NAMESPACE_SUB_SUB_ID: 'grandchild'},
			2)
		# The root remains on the canonical node; both known descendants explicitly return ResourceNotFound.
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]},
			{2: create_node_block(2)},
			namespace_by_id={
				NAMESPACE_ROOT_ID: create_namespace_item(),
				NAMESPACE_SUB_ID: {
					'code': 'ResourceNotFound',
					'message': f'no resource exists with id {NAMESPACE_SUB_ID}'
				},
				NAMESPACE_SUB_SUB_ID: {
					'code': 'ResourceNotFound',
					'message': f'no resource exists with id {NAMESPACE_SUB_SUB_ID}'
				}
			},
			namespace_names={NAMESPACE_ROOT_ID: 'root'})
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual([
			(NAMESPACE_ROOT_ID, 'root', 1)
		], self._fetch_namespace_rows()[0])
		self.assertEqual([
			('namespace', NAMESPACE_ROOT_ID, 'root', 1)
		], self._fetch_namespace_rows()[1])
		self._assert_namespace_requests(
			connector,
			[NAMESPACE_ROOT_ID, NAMESPACE_SUB_SUB_ID, NAMESPACE_SUB_ID],
			[{'namespaceIds': [NAMESPACE_ROOT_ID]}])

	@staticmethod
	def _fetch_transaction_rows(database):
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT height, hash
			FROM symbol_transactions
			ORDER BY height, id
			'''
		)

		return [(height, bytes(hash_value) if hash_value is not None else None) for height, hash_value in cursor.fetchall()]

	@staticmethod
	def _fetch_transaction_mosaic_rows(database):
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT mosaic_id, amount, role
			FROM symbol_transaction_mosaics
			ORDER BY mosaic_id, role
			'''
		)

		return cursor.fetchall()

	@staticmethod
	def _fetch_transaction_address_rows(database):
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT encode(address, 'hex'), role
			FROM symbol_transaction_addresses
			ORDER BY role, address
			'''
		)

		return cursor.fetchall()

	def test_sync_block_headers_repairs_shallow_unfinalized_rollback(self):
		# Arrange:
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]},
			{2: create_node_block(2)},
			mosaics_by_id={NATIVE_MOSAIC_ID: create_mosaic_item(NATIVE_MOSAIC_ID)},
			statement_pages={
				statement_path(2, 3): {
					'data': [
						create_amount_statement_item(2, 222),
						create_amount_statement_item(3, 333)
					]
				}
			}
		)
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()}
		)
		# amount=999 here is a stale value that must be replaced by the real amount=222
		# after repair — the full-list assertion below fails if this row survives.
		self.puller.symbol_db.upsert_receipts_for_height(2, [{
			'height': 2,
			'receipt_type': 'inflation',
			'receipt_group': 'inflation',
			'version': 1,
			'source_primary_id': 0,
			'source_secondary_id': 0,
			'sender_address': None,
			'recipient_address': None,
			'target_address': None,
			'mosaic_id': '72C0212E67A08BCE',
			'amount': 999,
			'artifact_id': None,
			'raw_payload': {'amount': '999'}
		}], 999)
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		block_heights = self._fetch_block_heights(self.puller.symbol_db)
		block_hash = self._fetch_block_hash(self.puller.symbol_db, 2)
		receipts = self._fetch_receipts(self.puller.symbol_db)
		sync_state = self.puller.symbol_db.get_sync_state()

		self.assertEqual([1, 2, 3], block_heights)
		self.assertEqual(
			bytes.fromhex(f'{2:064X}'),
			block_hash
		)
		self.assertEqual([
			(2, 'inflation', 'inflation', 2, 0, '72C0212E67A08BCE', 222),
			(3, 'inflation', 'inflation', 3, 0, '72C0212E67A08BCE', 333)
		], receipts)
		self.assertEqual('healthy', sync_state['status'])
		self.assertEqual(3, sync_state['last_synced_height'])

	def test_sync_block_headers_repairs_transaction_rows_on_shallow_unfinalized_rollback(self):
		# Arrange:
		replacement_transaction_hash = 'C' * 64
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2, transactions_count=1, total_transactions_count=1), create_node_block(3)]},
			{2: create_node_block(2)},
			transactions_by_path={
				transaction_path(2, 3): create_transaction_page([
					create_node_transaction(
						2,
						transaction_hash=replacement_transaction_hash,
						transaction_id='replacement-transaction'
					)
				])
			}
		)
		self._seed_blocks(
			self.puller.symbol_db,
			[1, 2, 3],
			{2: b'local mismatch'.hex()}
		)
		self.puller.symbol_db.upsert_transactions_for_height(2, [create_transaction_entry(
			2,
			'old-transaction',
			mosaic_rows=[{
				'mosaic_id': '1111111111111111',
				'amount': 10,
				'role': 'transfer',
				'position': 0
			}],
			address_rows=[{
				'address': bytes.fromhex(SIGNER_ADDRESS),
				'role': 'signer'
			}]
		)])
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		transaction_rows = self._fetch_transaction_rows(self.puller.symbol_db)
		mosaic_rows = self._fetch_transaction_mosaic_rows(self.puller.symbol_db)
		address_rows = self._fetch_transaction_address_rows(self.puller.symbol_db)

		self.assertEqual([
			(2, bytes.fromhex(replacement_transaction_hash))
		], transaction_rows)
		self.assertEqual([
			(NATIVE_MOSAIC_ID, 2000, 'transfer')
		], mosaic_rows)
		self.assertEqual([
			(SIGNER_ADDRESS.lower(), 'signer'),
			(RECIPIENT_ADDRESS.lower(), 'recipient')
		], address_rows)

	def _seed_account_restriction_fork(self, **sync_state_overrides):
		database = self.puller.symbol_db
		self._seed_blocks(database, [1, 2, 3], {2: 'D' * 64})
		database.upsert_sync_state(create_sync_state(**sync_state_overrides))
		return database

	def _connect_account_restriction_fork(self, responses_by_address):
		replacement_block = create_node_block(2)
		connector = self._create_rollback_connector(
			3,
			{1: [replacement_block, create_node_block(3)]},
			{2: replacement_block},
			account_restrictions_by_address={str(Address(address)): response for address, response in responses_by_address.items()})
		set_symbol_connector(self.puller, connector)
		return connector

	def test_sync_block_headers_restores_account_restrictions_at_the_fork_boundary(self):
		# Arrange:
		database = self._seed_account_restriction_fork()
		address = bytes.fromhex(SIGNER_ADDRESS)
		orphaned_item = create_account_restriction_item(address, [{
			'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.BLOCK).value,
			'values': [RECIPIENT_ADDRESS]
		}])
		canonical_item = create_account_restriction_item(address)
		database.replace_account_restriction(address, create_expected_restriction_row(address, orphaned_item, 2))
		connector = self._connect_account_restriction_fork({address: canonical_item})

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual([create_expected_restriction_row(address, canonical_item, 1)], fetch_account_restriction_rows(database))
		self.assertEqual(bytes.fromhex(f'{2:064X}'), self._fetch_block_hash(database, 2))
		self.assertEqual(3, database.get_sync_state()['last_synced_height'])
		self.assertEqual([account_restriction_path(address)], [
			path for path in connector.paths if path.startswith('restrictions/account/')])

	def test_sync_block_headers_unions_and_deduplicates_both_rollback_account_restriction_sources(self):
		# Arrange:
		database = self._seed_account_restriction_fork()
		row_only_address = self.puller.symbol_facade.network.public_key_to_address(PublicKey('01' * 32)).bytes
		both_sources_address = bytes.fromhex(SIGNER_ADDRESS)
		transaction_only_address = bytes.fromhex(RECIPIENT_ADDRESS)
		for address in (row_only_address, both_sources_address):
			item = create_account_restriction_item(address)
			database.replace_account_restriction(address, create_expected_restriction_row(address, item, 2))

		# The transaction-only signer represents an orphaned transaction that removed its last rule.
		tx_type = TransactionType.ACCOUNT_OPERATION_RESTRICTION.value
		database.upsert_transactions_for_height(2, [
			create_transaction_entry(
				2, f'account-restriction-{index}', type=tx_type,
				type_name=TRANSACTION_TYPE_LABELS[tx_type], signer_address=address)
			for index, address in enumerate((both_sources_address, transaction_only_address))
		])
		responses = {
			address: create_account_restriction_item(address, [{
				'restrictionFlags': AccountRestrictionFlags.MOSAIC_ID.value,
				'values': [NATIVE_MOSAIC_ID]
			}])
			for address in (row_only_address, both_sources_address, transaction_only_address)
		}
		connector = self._connect_account_restriction_fork(responses)
		row_addresses = database.get_account_restriction_addresses_updated_from_height(2)
		transaction_addresses = database.get_confirmed_account_restriction_addresses_since(2)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual(sorted([row_only_address, both_sources_address]), row_addresses)
		self.assertEqual(sorted([both_sources_address, transaction_only_address]), transaction_addresses)
		self.assertEqual(sorted(account_restriction_path(address) for address in responses), sorted(
			path for path in connector.paths if path.startswith('restrictions/account/')))
		self.assertEqual([
			create_expected_restriction_row(address, responses[address], 1) for address in sorted(responses)
		], fetch_account_restriction_rows(database))

	def test_sync_block_headers_deletes_orphaned_account_restrictions_when_node_reports_absence(self):
		# Arrange:
		database = self._seed_account_restriction_fork()
		address = bytes.fromhex(SIGNER_ADDRESS)
		unchanged_address = bytes.fromhex(RECIPIENT_ADDRESS)
		item = create_account_restriction_item(address)
		unchanged = create_expected_restriction_row(unchanged_address, create_account_restriction_item(unchanged_address), 1)
		database.replace_account_restriction(address, create_expected_restriction_row(address, item, 2))
		database.replace_account_restriction(unchanged_address, unchanged)
		connector = self._connect_account_restriction_fork({address: {'code': 'ResourceNotFound', 'message': 'No restriction state'}})

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self.assertEqual([unchanged], fetch_account_restriction_rows(database))
		self.assertEqual([account_restriction_path(address)], [
			path for path in connector.paths if path.startswith('restrictions/account/')])

	def test_sync_block_headers_retains_rollback_data_and_marks_unhealthy_when_account_restriction_fetch_fails(self):
		# Arrange:
		database = self._seed_account_restriction_fork(
			last_synced_height=2, last_synced_block_hash=bytes.fromhex('D' * 64), dirty_state_from_height=3)
		address = bytes.fromhex(SIGNER_ADDRESS)
		item = create_account_restriction_item(address)
		database.replace_account_restriction(address, create_expected_restriction_row(address, item, 2))
		before = self._capture_preserved_state()
		# The response has the correct wrapper and address, but no restriction rule to store.
		connector = self._connect_account_restriction_fork({address: create_account_restriction_item(address, [])})

		# Act:
		with self.assertRaisesRegex(ValueError, 'Invalid Symbol account restriction restrictions'):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self._assert_preserved_state(before, {**before.sync_state, 'status': 'unhealthy'})
		self.assertEqual([account_restriction_path(address)], [
			path for path in connector.paths if path.startswith('restrictions/account/')])
		self.assertEqual([], [path for path in connector.paths if path.startswith('blocks?pageSize=')])

	def test_sync_block_headers_keeps_transaction_rows_idempotent_when_restarted(self):
		# Arrange:
		connector = self._create_rollback_connector(
			3,
			{1: [
				create_node_block(2, transactions_count=1, total_transactions_count=1),
				create_node_block(3, transactions_count=1, total_transactions_count=1)
			]},
			{
				2: create_node_block(2),
				3: create_node_block(3)
			},
			transactions_by_path={
				transaction_path(2, 3): create_transaction_page([
					create_node_transaction(2, transaction_id='transaction-2'),
					create_node_transaction(3, transaction_id='transaction-3')
				])
			}
		)
		self._seed_blocks(self.puller.symbol_db, [1])
		self.puller.symbol_db.upsert_sync_state(create_sync_state(
			chain_height=1,
			last_synced_height=1,
			last_synced_block_hash=bytes.fromhex(f'{1:064X}')
		))
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())
		first_sync_rows = self._fetch_transaction_rows(self.puller.symbol_db)
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		second_sync_rows = self._fetch_transaction_rows(self.puller.symbol_db)

		self.assertEqual([
			(2, bytes.fromhex(f'{2:064X}')),
			(3, bytes.fromhex(f'{3:064X}'))
		], first_sync_rows)
		self.assertEqual(first_sync_rows, second_sync_rows)

	def test_sync_block_headers_marks_deep_finalized_mismatch_unhealthy(self):
		# Arrange:
		connector = self._create_rollback_connector(3, {})
		self._seed_blocks(self.puller.symbol_db, [1], {1: b'local mismatch'.hex()})
		self.puller.symbol_db.upsert_sync_state(create_sync_state(
			finalized_hash=b'old finalized'
		))
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(
			SymbolRollbackError,
			'Recorded finalized anchor is missing or inconsistent in local database'
		):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		sync_state = self.puller.symbol_db.get_sync_state()

		self.assertEqual('unhealthy', sync_state['status'])

	def test_sync_block_headers_marks_missing_finalized_block_unhealthy(self):
		# Arrange:
		connector = self._create_rollback_connector(3, {})
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(
			SymbolRollbackError,
			'Recorded finalized anchor is missing or inconsistent in local database'
		):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		sync_state = self.puller.symbol_db.get_sync_state()

		self.assertEqual('unhealthy', sync_state['status'])
		self.assertEqual(
			bytes.fromhex(f'{1:064X}'),
			bytes(sync_state['finalized_hash'])
		)

	def test_sync_block_headers_keeps_watermark_when_no_new_pages_exist(
		self
	):
		# Arrange:
		connector = self._create_rollback_connector(
			3,
			{},
			{2: create_node_block(2), 3: create_node_block(3)},
			finalized_height=3
		)
		self._seed_blocks(self.puller.symbol_db, [1, 2, 3])
		self.puller.symbol_db.upsert_sync_state(create_sync_state(
			finalized_height=3,
			finalized_hash=bytes.fromhex(f'{3:064X}')
		))
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		sync_state = self.puller.symbol_db.get_sync_state()

		self.assertEqual(3, sync_state['last_synced_height'])
		self.assertEqual(
			bytes.fromhex(f'{3:064X}'),
			bytes(sync_state['last_synced_block_hash'])
		)

	def test_sync_block_headers_verifies_unfinalized_hashes_without_rollback(
		self
	):
		# Arrange:
		connector = self._create_rollback_connector(
			3,
			{},
			{2: create_node_block(2), 3: create_node_block(3)}
		)
		self._seed_blocks(self.puller.symbol_db, [1, 2, 3])
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		block_heights = self._fetch_block_heights(self.puller.symbol_db)
		sync_state = self.puller.symbol_db.get_sync_state()

		self.assertEqual([1, 2, 3], block_heights)
		self.assertEqual(3, sync_state['last_synced_height'])
		self.assertEqual(
			['chain/info', 'network/properties', f'mosaics/{NATIVE_MOSAIC_ID}', 'blocks/1', 'blocks/2', 'blocks/3'],
			connector.paths
		)

	def test_sync_block_headers_repairs_missing_unfinalized_block_hash(self):
		# Arrange:
		connector = self._create_rollback_connector(
			3,
			{2: [create_node_block(3)]},
			{2: create_node_block(2)}
		)
		self._seed_blocks(self.puller.symbol_db, [1, 2])
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		block_heights = self._fetch_block_heights(self.puller.symbol_db)
		sync_state = self.puller.symbol_db.get_sync_state()

		self.assertEqual([1, 2, 3], block_heights)
		self.assertEqual('healthy', sync_state['status'])
		self.assertEqual(3, sync_state['last_synced_height'])

	def test_sync_block_headers_repairs_gap_in_unfinalized_block_hashes(self):
		# Arrange:
		connector = self._create_rollback_connector(
			3,
			{1: [create_node_block(2), create_node_block(3)]}
		)
		self._seed_blocks(self.puller.symbol_db, [1, 3])
		self.puller.symbol_db.upsert_sync_state(create_sync_state())
		set_symbol_connector(self.puller, connector)

		# Act:
		asyncio.run(self.puller.sync_block_headers())

		# Assert:
		block_heights = self._fetch_block_heights(self.puller.symbol_db)
		sync_state = self.puller.symbol_db.get_sync_state()

		self.assertEqual([1, 2, 3], block_heights)
		self.assertEqual('healthy', sync_state['status'])
		self.assertEqual(3, sync_state['last_synced_height'])

	def test_sync_block_headers_rejects_empty_page_before_chain_height(self):
		# Arrange:
		connector = self._create_rollback_connector(1, {0: []})

		# Act / Assert:
		self._assert_sync_rejects_node_response(
			connector,
			ValueError,
			'Expected Symbol blocks at offset 0 before chain height 1'
		)

	def test_sync_block_headers_rejects_page_past_target_height(self):
		# Arrange:
		connector = self._create_rollback_connector(1, {0: [create_node_block(2)]})

		# Act / Assert:
		self._assert_sync_rejects_node_response(
			connector,
			ValueError,
			'Symbol block page at offset 0 does not contain blocks at or '
			'below chain height 1'
		)

	def test_sync_block_headers_rejects_unexpected_height_sequence(self):
		# Arrange:
		connector = self._create_rollback_connector(2, {0: [create_node_block(2)]})
		set_symbol_connector(self.puller, connector)

		# Act / Assert:
		with self.assertRaisesRegex(
			ValueError,
			'Unexpected Symbol block height 2; expected 1'
		):
			asyncio.run(self.puller.sync_block_headers())


class RollbackStateResponseConnector(FakeConnector):
	"""Serves configured lock and mosaic restriction lookups for rollback tests."""

	def __init__(self, *args, state_responses=None, **kwargs):
		super().__init__(*args, **kwargs)
		self.state_responses = state_responses or {}

	async def get(self, url_path, *args):
		if url_path in self.state_responses:
			self.paths.append(url_path)
			return self.state_responses[url_path]

		return await super().get(url_path, *args)


class FailingRollbackRefreshFloorDatabase(DelegatingSymbolDatabase):
	@staticmethod
	def get_rollback_refresh_floor(_fork_height):
		"""Simulates a failure reading the rollback refresh floor."""

		raise RuntimeError('rollback refresh floor read failed')


class SymbolPullerRollbackObservationTest(SymbolPullerTestBase):
	def _seed_observation_fork(self, observation=(100, 100, 110, 99), transaction=None, fork_height=105):
		database = self.puller.symbol_db
		network = self.puller.symbol_facade.network
		orphaned_hash = 'DD' * 32
		blocks = [create_node_block(height) for height in range(99, fork_height + 1)]
		blocks[-1]['meta']['hash'] = orphaned_hash
		if transaction is not None:
			blocks[1]['meta'].update({'transactionsCount': 1, 'totalTransactionsCount': 1})

		database.upsert_blocks([create_block_row(block, 100, network) for block in blocks])
		database.upsert_sync_state(create_sync_state(
			chain_height=fork_height, finalized_height=99, finalized_hash=bytes.fromhex(f'{99:064X}'),
			last_synced_height=fork_height, last_synced_block_hash=bytes.fromhex(orphaned_hash)))
		if transaction is not None:
			database.upsert_transactions_for_height(100, [create_transaction_row(transaction, network, 100)])

		if observation is not None:
			database.record_sync_observation(*observation)

		return database

	@staticmethod
	def _create_observation_fork_connector(finalized_height=99, fork_height=105, **kwargs):
		canonical_blocks = {height: create_node_block(height) for height in range(99, fork_height + 1)}
		return RollbackStateResponseConnector(
			fork_height, {fork_height - 1: [canonical_blocks[fork_height]]}, canonical_blocks, finalized_height=finalized_height, **kwargs)

	def _assert_observation_fork_repaired(self, block_heights, sync_state, fork_height=105):
		self.assertEqual(list(range(99, fork_height + 1)), block_heights)
		self.assertEqual('healthy', sync_state['status'])
		self.assertEqual(fork_height, sync_state['last_synced_height'])
		self.assertEqual(bytes.fromhex(f'{fork_height:064X}'), self._fetch_block_hash(self.puller.symbol_db, fork_height))

	def _assert_state_lookup_paths(self, connector, prefix, expected_paths):
		paths = [path for path in connector.paths if path.startswith(prefix)]
		self.assertCountEqual(expected_paths, paths)

	def test_sync_block_headers_replaces_account_restrictions_observed_beyond_the_saved_batch(self):
		# Arrange:
		database = self._seed_observation_fork()
		address = bytes.fromhex(SIGNER_ADDRESS)
		orphaned_item = create_account_restriction_item(address, [{
			'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.BLOCK).value,
			'values': [RECIPIENT_ADDRESS]
		}])
		database.replace_account_restriction(address, create_expected_restriction_row(address, orphaned_item, 100))
		canonical_item = create_account_restriction_item(address)
		connector = self._create_observation_fork_connector(account_restrictions_by_address={str(Address(address)): canonical_item})

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([create_expected_restriction_row(address, canonical_item, 104)], fetch_account_restriction_rows(database))
		self._assert_state_lookup_paths(connector, 'restrictions/account/', [account_restriction_path(address)])
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def _assert_restores_absent_account_restrictions_from_a_surviving_transaction(self, observation, fork_height):
		# Arrange:
		address = bytes.fromhex(SIGNER_ADDRESS)
		transaction = create_node_transaction(
			100,
			type=TransactionType.ACCOUNT_MOSAIC_RESTRICTION.value,
			restrictionFlags=AccountRestrictionFlags.MOSAIC_ID.value,
			restrictionAdditions=[NATIVE_MOSAIC_ID],
			restrictionDeletions=[])
		database = self._seed_observation_fork(observation=observation, transaction=transaction, fork_height=fork_height)
		current_rows = fetch_account_restriction_rows(database)
		transaction_addresses = database.get_confirmed_account_restriction_addresses_since(100)
		canonical_item = create_account_restriction_item(address, [{
			'restrictionFlags': AccountRestrictionFlags.MOSAIC_ID.value,
			'values': [NATIVE_MOSAIC_ID]
		}])
		connector = self._create_observation_fork_connector(
			fork_height=fork_height, account_restrictions_by_address={str(Address(address)): canonical_item})

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([], current_rows)
		self.assertEqual([address], transaction_addresses)
		self.assertEqual([address], database.get_confirmed_account_restriction_addresses_since(100))
		self.assertEqual([
			create_expected_restriction_row(address, canonical_item, fork_height - 1)
		], fetch_account_restriction_rows(database))
		self._assert_state_lookup_paths(connector, 'restrictions/account/', [account_restriction_path(address)])
		self._assert_observation_fork_repaired(block_heights, sync_state, fork_height)

	def test_sync_block_headers_restores_absent_account_restrictions_from_a_surviving_transaction(self):
		self._assert_restores_absent_account_restrictions_from_a_surviving_transaction((100, 100, 110, 99), 105)

	def test_sync_block_headers_restores_absent_account_restrictions_from_earlier_in_an_observed_batch(self):
		self._assert_restores_absent_account_restrictions_from_a_surviving_transaction((102, 100, 110, 99), 105)

	def test_sync_block_headers_restores_absent_account_restrictions_from_a_batch_straddling_the_fork(self):
		self._assert_restores_absent_account_restrictions_from_a_surviving_transaction((105, 100, 110, 99), 105)

	def test_sync_block_headers_restores_absent_account_restrictions_using_the_previous_repair_floor(self):
		self._assert_restores_absent_account_restrictions_from_a_surviving_transaction((104, 100, 116, 99), 115)

	@staticmethod
	def _create_mosaic_restriction_item(value):
		return {
			'id': 'BB' * 12,
			'mosaicRestrictionEntry': {
				'version': 1,
				'compositeHash': 'AA' * 32,
				'entryType': 0,
				'mosaicId': NATIVE_MOSAIC_ID,
				'targetAddress': RECIPIENT_ADDRESS,
				'restrictions': [{'key': '1', 'value': value}]
			}
		}

	@staticmethod
	def _create_mosaic_restriction_transaction():
		return create_node_transaction(
			100, type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value, targetAddress=RECIPIENT_ADDRESS,
			mosaicId=NATIVE_MOSAIC_ID, restrictionKey='1', previousRestrictionValue='2', newRestrictionValue='3')

	def _assert_observed_mosaic_restriction_is_refreshed(self, orphaned_row_value=None, transaction=None):
		# Arrange:
		database = self._seed_observation_fork(transaction=transaction)
		if orphaned_row_value is not None:
			key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, NATIVE_MOSAIC_ID, bytes.fromhex(RECIPIENT_ADDRESS))
			orphaned_item = self._create_mosaic_restriction_item(orphaned_row_value)
			database.replace_mosaic_restrictions(key, [create_mosaic_restriction_row(orphaned_item, 100)])

		canonical_item = self._create_mosaic_restriction_item('3')
		address = Address(bytes.fromhex(RECIPIENT_ADDRESS))
		path = f'restrictions/mosaic?mosaicId={NATIVE_MOSAIC_ID}&entryType=0&pageSize=100&pageNumber=1&targetAddress={address}'
		connector = self._create_observation_fork_connector(state_responses={
			path: {'data': [canonical_item], 'pagination': {'pageNumber': 1, 'pageSize': 100}}
		})

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			"SELECT encode(composite_hash, 'hex'), entry_type, mosaic_id, encode(target_address, 'hex'),"
			' restrictions, raw_payload, updated_at_height FROM symbol_mosaic_restrictions')
		self.assertEqual([
			('aa' * 32, 'address', NATIVE_MOSAIC_ID, RECIPIENT_ADDRESS.lower(), [{'key': '1', 'value': '3'}], canonical_item, 104)
		], cursor.fetchall())
		self._assert_state_lookup_paths(connector, 'restrictions/mosaic?', [path])
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def test_sync_block_headers_replaces_mosaic_restrictions_observed_beyond_the_saved_batch(self):
		self._assert_observed_mosaic_restriction_is_refreshed(orphaned_row_value='2')

	def test_sync_block_headers_restores_absent_mosaic_restrictions_from_a_surviving_transaction(self):
		self._assert_observed_mosaic_restriction_is_refreshed(transaction=self._create_mosaic_restriction_transaction())

	def test_sync_block_headers_refreshes_metadata_from_distinct_current_and_surviving_transaction_keys(self):
		# Arrange:
		row_key, transaction_key = '0000000000000001', '0000000000000002'
		transaction = create_node_transaction(
			100, type=TransactionType.ACCOUNT_METADATA.value, targetAddress=RECIPIENT_ADDRESS, scopedMetadataKey=transaction_key)
		database = self._seed_observation_fork(transaction=transaction)
		orphaned_item = create_metadata_item(scoped_metadata_key=row_key, value='6F6C64')
		database.upsert_metadata(create_expected_metadata_row(
			orphaned_item, 100, bytes.fromhex('11' * 32), 'account', None, 'old',
			scoped_metadata_key=row_key, value_hex='6F6C64'))
		row_item = create_metadata_item(scoped_metadata_key=row_key)
		transaction_item = create_metadata_item(scoped_metadata_key=transaction_key, composite_hash='22' * 32)
		row_path = metadata_path(0, scoped_metadata_key=row_key)
		transaction_key_path = metadata_path(0, scoped_metadata_key=transaction_key)
		connector = self._create_observation_fork_connector(metadata_by_query={
			row_path: {'data': [row_item]}, transaction_key_path: {'data': [transaction_item]}
		})
		current_source = database.get_metadata_keys_updated_from_height(100)
		transaction_source = database.get_confirmed_metadata_keys_since(100)

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([row_key], [key['scoped_metadata_key'] for key in current_source])
		self.assertEqual([transaction_key], [key['scoped_metadata_key'] for key in transaction_source])
		self.assertEqual(transaction_source, database.get_confirmed_metadata_keys_since(100))
		self.assertEqual([
			create_expected_metadata_row(row_item, 104, bytes.fromhex('11' * 32), 'account', None, 'hello', scoped_metadata_key=row_key),
			create_expected_metadata_row(
				transaction_item, 104, bytes.fromhex('22' * 32), 'account', None, 'hello', scoped_metadata_key=transaction_key)
		], fetch_metadata_rows(database))
		self._assert_state_lookup_paths(connector, 'metadata?', [row_path, transaction_key_path])
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def test_sync_block_headers_refreshes_namespaces_and_mosaics_observed_beyond_the_saved_batch(self):
		# Arrange:
		database = self._seed_observation_fork()
		seed_namespace(database, create_namespace_item(end_height='120'), {NAMESPACE_ROOT_ID: 'root'}, 100)
		namespace_item = create_namespace_item(end_height='118')
		surviving_mosaic_id, absent_mosaic_id = '0000000000000001', '0000000000000002'
		for mosaic_id in (surviving_mosaic_id, absent_mosaic_id):
			database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=mosaic_id, supply='222'), 100))

		mosaic_item = create_mosaic_item(mosaic_id=surviving_mosaic_id, supply='111')
		connector = self._create_observation_fork_connector(
			namespace_by_id={NAMESPACE_ROOT_ID: namespace_item},
			namespace_names={NAMESPACE_ROOT_ID: 'root'},
			mosaics_by_id={surviving_mosaic_id: mosaic_item, absent_mosaic_id: None})

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual(([
			(
				NAMESPACE_ROOT_ID, None, NAMESPACE_ROOT_ID, 'root', 'root', 1, 'root', BENEFICIARY_ADDRESS.lower(),
				1, 118, 'none', None, None, namespace_item, 104
			)
		], [('namespace', NAMESPACE_ROOT_ID, 'root', 104)]), fetch_namespace_state(database.connection))
		self.assertEqual([create_persisted_mosaic_state(create_expected_mosaic_row(mosaic_item, 104), [])], fetch_mosaic_state(database))
		self._assert_namespace_requests(connector, [NAMESPACE_ROOT_ID], [{'namespaceIds': [NAMESPACE_ROOT_ID]}])
		self.assertEqual(1, connector.paths.count('mosaics'))
		self.assertEqual([{'mosaicIds': [surviving_mosaic_id, absent_mosaic_id]}], [
			payload for path, payload in connector.post_requests if path == 'mosaics'
		])
		self._assert_state_lookup_paths(connector, 'mosaics/', [f'mosaics/{NATIVE_MOSAIC_ID}', f'mosaics/{absent_mosaic_id}'])
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def test_sync_block_headers_refreshes_a_mosaic_from_a_surviving_inflation_receipt(self):
		# Arrange:
		database = self._seed_observation_fork()
		receipt = create_amount_statement_item(100, 17)
		database.upsert_receipts_for_height(100, create_receipt_rows(receipt), 17)
		mosaic_item = create_mosaic_item(mosaic_id=NATIVE_MOSAIC_ID, supply='111')
		connector = self._create_observation_fork_connector(mosaics_by_id={NATIVE_MOSAIC_ID: mosaic_item})

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([create_persisted_mosaic_state(create_expected_mosaic_row(mosaic_item, 104), [])], fetch_mosaic_state(database))
		self.assertEqual([(100, 'inflation', 'inflation', 100, 0, NATIVE_MOSAIC_ID, 17)], self._fetch_receipts(database))
		self.assertEqual(1, connector.paths.count('mosaics'))
		self.assertEqual([{'mosaicIds': [NATIVE_MOSAIC_ID]}], [
			payload for path, payload in connector.post_requests if path == 'mosaics'
		])
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def test_sync_block_headers_refreshes_account_balance_and_multisig_from_a_surviving_transaction(self):
		# Arrange:
		database = self._seed_observation_fork(transaction=create_node_transaction(100))
		address = bytes.fromhex(RECIPIENT_ADDRESS)
		address_text = str(Address(address))
		orphaned_account = create_account_item(RECIPIENT_ADDRESS, mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': '222'}])
		account, mosaics = create_account_row(
			orphaned_account, self.puller.symbol_facade.network, 100, NATIVE_MOSAIC_ID, NATIVE_MOSAIC_DIVISIBILITY)
		database.upsert_account_current_state(account, mosaics)
		database.upsert_multisig(address, {
			'address': address, 'min_approval': 2, 'min_removal': 2,
			'cosignatory_addresses': [bytes.fromhex(SIGNER_ADDRESS)], 'multisig_addresses': [], 'updated_at_height': 100
		})
		canonical_account = create_account_item(RECIPIENT_ADDRESS, mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': '111'}])
		connector = self._create_observation_fork_connector(
			account_by_address={address_text: canonical_account},
			multisig_by_address={address_text: {'multisig': {
				'minApproval': 1, 'minRemoval': 1, 'cosignatoryAddresses': [SIGNER_ADDRESS], 'multisigAddresses': []
			}}})

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT accounts.raw_payload, accounts.last_seen_height, mosaics.mosaic_id, mosaics.amount, mosaics.updated_at_height,'
			' multisig.min_approval, multisig.min_removal, multisig.cosignatory_addresses, multisig.multisig_addresses,'
			' multisig.updated_at_height FROM symbol_accounts AS accounts'
			' JOIN symbol_account_mosaics AS mosaics USING (address) JOIN symbol_multisig AS multisig USING (address)'
			' WHERE accounts.address = %s', (address,))
		self.assertEqual([
			(canonical_account, 104, NATIVE_MOSAIC_ID, 111, 104, 1, 1, [bytes.fromhex(SIGNER_ADDRESS)], [], 104)
		], [(*row[:7], [bytes(value) for value in row[7]], *row[8:]) for row in cursor.fetchall()])
		beneficiary = self._beneficiary_address_text()
		self.assertEqual(2, connector.paths.count('accounts'))
		self.assertEqual([{'addresses': [beneficiary, address_text]}, {'addresses': [beneficiary]}], [
			payload for path, payload in connector.post_requests if path == 'accounts'
		])
		self.assertEqual(1, connector.paths.count(f'account/{address_text}/multisig'))
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def test_sync_block_headers_refreshes_and_deletes_hash_locks_observed_beyond_the_saved_batch(self):
		# Arrange:
		database = self._seed_observation_fork()
		responses = {}
		surviving_hash, absent_hash = 'AA' * 32, 'BB' * 32
		for lock_hash in (surviving_hash, absent_hash):
			hash_item = {'id': 'hash-lock', 'lock': {
				'hash': lock_hash, 'ownerAddress': SIGNER_ADDRESS, 'mosaicId': NATIVE_MOSAIC_ID,
				'amount': '17', 'endHeight': '150', 'status': 1
			}}
			database.upsert_hash_lock(create_hash_lock_row(hash_item, 100))
			responses[f'lock/hash/{lock_hash}'] = {'id': 'hash-lock', 'lock': {**hash_item['lock'], 'status': 0}}

		responses[f'lock/hash/{absent_hash}'] = {'code': 'ResourceNotFound', 'message': 'Hash lock not found'}
		connector = self._create_observation_fork_connector(state_responses=responses)

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			"SELECT encode(hash, 'hex'), encode(owner_address, 'hex'), mosaic_id, amount, end_height, status, raw_payload, updated_at_height"
			' FROM symbol_hash_locks')
		self.assertEqual([
			(surviving_hash.lower(), SIGNER_ADDRESS.lower(), NATIVE_MOSAIC_ID, 17, 150, 'unused', responses[f'lock/hash/{surviving_hash}'], 104)
		], cursor.fetchall())
		self._assert_state_lookup_paths(connector, 'lock/', list(responses))
		self._assert_observation_fork_repaired(block_heights, sync_state)

	@staticmethod
	def _seed_observed_secret_lock(database, secret, composite_hash):
		owner_address = bytes.fromhex(SIGNER_ADDRESS)
		secret_item = create_secret_lock_item(
			owner_address=SIGNER_ADDRESS, recipient_address=RECIPIENT_ADDRESS, secret=secret,
			hash_algorithm=LockHashAlgorithm.HASH_160.value, composite_hash=composite_hash)
		key = create_secret_lock_search_key(owner_address, bytes.fromhex(RECIPIENT_ADDRESS), bytes.fromhex(secret), 'hash160')
		database.replace_secret_locks(key, [create_secret_lock_row(secret_item, 100)])
		return f'lock/secret?address={Address(owner_address)}&secret={secret}&pageSize=100&pageNumber=1'

	def test_sync_block_headers_refreshes_and_deletes_secret_locks_observed_beyond_the_saved_batch(self):
		# Arrange:
		database = self._seed_observation_fork()
		surviving_path = self._seed_observed_secret_lock(database, 'CC' * 32, 'EE' * 32)
		absent_path = self._seed_observed_secret_lock(database, 'DD' * 32, 'FF' * 32)
		canonical_item = create_secret_lock_item(
			owner_address=SIGNER_ADDRESS, recipient_address=RECIPIENT_ADDRESS, secret='CC' * 32,
			hash_algorithm=LockHashAlgorithm.HASH_160.value, composite_hash='EE' * 32, status=0)
		responses = {surviving_path: {'data': [canonical_item]}, absent_path: {'data': []}}
		connector = self._create_observation_fork_connector(state_responses=responses)

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			"SELECT encode(composite_hash, 'hex'), encode(owner_address, 'hex'), encode(recipient_address, 'hex'), encode(secret, 'hex'),"
			' hash_algorithm, mosaic_id, amount, end_height, status, raw_payload, updated_at_height FROM symbol_secret_locks')
		self.assertEqual([(
			'ee' * 32, SIGNER_ADDRESS.lower(), RECIPIENT_ADDRESS.lower(), 'cc' * 32,
			'hash160', NATIVE_MOSAIC_ID, 1234, 5678, 'unused', canonical_item, 104
		)], cursor.fetchall())
		self._assert_state_lookup_paths(connector, 'lock/', list(responses))
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def _assert_only_fork_candidates_are_refreshed(self, observation):
		# Arrange:
		database = self._seed_observation_fork(observation=observation)
		surviving_address = bytes.fromhex(RECIPIENT_ADDRESS)
		fork_address = bytes.fromhex(SIGNER_ADDRESS)
		surviving_item = create_account_restriction_item(surviving_address)
		surviving_row = create_expected_restriction_row(surviving_address, surviving_item, 100)
		database.replace_account_restriction(surviving_address, surviving_row)
		orphaned_item = create_account_restriction_item(fork_address, [{
			'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.BLOCK).value,
			'values': [RECIPIENT_ADDRESS]
		}])
		database.replace_account_restriction(fork_address, create_expected_restriction_row(fork_address, orphaned_item, 105))
		canonical_item = create_account_restriction_item(fork_address)
		connector = self._create_observation_fork_connector(
			account_restrictions_by_address={str(Address(fork_address)): canonical_item})

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([
			create_expected_restriction_row(fork_address, canonical_item, 104), surviving_row
		], fetch_account_restriction_rows(database))
		beneficiary = self._beneficiary_address_text()
		self.assertEqual([
			'chain/info', 'network/properties', f'mosaics/{NATIVE_MOSAIC_ID}',
			'blocks/99', 'blocks/100', 'blocks/101', 'blocks/102', 'blocks/103', 'blocks/104', 'blocks/105',
			'accounts', f'account/{beneficiary}/multisig', account_restriction_path(fork_address), 'chain/info',
			'blocks?pageSize=100&offset=104&orderBy=height', transaction_path(105, 105), statement_path(105, 105),
			'accounts', f'account/{beneficiary}/multisig', 'chain/info'
		], connector.paths)
		self.assertEqual([{'addresses': [beneficiary]}, {'addresses': [beneficiary]}], [
			payload for path, payload in connector.post_requests if path == 'accounts'
		])
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def test_sync_block_headers_keeps_fork_candidates_when_the_observation_was_already_finalized(self):
		self._assert_only_fork_candidates_are_refreshed((100, 100, 110, 105))

	def test_sync_block_headers_keeps_fork_candidates_and_requests_when_observations_are_empty(self):
		self._assert_only_fork_candidates_are_refreshed(None)

	def _assert_repair_observation_records_post_fetch_height(
		self, node_height, expected_observed_height, expected_repair_floor, observation=(100, 100, 110, 99)
	):
		# Arrange:
		database = self._seed_observation_fork(observation=observation)
		database.record_sync_observation(105, 105, 110, 99)
		connector = self._create_observation_fork_connector(finalized_height=101, chain_info_responses=[
			create_chain_info(105, 101),
			create_chain_info(node_height, 101),
			create_chain_info(node_height, 101)
		])

		# Act:
		block_heights, sync_state = self._sync_with_connector(connector)

		# Assert:
		self.assertEqual([
			observation, (104, expected_repair_floor, expected_observed_height, 99), (105, 105, expected_observed_height, 101)
		], fetch_sync_observations(database))
		self.assertEqual(3, connector.paths.count('chain/info'))
		self.assertEqual(101, sync_state['finalized_height'])
		self._assert_observation_fork_repaired(block_heights, sync_state)

	def test_sync_block_headers_records_the_repair_observation_with_its_source_floor_and_finalized_anchor(self):
		self._assert_repair_observation_records_post_fetch_height(111, 111, 100)

	def test_sync_block_headers_records_the_repair_height_as_floor_without_a_qualifying_source(self):
		self._assert_repair_observation_records_post_fetch_height(111, 111, 104, observation=(100, 100, 104, 99))

	def test_sync_block_headers_clamps_the_repair_observation_to_the_database_height_range(self):
		self._assert_repair_observation_records_post_fetch_height((1 << 64) - 1, (1 << 63) - 1, 100)

	def test_sync_block_headers_preserves_rollback_data_when_post_repair_chain_info_fails(self):
		# Arrange:
		database = self._seed_observation_fork()
		database.record_sync_observation(105, 105, 110, 99)
		address = bytes.fromhex(SIGNER_ADDRESS)
		orphaned_item = create_account_restriction_item(address, [{
			'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.BLOCK).value,
			'values': [RECIPIENT_ADDRESS]
		}])
		database.replace_account_restriction(address, create_expected_restriction_row(address, orphaned_item, 100))
		connector = self._create_observation_fork_connector(
			account_restrictions_by_address={str(Address(address)): create_account_restriction_item(address)},
			chain_info_responses=[create_chain_info(105, 99), RuntimeError('post-repair chain info failed')])
		set_symbol_connector(self.puller, connector)
		before = self._capture_preserved_state()

		# Act:
		with self.assertRaisesRegex(RuntimeError, '^post-repair chain info failed$'):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self._assert_preserved_state(before, {**before.sync_state, 'status': 'unhealthy'})
		path = account_restriction_path(address)
		requests = [request for request in connector.paths if request in ('chain/info', path)]
		self.assertEqual(['chain/info', path, 'chain/info'], requests)
		self.assertEqual([], [request for request in connector.paths if request.startswith('blocks?pageSize=')])

	def test_sync_block_headers_preserves_rollback_data_when_refresh_floor_read_fails(self):
		# Arrange:
		database = self._seed_observation_fork(observation=(105, 100, 110, 99))
		address = bytes.fromhex(SIGNER_ADDRESS)
		item = create_account_restriction_item(address)
		database.replace_account_restriction(address, create_expected_restriction_row(address, item, 105))
		connector = self._create_observation_fork_connector()
		set_symbol_connector(self.puller, connector)
		self.puller.symbol_db = FailingRollbackRefreshFloorDatabase(database)
		before = self._capture_preserved_state()

		# Act:
		with self.assertRaisesRegex(RuntimeError, '^rollback refresh floor read failed$'):
			asyncio.run(self.puller.sync_block_headers())

		# Assert:
		self._assert_preserved_state(before, {**before.sync_state, 'status': 'unhealthy'})
		self.assertEqual([
			'chain/info', 'network/properties', f'mosaics/{NATIVE_MOSAIC_ID}',
			'blocks/99', 'blocks/100', 'blocks/101', 'blocks/102', 'blocks/103', 'blocks/104', 'blocks/105'
		], connector.paths)
