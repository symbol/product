# pylint: disable=duplicate-code,too-many-lines
import asyncio
import copy
import datetime
import threading
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
from decimal import Decimal
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

import pytest
from common.tests.AccountRefreshTestUtils import seed_account_refresh_state, wait_for_backend_exit
from common.tests.PostgresTestUtils import drop_symbol_block_tables_if_present
from psycopg2 import Error as PsycopgError
from psycopg2 import errorcodes, errors, sql
from psycopg2.extensions import TRANSACTION_STATUS_IDLE
from psycopg2.extras import Json, RealDictCursor
from symbolchain.sc import AccountRestrictionFlags, ReceiptType, TransactionType
from symbolchain.symbol.Network import Network

import puller.db.SymbolDatabase as symbol_database_module
from puller.db.SymbolDatabase import RollbackRefreshEntries, SymbolDatabase
from puller.model.symbol.Account import create_account_row
from puller.model.symbol.Lock import create_hash_lock_key, create_secret_lock_search_key
from puller.model.symbol.MosaicRestriction import MosaicRestrictionEntryType, MosaicRestrictionKey
from puller.model.symbol.Transaction import TRANSACTION_TYPE_LABELS
from puller.workflows import migrate_account_refresh
from tests.facade.symbol.puller_test_utils import NATIVE_MOSAIC_ID, create_account_item, create_db_config
from tests.test.PerformanceTestUtils import FailingClock, ScriptedClock
from tests.test.SymbolAccountRestrictionTestUtils import (
	create_account_restriction_item,
	create_expected_restriction_row,
	fetch_account_restriction_rows
)
from tests.test.SymbolDatabaseTestUtils import fetch_full_block_state, fetch_normalized_sync_state, fetch_sync_observations
from tests.test.SymbolMetadataTestUtils import (
	SCOPED_METADATA_KEY,
	SOURCE_ADDRESS,
	TARGET_ADDRESS,
	create_expected_metadata_row,
	create_metadata_item,
	fetch_metadata_rows,
	fetch_symbol_metadata_indexes,
	find_metadata_row
)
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
	create_expected_root_namespace_row,
	fetch_namespace_state
)
from tests.test.SymbolTestConstants import RECIPIENT_ADDRESS

from ..test.SymbolTransactionTestUtils import create_transaction_entry

DatabaseConfig = namedtuple(
	'DatabaseConfig',
	['database', 'user', 'password', 'host', 'port'])
ADDRESS1 = '9889432DE263BB8FE88444A4DA28D3609BD8BB8FAE18AE95'
ADDRESS2 = '9889432DE263BB8FE88444A4DA28D3609BD8BB8FAE18AE96'
ADDRESS3 = '9889432DE263BB8FE88444A4DA28D3609BD8BB8FAE18AE97'
ADDRESS4 = '98' + '11' * 23
LOCK_HASH = bytes.fromhex('AA' * 32)
LOCK_HASH_2 = bytes.fromhex('BB' * 32)
LOCK_SECRET = bytes.fromhex('CC' * 32)
LOCK_COMPOSITE_HASH = bytes.fromhex('DD' * 32)
LOCK_COMPOSITE_HASH_2 = bytes.fromhex('EE' * 32)
LOCK_OWNER = bytes.fromhex(ADDRESS1)
LOCK_OWNER_2 = bytes.fromhex(ADDRESS2)
LOCK_RECIPIENT = bytes.fromhex(ADDRESS3)
RESTRICTION_HASH = bytes.fromhex('F1' * 32)
RESTRICTION_HASH_2 = bytes.fromhex('F2' * 32)
RESTRICTION_MOSAIC_ID = '72C0212E67A08BCE'
TRANSACTION_TOP_LEVEL_TYPE_INDEX = (
	'idx_symbol_transactions_top_level_type_height',
	'CREATE INDEX idx_symbol_transactions_top_level_type_height ON public.symbol_transactions USING btree '
	'(type, height DESC, id DESC) WHERE (is_embedded = false)'
)
ACCOUNT_REFRESH_HEIGHT_INDEX = (
	'idx_symbol_account_refresh_accounts_address_height_desc',
	'CREATE INDEX idx_symbol_account_refresh_accounts_address_height_desc ON public.symbol_account_refresh_accounts '
	'USING btree (refresh_run_id, address_height DESC NULLS LAST, address)'
)
BLOCK_BENEFICIARY_INDEX = (
	'idx_symbol_blocks_beneficiary_timestamp_cover',
	'CREATE INDEX idx_symbol_blocks_beneficiary_timestamp_cover ON public.symbol_blocks USING btree '
	'(beneficiary_address, "timestamp") INCLUDE (height)'
)
TRANSACTION_TOP_LEVEL_SIGNER_ADDRESS_INDEX = (
	'idx_symbol_transactions_top_level_signer_address_height',
	'CREATE INDEX idx_symbol_transactions_top_level_signer_address_height ON public.symbol_transactions USING btree '
	'(signer_address, height DESC, id DESC) WHERE (is_embedded = false)'
)
TRANSACTION_ADDRESS_LIST_ORDER_INDEX = (
	'idx_symbol_transaction_addresses_address_list_order',
	'CREATE INDEX idx_symbol_transaction_addresses_address_list_order ON public.symbol_transaction_addresses USING btree '
	'(address, height DESC, transaction_id DESC) INCLUDE (role)'
)
TRANSACTION_MOSAIC_LIST_ORDER_INDEX = (
	'idx_symbol_transaction_mosaics_mosaic_role_list_order',
	'CREATE INDEX idx_symbol_transaction_mosaics_mosaic_role_list_order ON public.symbol_transaction_mosaics USING btree '
	'(mosaic_id, role, height DESC, transaction_id DESC) INCLUDE ("position")'
)
BLOCK_STORAGE_PARAMETERS = ['autovacuum_vacuum_insert_threshold=20000', 'autovacuum_vacuum_insert_scale_factor=0']
BLOCK_TRANSACTION_STATISTICS_INDEX = (
	'idx_symbol_blocks_tx_statistics_cover',
	'CREATE INDEX idx_symbol_blocks_tx_statistics_cover ON public.symbol_blocks USING btree (height) '
	'INCLUDE ("timestamp", transactions_count, total_transactions_count)'
)


def _expected_account_refresh_state(**overrides):
	return {
		'last_successful_run_id': None,
		'previous_successful_run_id': None,
		'running_run_id': None,
		'is_retention_ready': False,
		'valid_run_id': None,
		'height_ready_run_id': None,
		'last_started_at': None,
		'last_completed_at': None,
		'last_completed_height': None,
		'last_scanned_page': None,
		'status': 'healthy',
		'last_error': None,
		**overrides
	}


def _migrate_account_refresh(config):
	with TemporaryDirectory() as temp_directory:
		config_path = create_db_config(temp_directory, config)
		migrate_account_refresh.main(['--db-config', str(config_path)])


class FailingCommitConnection:
	def __init__(self, connection):
		self._connection = connection

	def commit(self):  # pylint: disable=no-self-use
		raise RuntimeError('commit failed')

	def __getattr__(self, name):
		return getattr(self._connection, name)


class FailingCommitObserver:
	def __call__(self, elapsed_seconds, succeeded):  # pylint: disable=unused-argument
		raise RuntimeError('observer failed')


class PausingCommitConnection:
	"""Pauses a real PostgreSQL connection just before commit."""

	def __init__(self, connection, commit_started, release_commit):
		self._connection = connection
		self._commit_started = commit_started
		self._release_commit = release_commit

	def commit(self):
		"""Waits for the test to release the commit gate."""

		self._commit_started.set()
		if not self._release_commit.wait(15):
			raise AssertionError('node snapshot test did not release the commit gate')

		self._connection.commit()

	def __getattr__(self, name):
		return getattr(self._connection, name)


def _create_mosaic_restriction_row(
	entry_type=MosaicRestrictionEntryType.ADDRESS,
	target_address=LOCK_RECIPIENT,
	composite_hash=RESTRICTION_HASH,
	observed_height=1,
	restrictions=None
):
	return {
		'composite_hash': composite_hash,
		'entry_type': entry_type,
		'mosaic_id': RESTRICTION_MOSAIC_ID,
		'target_address': target_address if entry_type is MosaicRestrictionEntryType.ADDRESS else None,
		'restrictions': restrictions if restrictions is not None else [{'key': '1', 'value': '2'}],
		'raw_payload': {'mosaicRestrictionEntry': {'compositeHash': composite_hash.hex()}},
		'updated_at_height': observed_height
	}


def _create_hash_lock_row(observed_height=1, lock_hash=LOCK_HASH, end_height=100, status='unused'):
	return {
		'hash': lock_hash,
		'owner_address': LOCK_OWNER,
		'mosaic_id': NATIVE_MOSAIC_ID,
		'amount': 1234,
		'end_height': end_height,
		'status': status,
		'raw_payload': {'lock': {'hash': lock_hash.hex()}},
		'updated_at_height': observed_height
	}


def _create_secret_lock_row(  # pylint: disable=too-many-arguments,too-many-positional-arguments
	observed_height=1,
	composite_hash=LOCK_COMPOSITE_HASH,
	owner_address=LOCK_OWNER,
	secret=LOCK_SECRET,
	end_height=100,
	status='unused'
):
	return {
		'composite_hash': composite_hash,
		'owner_address': owner_address,
		'recipient_address': LOCK_RECIPIENT,
		'secret': secret,
		'hash_algorithm': 'hash160',
		'mosaic_id': NATIVE_MOSAIC_ID,
		'amount': 1234,
		'end_height': end_height,
		'status': status,
		'raw_payload': {'lock': {'compositeHash': composite_hash.hex()}},
		'updated_at_height': observed_height
	}


def _create_node_row(list_order, **overrides):
	return {
		'list_order': list_order,
		'main_public_key': b'\xAA' * 32,
		'node_public_key': b'\xBB' * 32,
		'endpoint': 'https://node.example:3001',
		'name': 'test-node',
		'version': '1.0.3.11',
		'height': 4_294_967_299,
		'finalized_height': 4_294_967_295,
		'balance': Decimal('804048.972079'),
		'roles': 3,
		'is_healthy': True,
		'is_ssl_enabled': False,
		'rest_version': '2.5.2',
		'synced_at': datetime.datetime(2026, 12, 7, 9, 30, 12, 345678),
		**overrides
	}


def _fetch_node_rows(database):
	with database.connection.cursor(cursor_factory=RealDictCursor) as cursor:
		cursor.execute('SELECT * FROM symbol_nodes ORDER BY list_order')
		return [
			{key: bytes(value) if isinstance(value, memoryview) else value for key, value in row.items()}
			for row in cursor.fetchall()
		]


def _create_block(height, block_hash=None, **overrides):
	block_hash = block_hash or f'hash {height}'.encode('utf8')
	timestamp = overrides.pop('timestamp', None)
	if timestamp is None:
		timestamp = datetime.datetime(
			2026,
			1,
			1,
			0,
			height,
			tzinfo=datetime.timezone.utc
		)

	block = {
		'height': height,
		'hash': block_hash,
		'previous_hash': f'previous {height}'.encode('utf8'),
		'timestamp': timestamp,
		'network_timestamp': height * 1000,
		'total_fee': height * 100,
		'transactions_count': height,
		'total_transactions_count': height + 10,
		'statements_count': height + 1,
		'difficulty': 100000 + height,
		'fee_multiplier': height,
		'block_type': 'nemesis',
		'signer_public_key': f'signer key {height}'.encode('utf8'),
		'signer_address': f'signer address {height}'.encode('utf8'),
		'beneficiary_address': f'beneficiary {height}'.encode('utf8'),
		'signature': f'signature {height}'.encode('utf8'),
		'size': 100 + height,
		'proof_gamma': f'gamma {height}'.encode('utf8'),
		'proof_verification_hash': f'verification {height}'.encode('utf8'),
		'proof_scalar': f'scalar {height}'.encode('utf8'),
		'state_hash': f'state {height}'.encode('utf8'),
		'transactions_hash': f'transactions {height}'.encode('utf8'),
		'receipts_hash': f'receipts {height}'.encode('utf8'),
		'state_hash_sub_cache_roots': Json([f'root {height}']),
		'voting_eligible_accounts_count': None,
		'harvesting_eligible_accounts_count': None,
		'total_voting_balance': None,
		'previous_importance_block_hash': None,
		'raw_payload': Json({'height': height})
	}
	block.update(overrides)

	return block


def _create_sync_state(**overrides):
	sync_state = {
		'status': 'healthy',
		'chain_height': 10,
		'finalized_height': 8,
		'finalized_hash': b'finalized',
		'finalized_epoch': 2,
		'finalized_point': 3,
		'last_synced_height': 10,
		'last_synced_block_hash': b'last',
		'dirty_state_from_height': None
	}
	sync_state.update(overrides)

	return sync_state


def _create_receipt(height, receipt_type='inflation', **overrides):
	receipt = {
		'height': height,
		'receipt_type': receipt_type,
		'receipt_group': 'inflation',
		'version': 1,
		'source_primary_id': 0,
		'source_secondary_id': 0,
		'sender_address': None,
		'recipient_address': None,
		'target_address': None,
		'mosaic_id': '72C0212E67A08BCE',
		'amount': 100,
		'artifact_id': None,
		'raw_payload': {'type': ReceiptType.INFLATION.value}
	}
	receipt.update(overrides)

	return receipt


def _create_account_row(address_hex=ADDRESS1, observed_height=10, **item_overrides):
	return create_account_row(
		create_account_item(address_hex, **item_overrides),
		Network.TESTNET,
		observed_height,
		NATIVE_MOSAIC_ID,
		6)


def _create_multisig_row(address_hex, updated_at_height):
	return {
		'address': bytes.fromhex(address_hex),
		'min_approval': 1,
		'min_removal': 1,
		'cosignatory_addresses': [],
		'multisig_addresses': [],
		'updated_at_height': updated_at_height
	}


def _insert_account_refresh_snapshot_rows(database, refresh_entry):
	database.upsert_account_refresh_page([refresh_entry], last_scanned_page=1)


def _create_account_refresh_entries(run_id, snapshot_at, importances):
	entries = []
	for search_order, (address, importance) in enumerate(importances.items()):
		account_row, mosaic_rows = _create_account_row(address, importance=str(importance))
		entries.append({
			'refresh_run_id': run_id,
			'account_search_order': search_order,
			'account_row': account_row,
			'mosaic_rows': mosaic_rows,
			'snapshot_height': 10,
			'snapshot_at': snapshot_at
		})

	return entries


def _create_namespace_row(namespace_id=NAMESPACE_ROOT_ID, full_name='root', observed_height=10, **overrides):
	name = overrides.pop('name', full_name.rsplit('.', maxsplit=1)[-1])
	owner_address = overrides.pop('owner_address', bytes.fromhex(ADDRESS1))
	row_overrides = {
		'full_name': full_name,
		'alias_type': 'mosaic',
		'alias_mosaic_id': '72C0212E67A08BCE'
	}
	row_overrides.update(overrides)

	return create_expected_root_namespace_row(
		namespace_id,
		name,
		owner_address.hex(),
		{'namespace': {'level0': namespace_id}},
		observed_height,
		**row_overrides)


def _create_alias_name_rows(namespace_row):
	rows = [{
		'artifact_type': 'namespace',
		'artifact_id': namespace_row['namespace_id'],
		'name': namespace_row['full_name'],
		'updated_at_height': namespace_row['updated_at_height']
	}]
	if namespace_row['alias_mosaic_id']:
		rows.append({
			'artifact_type': 'mosaic',
			'artifact_id': namespace_row['alias_mosaic_id'],
			'name': namespace_row['full_name'],
			'updated_at_height': namespace_row['updated_at_height']
		})

	return rows


@pytest.mark.parametrize('table_name', (
	'symbol_account_list_ranks',
	'symbol_account_mosaics',
	'symbol_account_refresh_accounts',
	'symbol_account_refresh_mosaics',
	'symbol_account_refresh_state',
	'symbol_account_restrictions',
	'symbol_accounts',
	'symbol_alias_names',
	'symbol_blocks',
	'symbol_hash_locks',
	'symbol_metadata',
	'symbol_mosaic_restrictions',
	'symbol_mosaics',
	'symbol_namespaces',
	'symbol_receipts',
	'symbol_secret_locks',
	'symbol_transaction_addresses',
	'symbol_transaction_mosaics',
	'symbol_transactions'
))
def test_create_tables_under_vacuum_lock(database_config, table_name):
	# Arrange: initialize the schema, then hold the lock mode used by autovacuum in a separate session.
	with SymbolDatabase(database_config) as database, SymbolDatabase(database_config) as lock_owner:
		database.create_tables()
		with database.connection.cursor() as cursor:
			cursor.execute("SET lock_timeout = '250ms'")

		database.connection.commit()
		with lock_owner.connection.cursor() as cursor:
			cursor.execute(sql.SQL('LOCK TABLE {} IN SHARE UPDATE EXCLUSIVE MODE').format(sql.Identifier(table_name)))

		# Act:
		database.create_tables()

		# Assert: initialization committed while the other transaction still holds the lock.
		assert TRANSACTION_STATUS_IDLE == database.connection.get_transaction_status()


def test_recreate_missing_rank_index(database_config):
	with SymbolDatabase(database_config) as database, database.connection.cursor() as cursor:
		# Arrange:
		database.create_tables()
		cursor.execute('DROP INDEX public.idx_symbol_account_list_ranks_address')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute("SELECT pg_get_indexdef('public.idx_symbol_account_list_ranks_address'::regclass)")
		assert (
			'CREATE INDEX idx_symbol_account_list_ranks_address ON public.symbol_account_list_ranks '
			'USING btree (refresh_run_id, rank_scope, address)',
		) == cursor.fetchone()


def test_index_ignores_other_schema(database_config):
	with SymbolDatabase(database_config) as database, database.connection.cursor() as cursor:
		# Arrange: the decoy relation is visible, but the indexed table resolves to public.
		database.create_tables()
		try:
			cursor.execute('CREATE SCHEMA app')
			cursor.execute('CREATE TABLE app.idx_symbol_blocks_height_desc (id integer)')
			cursor.execute('DROP INDEX public.idx_symbol_blocks_height_desc')
			cursor.execute('SET search_path TO public, app')
			database.connection.commit()

			# Act:
			database.create_tables()

			# Assert:
			cursor.execute('''
				SELECT EXISTS (
					SELECT 1 FROM pg_index WHERE indexrelid = to_regclass('public.idx_symbol_blocks_height_desc')
				)
			''')
			assert (True,) == cursor.fetchone()
		finally:
			database.connection.rollback()
			cursor.execute('DROP SCHEMA IF EXISTS app CASCADE')
			database.connection.commit()


class RecordingIndexCursor:
	def __init__(self):
		self.executions = []

	def execute(self, *args):
		self.executions.append(args)


def test_reject_unsupported_index_sql():
	# Arrange:
	cursor = RecordingIndexCursor()

	# Act:
	with pytest.raises(ValueError) as error:
		# create_tables only supplies fixed, valid declarations.
		symbol_database_module._create_index(cursor, 'SELECT 1')  # pylint: disable=protected-access

	# Assert:
	assert 'unsupported index declaration: SELECT 1' == str(error.value)
	assert not cursor.executions


@pytest.mark.usefixtures('database_config')
class SymbolDatabaseTest(TestCase):  # pylint: disable=too-many-public-methods
	db_config = None  # pylint: disable=invalid-name

	def test_public_symbol_database_api_reports_exact_commit_elapsed_time_for_real_postgresql_commits(self):
		# Arrange:
		commit_notifications = []
		clock = ScriptedClock([1.00, 1.25, 2.00, 2.50])
		database = self.exit_stack.enter_context(
			SymbolDatabase(
				self.db_config,
				time_source=clock,
				commit_observer=lambda elapsed_seconds, succeeded: commit_notifications.append(
					(elapsed_seconds, succeeded))))
		drop_symbol_block_tables_if_present(database)
		self.addCleanup(drop_symbol_block_tables_if_present, database)

		# Act:
		database.create_tables()
		database.upsert_sync_state(_create_sync_state())

		# Assert:
		self.assertEqual([(0.25, True), (0.50, True)], commit_notifications)
		self.assertEqual(4, clock.call_count)

	def test_create_tables_and_upsert_sync_state_ignore_commit_observer_failure(self):
		# Arrange:
		database = self.exit_stack.enter_context(
			SymbolDatabase(self.db_config, commit_observer=FailingCommitObserver()))
		drop_symbol_block_tables_if_present(database)
		self.addCleanup(drop_symbol_block_tables_if_present, database)

		# Act:
		database.create_tables()
		database.upsert_sync_state(_create_sync_state())

		# Assert:
		actual_sync_state = database.get_sync_state()
		actual_sync_state['finalized_hash'] = bytes(actual_sync_state['finalized_hash'])
		actual_sync_state['last_synced_block_hash'] = bytes(actual_sync_state['last_synced_block_hash'])
		self.assertEqual(_create_sync_state(), actual_sync_state)

	def test_create_tables_and_upsert_sync_state_succeed_when_commit_clock_fails_without_observer(self):
		# Arrange:
		database = self.exit_stack.enter_context(SymbolDatabase(self.db_config, time_source=FailingClock()))
		drop_symbol_block_tables_if_present(database)
		self.addCleanup(drop_symbol_block_tables_if_present, database)

		# Act:
		database.create_tables()
		database.upsert_sync_state(_create_sync_state())

		# Assert:
		self.assertEqual(_create_sync_state(), fetch_normalized_sync_state(database))

	def test_commit_failure_notifies_observer_as_failed_attempt(self):
		# Arrange:
		commit_notifications = []
		clock = ScriptedClock([1.0, 1.25, 2.0, 2.75])
		database = self.exit_stack.enter_context(
			SymbolDatabase(
				self.db_config,
				commit_observer=lambda elapsed_seconds, succeeded: commit_notifications.append(
					(elapsed_seconds, succeeded)),
				time_source=clock))
		drop_symbol_block_tables_if_present(database)
		self.addCleanup(drop_symbol_block_tables_if_present, database)
		database.create_tables()
		original_connection = database.connection
		database.connection = FailingCommitConnection(original_connection)

		# Act:
		try:
			with self.assertRaisesRegex(RuntimeError, 'commit failed') as exception_context:
				database.upsert_sync_state(_create_sync_state())
		finally:
			try:
				database.connection.rollback()
			finally:
				database.connection = original_connection

		# Assert:
		self.assertEqual('commit failed', str(exception_context.exception))
		self.assertEqual([(0.25, True), (0.75, False)], commit_notifications)
		self.assertEqual(1, commit_notifications.count((0.75, False)))
		self.assertEqual(4, clock.call_count)
		self.assertIsNone(database.get_sync_state())

	def test_create_tables_and_upsert_sync_state_preserve_state_when_commit_clock_read_fails_with_observer(self):
		for failure_phase, clock_values in (
			('start', [RuntimeError('clock start failed'), 1.0, 2.0, 2.25]),
			('end', [1.0, RuntimeError('clock end failed'), 2.0, 2.25])
		):
			with self.subTest(failure_phase=failure_phase):
				with ExitStack() as database_stack:
					# Arrange:
					commit_notifications = []
					clock = ScriptedClock(clock_values)
					database = database_stack.enter_context(SymbolDatabase(
						self.db_config,
						commit_observer=lambda elapsed_seconds, succeeded: commit_notifications.append(  # pylint: disable=cell-var-from-loop
							(elapsed_seconds, succeeded)),
						time_source=clock))
					drop_symbol_block_tables_if_present(database)
					database_stack.callback(drop_symbol_block_tables_if_present, database)

					# Act:
					database.create_tables()
					database.upsert_sync_state(_create_sync_state())

					# Assert:
					self.assertEqual([(None, True), (0.25, True)], commit_notifications)
					self.assertEqual(4, clock.call_count)
					self.assertEqual(_create_sync_state(), fetch_normalized_sync_state(database))

	def test_upsert_sync_state_preserves_commit_exception_when_commit_observer_also_fails(self):
		# Arrange:
		database = self.exit_stack.enter_context(SymbolDatabase(
			self.db_config,
			commit_observer=FailingCommitObserver(),
			time_source=lambda: 0))
		drop_symbol_block_tables_if_present(database)
		self.addCleanup(drop_symbol_block_tables_if_present, database)
		database.create_tables()
		original_connection = database.connection
		database.connection = FailingCommitConnection(original_connection)

		# Act:
		try:
			with self.assertRaisesRegex(RuntimeError, 'commit failed') as exception_context:
				database.upsert_sync_state(_create_sync_state())
		finally:
			try:
				database.connection.rollback()
			finally:
				database.connection = original_connection

		# Assert:
		self.assertEqual('commit failed', str(exception_context.exception))

	def test_create_tables_creates_symbol_namespace_columns(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, column_name, udt_name, is_nullable, character_maximum_length
			FROM information_schema.columns
			WHERE table_name IN ('symbol_namespaces', 'symbol_alias_names')
			ORDER BY table_name, ordinal_position
			''')
		self.assertEqual([
			('symbol_alias_names', 'artifact_type', 'symbol_alias_artifact_type', 'NO', None),
			('symbol_alias_names', 'artifact_id', 'varchar', 'NO', None),
			('symbol_alias_names', 'name', 'varchar', 'NO', None),
			('symbol_alias_names', 'updated_at_height', 'int8', 'NO', None),
			('symbol_namespaces', 'namespace_id', 'varchar', 'NO', 16),
			('symbol_namespaces', 'parent_id', 'varchar', 'YES', 16),
			('symbol_namespaces', 'root_id', 'varchar', 'NO', 16),
			('symbol_namespaces', 'name', 'varchar', 'YES', None),
			('symbol_namespaces', 'full_name', 'varchar', 'YES', None),
			('symbol_namespaces', 'depth', 'int4', 'NO', None),
			('symbol_namespaces', 'registration_type', 'symbol_namespace_registration_type', 'NO', None),
			('symbol_namespaces', 'owner_address', 'bytea', 'NO', None),
			('symbol_namespaces', 'start_height', 'int8', 'NO', None),
			('symbol_namespaces', 'end_height', 'int8', 'YES', None),
			('symbol_namespaces', 'alias_type', 'symbol_namespace_alias_type', 'NO', None),
			('symbol_namespaces', 'alias_mosaic_id', 'varchar', 'YES', 16),
			('symbol_namespaces', 'alias_address', 'bytea', 'YES', None),
			('symbol_namespaces', 'raw_payload', 'jsonb', 'NO', None),
			('symbol_namespaces', 'updated_at_height', 'int8', 'NO', None)
		], cursor.fetchall())

	def test_create_tables_creates_symbol_namespace_unique_constraints(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, constraint_type, string_agg(column_name, ',' ORDER BY ordinal_position)
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (constraint_name, table_schema, table_name)
			WHERE table_name IN ('symbol_namespaces', 'symbol_alias_names')
				AND constraint_type IN ('PRIMARY KEY', 'UNIQUE')
			GROUP BY table_name, constraint_type, constraint_name
			ORDER BY table_name, constraint_type, constraint_name
			''')
		self.assertEqual([
			('symbol_alias_names', 'UNIQUE', 'artifact_type,artifact_id,name'),
			('symbol_namespaces', 'PRIMARY KEY', 'namespace_id'),
			('symbol_namespaces', 'UNIQUE', 'full_name')
		], cursor.fetchall())

	def test_create_tables_creates_symbol_namespace_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname, tablename, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND (tablename = 'symbol_namespaces' OR tablename = 'symbol_alias_names')
				AND indexname LIKE 'idx_symbol_%'
			ORDER BY indexname
			''')
		self.assertEqual([
			(
				'idx_symbol_alias_names_artifact_id',
				'symbol_alias_names',
				'CREATE INDEX idx_symbol_alias_names_artifact_id ON public.symbol_alias_names USING btree (artifact_id)'
			),
			(
				'idx_symbol_alias_names_name',
				'symbol_alias_names',
				'CREATE INDEX idx_symbol_alias_names_name ON public.symbol_alias_names USING btree (name)'
			),
			(
				'idx_symbol_alias_names_updated_height',
				'symbol_alias_names',
				'CREATE INDEX idx_symbol_alias_names_updated_height ON public.symbol_alias_names USING btree (updated_at_height)'
			),
			(
				'idx_symbol_namespaces_alias_address',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_alias_address ON public.symbol_namespaces USING btree (alias_address)'
			),
			(
				'idx_symbol_namespaces_alias_height',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_alias_height ON public.symbol_namespaces USING btree (alias_type, start_height DESC)'
			),
			(
				'idx_symbol_namespaces_alias_mosaic',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_alias_mosaic ON public.symbol_namespaces USING btree (alias_mosaic_id)'
			),
			(
				'idx_symbol_namespaces_alias_registration_height',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_alias_registration_height ON public.symbol_namespaces '
				'USING btree (alias_type, registration_type, start_height DESC)'
			),
			(
				'idx_symbol_namespaces_end_height',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_end_height ON public.symbol_namespaces USING btree (end_height)'
			),
			(
				'idx_symbol_namespaces_name',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_name ON public.symbol_namespaces USING btree (name)'
			),
			(
				'idx_symbol_namespaces_owner_height',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_owner_height ON public.symbol_namespaces USING btree (owner_address, start_height DESC)'
			),
			(
				'idx_symbol_namespaces_parent',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_parent ON public.symbol_namespaces USING btree (parent_id)'
			),
			(
				'idx_symbol_namespaces_registration',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_registration ON public.symbol_namespaces USING btree (registration_type)'
			),
			(
				'idx_symbol_namespaces_registration_height',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_registration_height ON public.symbol_namespaces '
				'USING btree (start_height DESC, namespace_id)'
			),
			(
				'idx_symbol_namespaces_root',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_root ON public.symbol_namespaces USING btree (root_id)'
			),
			(
				'idx_symbol_namespaces_updated_height',
				'symbol_namespaces',
				'CREATE INDEX idx_symbol_namespaces_updated_height ON public.symbol_namespaces USING btree (updated_at_height)'
			)
		], cursor.fetchall())

	def test_create_tables_creates_symbol_mosaic_columns(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable
			FROM information_schema.columns
			WHERE table_name = 'symbol_mosaics'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('mosaic_id', 'varchar', 'NO'),
			('owner_address', 'bytea', 'NO'),
			('start_height', 'int8', 'NO'),
			('duration', 'int8', 'NO'),
			('expiration_height', 'int8', 'YES'),
			('supply', 'int8', 'NO'),
			('divisibility', 'int4', 'NO'),
			('flags', 'int4', 'NO'),
			('supply_mutable', 'bool', 'NO'),
			('transferable', 'bool', 'NO'),
			('restrictable', 'bool', 'NO'),
			('revokable', 'bool', 'NO'),
			('alias_names', 'jsonb', 'NO'),
			('raw_payload', 'jsonb', 'NO'),
			('updated_at_height', 'int8', 'NO')
		], cursor.fetchall())

	def test_create_tables_creates_symbol_mosaic_id_with_expected_length(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT udt_name, character_maximum_length
			FROM information_schema.columns
			WHERE table_name = 'symbol_mosaics' AND column_name = 'mosaic_id'
			''')
		self.assertEqual([('varchar', 16)], cursor.fetchall())

	def test_create_tables_creates_symbol_mosaic_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public' AND tablename = 'symbol_mosaics' AND indexname LIKE 'idx_symbol_mosaics%'
			ORDER BY indexname
		''')
		self.assertEqual([
			(
				'idx_symbol_mosaics_expiration',
				'CREATE INDEX idx_symbol_mosaics_expiration ON public.symbol_mosaics USING btree (expiration_height)'
			),
			(
				'idx_symbol_mosaics_owner',
				'CREATE INDEX idx_symbol_mosaics_owner ON public.symbol_mosaics USING btree (owner_address)'
			),
			(
				'idx_symbol_mosaics_restrictable',
				'CREATE INDEX idx_symbol_mosaics_restrictable ON public.symbol_mosaics USING btree (restrictable)'
			),
			(
				'idx_symbol_mosaics_revokable',
				'CREATE INDEX idx_symbol_mosaics_revokable ON public.symbol_mosaics USING btree (revokable)'
			),
			(
				'idx_symbol_mosaics_start_height_desc',
				'CREATE INDEX idx_symbol_mosaics_start_height_desc ON public.symbol_mosaics USING btree (start_height DESC, mosaic_id)'
			),
			(
				'idx_symbol_mosaics_supply',
				'CREATE INDEX idx_symbol_mosaics_supply ON public.symbol_mosaics USING btree (supply)'
			),
			(
				'idx_symbol_mosaics_supply_mutable',
				'CREATE INDEX idx_symbol_mosaics_supply_mutable ON public.symbol_mosaics USING btree (supply_mutable)'
			),
			(
				'idx_symbol_mosaics_transferable',
				'CREATE INDEX idx_symbol_mosaics_transferable ON public.symbol_mosaics USING btree (transferable)'
			),
			(
				'idx_symbol_mosaics_updated_height',
				'CREATE INDEX idx_symbol_mosaics_updated_height ON public.symbol_mosaics USING btree (updated_at_height)'
			)
		], cursor.fetchall())

	def test_create_tables_creates_symbol_mosaic_primary_key_constraint(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (constraint_name, table_schema, table_name)
			WHERE table_name = 'symbol_mosaics' AND constraint_type = 'PRIMARY KEY'
			ORDER BY column_name
			''')
		self.assertEqual([('PRIMARY KEY', 'mosaic_id')], cursor.fetchall())

	def test_create_tables_creates_symbol_mosaic_alias_names_default(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_mosaics' AND column_name = 'alias_names'
			''')
		self.assertEqual([('NO', "'[]'::jsonb")], cursor.fetchall())

	def test_create_tables_creates_symbol_metadata_columns(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, character_maximum_length
			FROM information_schema.columns
			WHERE table_name = 'symbol_metadata'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('composite_hash', 'bytea', 'NO', None),
			('metadata_type', 'symbol_metadata_type', 'NO', None),
			('scoped_metadata_key', 'varchar', 'NO', None),
			('source_address', 'bytea', 'NO', None),
			('target_address', 'bytea', 'YES', None),
			('target_id', 'varchar', 'YES', 16),
			('value_hex', 'text', 'NO', None),
			('value_utf8', 'text', 'NO', None),
			('raw_payload', 'jsonb', 'NO', None),
			('updated_at_height', 'int8', 'NO', None)
		], cursor.fetchall())

	def test_create_tables_creates_symbol_metadata_enum(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT pg_type.typname, enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname = 'symbol_metadata_type'
			ORDER BY enumsortorder
			''')
		self.assertEqual([
			('symbol_metadata_type', 'account'),
			('symbol_metadata_type', 'mosaic'),
			('symbol_metadata_type', 'namespace')
		], cursor.fetchall())

	def test_create_tables_creates_symbol_metadata_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([
			(
				'idx_symbol_metadata_scoped_key',
				'CREATE INDEX idx_symbol_metadata_scoped_key ON public.symbol_metadata USING btree (scoped_metadata_key)'
			),
			(
				'idx_symbol_metadata_source',
				'CREATE INDEX idx_symbol_metadata_source ON public.symbol_metadata USING btree (source_address)'
			),
			(
				'idx_symbol_metadata_target_address_height',
				'CREATE INDEX idx_symbol_metadata_target_address_height ON public.symbol_metadata '
				'USING btree (target_address, updated_at_height DESC, composite_hash)'
			),
			(
				'idx_symbol_metadata_target_address_type_height_hash',
				'CREATE INDEX idx_symbol_metadata_target_address_type_height_hash ON public.symbol_metadata '
				'USING btree (target_address, metadata_type, updated_at_height DESC, composite_hash)'
			),
			(
				'idx_symbol_metadata_target_id',
				'CREATE INDEX idx_symbol_metadata_target_id ON public.symbol_metadata USING btree (target_id)'
			),
			(
				'idx_symbol_metadata_type',
				'CREATE INDEX idx_symbol_metadata_type ON public.symbol_metadata USING btree (metadata_type)'
			),
			(
				'idx_symbol_metadata_type_target_id_height_hash',
				'CREATE INDEX idx_symbol_metadata_type_target_id_height_hash ON public.symbol_metadata '
				'USING btree (metadata_type, target_id, updated_at_height DESC, composite_hash)'
			),
			(
				'idx_symbol_metadata_updated_height',
				'CREATE INDEX idx_symbol_metadata_updated_height ON public.symbol_metadata USING btree (updated_at_height)'
			),
			('symbol_metadata_pkey', 'CREATE UNIQUE INDEX symbol_metadata_pkey ON public.symbol_metadata USING btree (composite_hash)')
		], fetch_symbol_metadata_indexes(cursor))

	def test_create_tables_preserves_symbol_metadata_rows_when_run_again(self):
		# Arrange:
		database = self._create_database()
		item = create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE')
		row = create_expected_metadata_row(
			item, 123, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello')
		database.upsert_metadata(row)

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual(row, find_metadata_row(database, row['composite_hash']))

	def test_create_tables_preserves_symbol_metadata_indexes_when_run_again(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		expected_indexes = fetch_symbol_metadata_indexes(cursor)

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual(expected_indexes, fetch_symbol_metadata_indexes(cursor))

	def test_upsert_namespace_persists_fresh_namespace_and_full_alias_row_set(self):
		# Arrange:
		database = self._create_database()
		namespace_row = _create_namespace_row()
		alias_name_rows = _create_alias_name_rows(namespace_row)

		# Act:
		database.upsert_namespace(namespace_row, alias_name_rows)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
				encode(owner_address, 'hex'), start_height, end_height, alias_type, alias_mosaic_id,
				encode(alias_address, 'hex'), raw_payload, updated_at_height
			FROM symbol_namespaces
			''')
		self.assertEqual([(
			NAMESPACE_ROOT_ID, None, NAMESPACE_ROOT_ID, 'root', 'root', 1, 'root',
			ADDRESS1.lower(), 1, None, 'mosaic', '72C0212E67A08BCE', None,
			{'namespace': {'level0': NAMESPACE_ROOT_ID}}, 10
		)], cursor.fetchall())
		cursor.execute(
			'SELECT artifact_type, artifact_id, name, updated_at_height FROM symbol_alias_names ORDER BY artifact_type')
		self.assertEqual([
			('mosaic', '72C0212E67A08BCE', 'root', 10),
			('namespace', NAMESPACE_ROOT_ID, 'root', 10)
		], cursor.fetchall())

	def test_upsert_namespace_replaces_stale_alias_rows_and_updates_current_state(self):
		# Arrange:
		database = self._create_database()
		original_row = _create_namespace_row()
		database.upsert_namespace(original_row, _create_alias_name_rows(original_row))
		updated_row = _create_namespace_row(
			alias_type='none',
			alias_mosaic_id=None,
			end_height=100,
			updated_at_height=20)

		# Act:
		database.upsert_namespace(updated_row, _create_alias_name_rows(updated_row))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT end_height, alias_type, alias_mosaic_id, updated_at_height FROM symbol_namespaces')
		self.assertEqual([(100, 'none', None, 20)], cursor.fetchall())
		cursor.execute(
			'SELECT artifact_type, artifact_id, name, updated_at_height FROM symbol_alias_names ORDER BY artifact_type')
		self.assertEqual([
			('namespace', 'A95F1F8A96159516', 'root', 20)
		], cursor.fetchall())

	def test_upsert_namespace_rolls_back_namespace_and_alias_changes_when_alias_insert_fails(self):
		# Arrange:
		database = self._create_database()
		original_row = _create_namespace_row(
			alias_mosaic_id='mosaic-original',
			raw_payload={'namespace': {'state': 'original'}},
			observed_height=10)
		original_alias_rows = [
			{'artifact_type': 'namespace', 'artifact_id': original_row['namespace_id'], 'name': original_row['full_name'], 'updated_at_height': 10},
			{'artifact_type': 'mosaic', 'artifact_id': 'mosaic-original', 'name': original_row['full_name'], 'updated_at_height': 10},
			{'artifact_type': 'account', 'artifact_id': 'account-original', 'name': original_row['full_name'], 'updated_at_height': 10}
		]
		database.upsert_namespace(original_row, original_alias_rows)
		updated_row = _create_namespace_row(
			alias_type='address',
			alias_mosaic_id=None,
			alias_address=bytes.fromhex(ADDRESS2),
			raw_payload={'namespace': {'state': 'updated'}},
			observed_height=20)

		# Act:
		with self.assertRaises(PsycopgError):
			database.upsert_namespace(updated_row, [
				{'artifact_type': 'namespace', 'artifact_id': updated_row['namespace_id'], 'name': updated_row['full_name'], 'updated_at_height': 20},
				{'artifact_type': 'invalid', 'artifact_id': 'invalid', 'name': updated_row['full_name'], 'updated_at_height': 20}
			])

		# Assert:
		self.assertEqual(
			([
				(NAMESPACE_ROOT_ID, None, NAMESPACE_ROOT_ID, 'root', 'root', 1, 'root',
					ADDRESS1.lower(), 1, None, 'mosaic', 'mosaic-original', None,
					{'namespace': {'state': 'original'}}, 10)
			], [
				('mosaic', 'mosaic-original', 'root', 10),
				('namespace', NAMESPACE_ROOT_ID, 'root', 10),
				('account', 'account-original', 'root', 10)
			]),
			fetch_namespace_state(database.connection))

	def test_apply_namespace_entries_preserves_mixed_upsert_and_delete_input_order(self):
		# Arrange:
		database = self._create_database()
		namespace_a_before = _create_namespace_row(
			full_name='a',
			alias_mosaic_id='mosaic-a-old',
			raw_payload={'namespace': {'state': 'a-before'}},
			observed_height=1)
		namespace_b_before = _create_namespace_row(
			'B95F1F8A96159516',
			'b',
			1,
			alias_mosaic_id='mosaic-b-old',
			raw_payload={'namespace': {'state': 'b-before'}})
		database.upsert_namespace(namespace_a_before, [
			{'artifact_type': 'namespace', 'artifact_id': NAMESPACE_ROOT_ID, 'name': 'a', 'updated_at_height': 1},
			{'artifact_type': 'mosaic', 'artifact_id': 'mosaic-a-old', 'name': 'a', 'updated_at_height': 1},
			{'artifact_type': 'account', 'artifact_id': 'account-a-old', 'name': 'a', 'updated_at_height': 1}
		])
		database.upsert_namespace(namespace_b_before, [
			{'artifact_type': 'namespace', 'artifact_id': 'B95F1F8A96159516', 'name': 'b', 'updated_at_height': 1},
			{'artifact_type': 'mosaic', 'artifact_id': 'mosaic-b-old', 'name': 'b', 'updated_at_height': 1}
		])
		namespace_a_after = _create_namespace_row(
			parent_id='B95F1F8A96159516',
			root_id=NAMESPACE_SUB_SUB_ID,
			name='a',
			full_name='a',
			depth=2,
			registration_type='child',
			owner_address=bytes.fromhex(ADDRESS2),
			start_height=7,
			end_height=100,
			alias_mosaic_id='mosaic-a-new',
			raw_payload={'namespace': {'state': 'a-after'}},
			observed_height=2)
		namespace_b_after = _create_namespace_row(
			'B95F1F8A96159516',
			'b',
			2,
			alias_mosaic_id='mosaic-b-new',
			raw_payload={'namespace': {'state': 'b-after'}})
		namespace_a_after_alias_rows = [
			{'artifact_type': 'namespace', 'artifact_id': NAMESPACE_ROOT_ID, 'name': 'a', 'updated_at_height': 2},
			{'artifact_type': 'mosaic', 'artifact_id': 'mosaic-a-new', 'name': 'a', 'updated_at_height': 2}
		]
		namespace_b_after_alias_rows = [
			{'artifact_type': 'namespace', 'artifact_id': 'B95F1F8A96159516', 'name': 'b', 'updated_at_height': 2},
			{'artifact_type': 'mosaic', 'artifact_id': 'mosaic-b-new', 'name': 'b', 'updated_at_height': 2}
		]

		# The production caller currently emits at most one entry per namespace ID.
		# Mixed duplicate entries defensively verify input-order processing, where the later entry determines the final state.
		# Act:
		database.apply_namespace_entries([
			{'namespace_id': NAMESPACE_ROOT_ID},
			{'row': namespace_a_after, 'alias_rows': namespace_a_after_alias_rows},
			{'row': namespace_b_after, 'alias_rows': namespace_b_after_alias_rows},
			{'namespace_id': 'B95F1F8A96159516'}
		])

		# Assert:
		self.assertEqual(([
			(NAMESPACE_ROOT_ID, 'B95F1F8A96159516', NAMESPACE_SUB_SUB_ID, 'a', 'a', 2, 'child',
				ADDRESS2.lower(), 7, 100, 'mosaic', 'mosaic-a-new', None,
				{'namespace': {'state': 'a-after'}}, 2)
		], [
			('mosaic', 'mosaic-a-new', 'a', 2),
			('namespace', NAMESPACE_ROOT_ID, 'a', 2)
		]), fetch_namespace_state(database.connection))

	def test_apply_namespace_entries_accepts_empty_entries(self):
		# Arrange:
		database = self._create_database()
		namespace_row = _create_namespace_row()
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))
		original_state = fetch_namespace_state(database.connection)

		# Act:
		database.apply_namespace_entries([])

		# Assert:
		self.assertEqual(original_state, fetch_namespace_state(database.connection))

	def test_apply_namespace_entries_rolls_back_all_entries_when_later_alias_insert_fails(self):
		# Arrange:
		database = self._create_database()
		original_row = _create_namespace_row(observed_height=1)
		deleted_row = _create_namespace_row('B95F1F8A96159516', 'gone', 1)
		database.upsert_namespace(original_row, _create_alias_name_rows(original_row))
		database.upsert_namespace(deleted_row, _create_alias_name_rows(deleted_row))
		original_state = fetch_namespace_state(database.connection)
		updated_row = _create_namespace_row(
			end_height=100,
			raw_payload={'namespace': {'state': 'updated'}},
			observed_height=2)
		invalid_row = _create_namespace_row(NAMESPACE_SUB_ID, 'invalid', 2)

		# Act:
		with self.assertRaises(PsycopgError):
			database.apply_namespace_entries([
				{'row': updated_row, 'alias_rows': _create_alias_name_rows(updated_row)},
				{'namespace_id': deleted_row['namespace_id']},
				{'row': invalid_row, 'alias_rows': [{
					'artifact_type': 'invalid',
					'artifact_id': 'invalid',
					'name': 'invalid',
					'updated_at_height': 2
				}]}
			])

		# Assert:
		self.assertEqual(original_state, fetch_namespace_state(database.connection))

	def test_upsert_namespace_updates_every_non_key_column_while_retaining_namespace_id(self):
		# Arrange:
		database = self._create_database()
		database.upsert_namespace(_create_namespace_row(), _create_alias_name_rows(_create_namespace_row()))
		# Give every non-key column a different value so omissions from ON CONFLICT DO UPDATE are observable,
		# while namespace_id remains the conflict key.
		updated_row = _create_namespace_row(
			parent_id=NAMESPACE_ROOT_ID,
			root_id=NAMESPACE_SUB_ID,
			name='child',
			full_name='root.child',
			depth=2,
			registration_type='child',
			owner_address=bytes.fromhex(ADDRESS2),
			start_height=7,
			end_height=100,
			alias_type='address',
			alias_mosaic_id=None,
			alias_address=bytes.fromhex(ADDRESS3),
			raw_payload={'namespace': {'level0': NAMESPACE_SUB_ID, 'level1': NAMESPACE_ROOT_ID}},
			updated_at_height=20)
		updated_alias_rows = [{
			'artifact_type': 'namespace',
			'artifact_id': updated_row['namespace_id'],
			'name': updated_row['full_name'],
			'updated_at_height': updated_row['updated_at_height']
		}]

		# Act:
		database.upsert_namespace(updated_row, updated_alias_rows)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
				encode(owner_address, 'hex'), start_height, end_height, alias_type, alias_mosaic_id,
				encode(alias_address, 'hex'), raw_payload, updated_at_height
			FROM symbol_namespaces
			''')
		self.assertEqual([(
			NAMESPACE_ROOT_ID, NAMESPACE_ROOT_ID, NAMESPACE_SUB_ID, 'child', 'root.child', 2, 'child',
			ADDRESS2.lower(), 7, 100, 'address', None, ADDRESS3.lower(),
			{'namespace': {'level0': NAMESPACE_SUB_ID, 'level1': NAMESPACE_ROOT_ID}}, 20
		)], cursor.fetchall())

	def test_upsert_namespace_replaces_stale_mosaic_and_account_alias_rows(self):
		# Arrange:
		database = self._create_database()
		original_row = _create_namespace_row()
		database.upsert_namespace(original_row, [
			{'artifact_type': 'namespace', 'artifact_id': original_row['namespace_id'], 'name': original_row['full_name'], 'updated_at_height': 10},
			{'artifact_type': 'mosaic', 'artifact_id': 'mosaic-a', 'name': original_row['full_name'], 'updated_at_height': 10},
			{'artifact_type': 'account', 'artifact_id': 'account-a', 'name': original_row['full_name'], 'updated_at_height': 10}
		])
		other_row = _create_namespace_row(NAMESPACE_SUB_ID, 'other')
		database.upsert_namespace(other_row, _create_alias_name_rows(other_row))
		updated_row = _create_namespace_row(alias_mosaic_id='mosaic-b', updated_at_height=20)

		# Act:
		database.upsert_namespace(updated_row, [
			{'artifact_type': 'namespace', 'artifact_id': updated_row['namespace_id'], 'name': updated_row['full_name'], 'updated_at_height': 20},
			{'artifact_type': 'mosaic', 'artifact_id': 'mosaic-b', 'name': updated_row['full_name'], 'updated_at_height': 20}
		])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT artifact_type, artifact_id, name, updated_at_height FROM symbol_alias_names ORDER BY name, artifact_type, artifact_id')
		self.assertEqual([
			('mosaic', '72C0212E67A08BCE', 'other', 10),
			('namespace', NAMESPACE_SUB_ID, 'other', 10),
			('mosaic', 'mosaic-b', 'root', 20),
			('namespace', NAMESPACE_ROOT_ID, 'root', 20)
		], cursor.fetchall())

	def test_delete_namespace_removes_only_its_derived_alias_rows(self):
		# Arrange:
		database = self._create_database()
		deleted_row = _create_namespace_row()
		kept_row = _create_namespace_row(NAMESPACE_SUB_ID, 'other')
		database.upsert_namespace(deleted_row, _create_alias_name_rows(deleted_row))
		database.upsert_namespace(kept_row, _create_alias_name_rows(kept_row))

		# Act:
		database.delete_namespace(deleted_row['namespace_id'])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT namespace_id FROM symbol_namespaces ORDER BY namespace_id')
		self.assertEqual([(NAMESPACE_SUB_ID,)], cursor.fetchall())
		cursor.execute('SELECT artifact_type, artifact_id, name FROM symbol_alias_names ORDER BY artifact_type')
		self.assertEqual([
			('mosaic', '72C0212E67A08BCE', 'other'),
			('namespace', NAMESPACE_SUB_ID, 'other')
		], cursor.fetchall())

	def test_delete_namespace_is_noop_when_namespace_id_is_missing(self):
		# Arrange:
		database = self._create_database()
		namespace_row = _create_namespace_row()
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))

		# Act:
		database.delete_namespace('0000000000000000')

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT namespace_id, full_name FROM symbol_namespaces')
		self.assertEqual([(NAMESPACE_ROOT_ID, 'root')], cursor.fetchall())
		cursor.execute('SELECT artifact_type, artifact_id, name FROM symbol_alias_names ORDER BY artifact_type')
		self.assertEqual([
			('mosaic', '72C0212E67A08BCE', 'root'),
			('namespace', NAMESPACE_ROOT_ID, 'root')
		], cursor.fetchall())

	def test_get_namespace_ids_updated_from_height_returns_only_matching_ids_sorted_by_namespace_id(self):
		# Arrange:
		database = self._create_database()
		for namespace_id, observed_height in [
			('B95F1F8A96159516', 4),
			(NAMESPACE_ROOT_ID, 5),
			(NAMESPACE_SUB_ID, 3)
		]:
			row = _create_namespace_row(namespace_id, namespace_id, observed_height)
			database.upsert_namespace(row, _create_alias_name_rows(row))

		# Act:
		namespace_ids = database.get_namespace_ids_updated_from_height(4)

		# Assert:
		self.assertEqual([NAMESPACE_ROOT_ID, 'B95F1F8A96159516'], namespace_ids)

	def test_get_namespace_ids_by_root_ids_returns_only_depth_ordered_descendants_for_requested_roots(self):
		# Arrange:
		database = self._create_database()
		root_id = NAMESPACE_ROOT_ID
		first_child_id = NAMESPACE_SUB_ID
		second_child_id = 'F74B99BA41F4AFEE'
		grandchild_id = NAMESPACE_SUB_SUB_ID
		other_root_id = 'B95F1F8A96159516'
		other_child_id = 'G74B99BA41F4AFEE'
		unrequested_root_id = 'D95F1F8A96159516'
		rows = [
			_create_namespace_row(
				grandchild_id,
				'root.child.grandchild',
				10,
				parent_id=first_child_id,
				root_id=root_id,
				depth=3,
				registration_type='child'),
			_create_namespace_row(
				second_child_id,
				'root.second-child',
				10,
				parent_id=root_id,
				root_id=root_id,
				depth=2,
				registration_type='child'),
			_create_namespace_row(
				other_child_id,
				'other.child',
				10,
				parent_id=other_root_id,
				root_id=other_root_id,
				depth=2,
				registration_type='child'),
			_create_namespace_row(root_id, 'root', 10),
			_create_namespace_row(
				first_child_id,
				'root.child',
				10,
				parent_id=root_id,
				root_id=root_id,
				depth=2,
				registration_type='child'),
			_create_namespace_row(other_root_id, 'other', 10),
			_create_namespace_row(unrequested_root_id, 'unrequested', 10),
		]
		for row in rows:
			database.upsert_namespace(row, _create_alias_name_rows(row))

		# Act:
		descendants_by_root = database.get_namespace_ids_by_root_ids([other_root_id, root_id, other_root_id])

		# Assert:
		self.assertEqual({
			root_id: [first_child_id, second_child_id, grandchild_id],
			other_root_id: [other_child_id]
		}, descendants_by_root)

	def test_get_namespace_ids_by_root_ids_returns_empty_for_empty_input(self):
		# Arrange:
		database = self._create_database()

		# Act:
		descendants_by_root = database.get_namespace_ids_by_root_ids([])

		# Assert:
		self.assertEqual({}, descendants_by_root)

	def test_get_namespace_ids_by_root_ids_returns_empty_for_child_id(self):
		# Arrange:
		database = self._create_database()
		root_id = NAMESPACE_ROOT_ID
		child_id = NAMESPACE_SUB_ID
		root_row = _create_namespace_row(root_id, 'root', 10)
		child_row = _create_namespace_row(
			child_id,
			'root.child',
			10,
			parent_id=root_id,
			root_id=root_id,
			depth=2,
			registration_type='child')
		database.upsert_namespace(root_row, _create_alias_name_rows(root_row))
		database.upsert_namespace(child_row, _create_alias_name_rows(child_row))

		# Act:
		descendants_by_root = database.get_namespace_ids_by_root_ids([child_id])

		# Assert:
		self.assertEqual({}, descendants_by_root)

	def test_upsert_mosaic_derives_empty_alias_names_without_alias_rows(self):
		# Arrange:
		database = self._create_database()
		row = create_expected_mosaic_row(create_mosaic_item(), 123)

		# Act:
		database.upsert_mosaic(row)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT alias_names FROM symbol_mosaics WHERE mosaic_id = %s', (row['mosaic_id'],))
		self.assertEqual([([],)], cursor.fetchall())

	def test_upsert_mosaic_derives_alias_names_sorted_from_alias_rows(self):
		# Arrange:
		database = self._create_database()
		row = create_expected_mosaic_row(create_mosaic_item(), 123)
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			INSERT INTO symbol_alias_names (artifact_type, artifact_id, name, updated_at_height)
			VALUES ('mosaic', %s, 'zeta', 123), ('mosaic', %s, 'alpha', 123)
			''',
			(row['mosaic_id'], row['mosaic_id']))
		database.connection.commit()

		# Act:
		database.upsert_mosaic(row)

		# Assert:
		cursor.execute('SELECT alias_names FROM symbol_mosaics WHERE mosaic_id = %s', (row['mosaic_id'],))
		self.assertEqual([(['alpha', 'zeta'],)], cursor.fetchall())

	def test_upsert_mosaic_derives_alias_names_only_from_mosaic_alias_rows(self):
		# Arrange:
		database = self._create_database()
		row = create_expected_mosaic_row(create_mosaic_item(), 123)
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			INSERT INTO symbol_alias_names (artifact_type, artifact_id, name, updated_at_height)
			VALUES ('mosaic', %s, 'mosaic-name', 123), ('namespace', %s, 'namespace-decoy', 123)
			''',
			(row['mosaic_id'], row['mosaic_id']))
		database.connection.commit()

		# Act:
		database.upsert_mosaic(row)

		# Assert:
		cursor.execute('SELECT alias_names FROM symbol_mosaics WHERE mosaic_id = %s', (row['mosaic_id'],))
		self.assertEqual([(['mosaic-name'],)], cursor.fetchall())

	def test_upsert_mosaic_updates_all_non_key_columns(self):
		# Arrange:
		database = self._create_database()
		original_row = create_expected_mosaic_row(create_mosaic_item(), 123)
		database.upsert_mosaic(original_row)
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			INSERT INTO symbol_alias_names (artifact_type, artifact_id, name, updated_at_height)
			VALUES ('mosaic', %s, 'updated-name', 456)
			''',
			(original_row['mosaic_id'],))
		database.connection.commit()
		updated_row = create_expected_mosaic_row(
			create_mosaic_item(
				owner_address='11' * 24,
				start_height='4', duration='7', supply='99', divisibility=3, flags=9),
			456,
			expiration_height=11,
			supply_mutable=True,
			transferable=False,
			restrictable=False,
			revokable=True)
		updated_row['mosaic_id'] = original_row['mosaic_id']

		# Act:
		database.upsert_mosaic(updated_row)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT encode(owner_address, 'hex'), start_height, duration, expiration_height, supply, divisibility,
				flags, supply_mutable, transferable, restrictable, revokable, alias_names, raw_payload, updated_at_height
			FROM symbol_mosaics WHERE mosaic_id = %s
			''',
			(original_row['mosaic_id'],))
		self.assertEqual([(
			updated_row['owner_address'].hex(), 4, 7, 11, 99, 3, 9, True, False, False, True, ['updated-name'],
			updated_row['raw_payload'], 456
		)], cursor.fetchall())

	def test_upsert_mosaic_rolls_back_failed_write_and_keeps_connection_usable(self):
		# Arrange:
		database = self._create_database()
		valid_row = create_expected_mosaic_row(create_mosaic_item(), 123)
		invalid_row = {**valid_row, 'owner_address': None}

		# Act:
		with self.assertRaises(PsycopgError):
			database.upsert_mosaic(invalid_row)
		self.assertEqual([], fetch_mosaic_state(database))
		database.upsert_mosaic(valid_row)

		# Assert:
		self.assertEqual(valid_row['mosaic_id'], fetch_mosaic_state(database)[0].mosaic_id)

	def test_upsert_metadata_persists_fresh_insert_as_a_full_row(self):
		# Arrange:
		database = self._create_database()
		item = create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE')
		row = create_expected_metadata_row(
			item, 123, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello')

		# Act:
		database.upsert_metadata(row)

		# Assert:
		self.assertEqual(row, find_metadata_row(database, row['composite_hash']))

	def test_upsert_metadata_updates_all_non_key_columns_for_same_composite_hash(self):
		# Arrange:
		database = self._create_database()
		original_item = create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE')
		database.upsert_metadata(create_expected_metadata_row(
			original_item, 123, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello'))
		updated_item = create_metadata_item(
			metadata_type=2,
			scoped_metadata_key='0102030405060708',
			source_address='12' * 24,
			target_address='13' * 24,
			target_id='A95F1F8A96159516',
			value='776F726C64',
			composite_hash='11' * 32,
			item_id='updated-metadata-item-id')
		updated_row = create_expected_metadata_row(
			updated_item, 456, composite_hash=bytes.fromhex('11' * 32), metadata_type='namespace',
			scoped_metadata_key='0102030405060708', source_address=bytes.fromhex('12' * 24),
			target_address=bytes.fromhex('13' * 24), target_id='A95F1F8A96159516', value_hex='776F726C64',
			value_utf8='world')

		# Act:
		database.upsert_metadata(updated_row)

		# Assert:
		self.assertEqual(updated_row, find_metadata_row(database, updated_row['composite_hash']))

	def test_upsert_metadata_failed_update_preserves_existing_row(self):
		# Arrange:
		database = self._create_database()
		original_item = create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE')
		original_row = create_expected_metadata_row(
			original_item, 123, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello')
		database.upsert_metadata(original_row)
		invalid_row = {**original_row, 'value_utf8': None}

		# Act:
		with self.assertRaises(PsycopgError):
			database.upsert_metadata(invalid_row)

		# Assert:
		self.assertEqual(original_row, find_metadata_row(database, original_row['composite_hash']))

	def test_upsert_metadata_keeps_connection_usable_after_failed_update(self):
		# Arrange:
		database = self._create_database()
		original_item = create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE')
		original_row = create_expected_metadata_row(
			original_item, 123, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello')
		database.upsert_metadata(original_row)
		invalid_row = {**original_row, 'value_utf8': None}
		updated_row = {
			**original_row,
			'value_hex': '776F726C64',
			'value_utf8': 'world',
			'updated_at_height': 456
		}

		# Act:
		with self.assertRaises(PsycopgError):
			database.upsert_metadata(invalid_row)
		database.upsert_metadata(updated_row)

		# Assert:
		self.assertEqual(updated_row, find_metadata_row(database, original_row['composite_hash']))

	def test_delete_metadata_by_key_deletes_only_the_exact_null_target_id_key(self):
		# Arrange:
		database = self._create_database()
		common_item = create_metadata_item(
			metadata_type=0,
			composite_hash='11' * 32,
			target_id='0000000000000000')
		null_target_row = create_expected_metadata_row(
			common_item, 123, composite_hash=bytes.fromhex('11' * 32), metadata_type='account',
			target_id=None, value_utf8='hello')
		value_target_row = {
			**null_target_row,
			'composite_hash': bytes.fromhex('22' * 32),
			'metadata_type': 'mosaic',
			'target_id': '0000000000000001'
		}
		database.upsert_metadata(null_target_row)
		database.upsert_metadata(value_target_row)
		metadata_key = {
			'metadata_type': 'account',
			'source_address': null_target_row['source_address'],
			'target_address': null_target_row['target_address'],
			'scoped_metadata_key': null_target_row['scoped_metadata_key'],
			'target_id': None
		}

		# Act:
		database.delete_metadata_by_key(metadata_key)

		# Assert:
		self.assertIsNone(find_metadata_row(database, null_target_row['composite_hash']))
		self.assertEqual(value_target_row, find_metadata_row(database, value_target_row['composite_hash']))

	def test_delete_metadata_by_key_is_noop_for_missing_natural_key(self):
		# Arrange:
		database = self._create_database()
		item = create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE')
		row = create_expected_metadata_row(
			item, 123, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello')
		database.upsert_metadata(row)
		missing_key = {
			'metadata_type': row['metadata_type'],
			'source_address': row['source_address'],
			'target_address': row['target_address'],
			'scoped_metadata_key': 'FFFFFFFFFFFFFFFF',
			'target_id': row['target_id']
		}

		# Act:
		database.delete_metadata_by_key(missing_key)

		# Assert:
		self.assertEqual(row, find_metadata_row(database, row['composite_hash']))

	def test_get_metadata_keys_updated_from_height_returns_exact_keys_in_composite_hash_order(self):
		# Arrange:
		database = self._create_database()
		rows = [
			(create_metadata_item(
				metadata_type=1, composite_hash='33' * 32, target_id='72C0212E67A08BCE',
				scoped_metadata_key='0000000000000003'), 3, {
				'composite_hash': bytes.fromhex('33' * 32), 'metadata_type': 'mosaic',
				'scoped_metadata_key': '0000000000000003', 'source_address': bytes.fromhex(SOURCE_ADDRESS),
				'target_address': bytes.fromhex(TARGET_ADDRESS), 'target_id': '72C0212E67A08BCE',
				'value_hex': '68656C6C6F', 'value_utf8': 'hello'}),
			(create_metadata_item(
				metadata_type=2, composite_hash='11' * 32, target_id='A95F1F8A96159516',
				scoped_metadata_key='0000000000000004'), 4, {
				'composite_hash': bytes.fromhex('11' * 32), 'metadata_type': 'namespace',
				'scoped_metadata_key': '0000000000000004', 'source_address': bytes.fromhex(SOURCE_ADDRESS),
				'target_address': bytes.fromhex(TARGET_ADDRESS), 'target_id': 'A95F1F8A96159516',
				'value_hex': '68656C6C6F', 'value_utf8': 'hello'}),
			(create_metadata_item(metadata_type=0, composite_hash='22' * 32, scoped_metadata_key='0000000000000005'), 5, {
				'composite_hash': bytes.fromhex('22' * 32), 'metadata_type': 'account',
				'scoped_metadata_key': '0000000000000005', 'source_address': bytes.fromhex(SOURCE_ADDRESS),
				'target_address': bytes.fromhex(TARGET_ADDRESS), 'target_id': None,
				'value_hex': '68656C6C6F', 'value_utf8': 'hello'})
		]
		for item, height, normalized_row in rows:
			database.upsert_metadata(create_expected_metadata_row(
				item, height, **normalized_row))

		# Act:
		keys = database.get_metadata_keys_updated_from_height(4)

		# Assert:
		expected_keys = [
			{'metadata_type': 'namespace', 'source_address': bytes.fromhex(SOURCE_ADDRESS),
				'target_address': bytes.fromhex(TARGET_ADDRESS), 'scoped_metadata_key': '0000000000000004',
				'target_id': 'A95F1F8A96159516'},
			{'metadata_type': 'account', 'source_address': bytes.fromhex(SOURCE_ADDRESS),
				'target_address': bytes.fromhex(TARGET_ADDRESS), 'scoped_metadata_key': '0000000000000005',
				'target_id': None}
		]
		self.assertEqual(expected_keys, keys)

	def test_get_metadata_keys_updated_from_height_canonicalizes_hexadecimal_key_fields(self):
		# Arrange:
		database = self._create_database()
		row = create_expected_metadata_row(
			create_metadata_item(metadata_type=1), 4,
			composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			scoped_metadata_key='abcdef0123456789', target_id='1234567890abcdef', value_utf8='hello')
		database.upsert_metadata(row)

		# Act:
		keys = database.get_metadata_keys_updated_from_height(4)

		# Assert:
		self.assertEqual('ABCDEF0123456789', keys[0]['scoped_metadata_key'])
		self.assertEqual('1234567890ABCDEF', keys[0]['target_id'])

	def test_get_confirmed_metadata_keys_since_returns_all_types_in_parent_order(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(height) for height in range(1, 5)])
		metadata_types = (
			(TransactionType.ACCOUNT_METADATA.value, 'account'),
			(TransactionType.MOSAIC_METADATA.value, 'mosaic'),
			(TransactionType.NAMESPACE_METADATA.value, 'namespace'))
		entries = [
			create_transaction_entry(
				1, 'below-fork', type=TransactionType.ACCOUNT_METADATA.value,
				type_name=TRANSACTION_TYPE_LABELS[TransactionType.ACCOUNT_METADATA.value], target_address=b'below',
				body={'scopedMetadataKey': '0000000000000000'}),
			create_transaction_entry(
				2, 'account', type=metadata_types[0][0], type_name=TRANSACTION_TYPE_LABELS[metadata_types[0][0]],
				signer_address=b'signer-account', target_address=b'target-account',
				body={'scopedMetadataKey': 'abcdef0123456789'}),
			create_transaction_entry(
				2, 'mosaic', type=metadata_types[1][0], type_name=TRANSACTION_TYPE_LABELS[metadata_types[1][0]],
				signer_address=b'signer-mosaic', target_address=b'target-mosaic',
				body={'scopedMetadataKey': '1234567890abcdef', 'targetMosaicId': 'A95F1F8A96159516'},
				mosaic_rows=[{
					'mosaic_id': '72c0212e67a08bce', 'amount': 0, 'role': 'metadata_target', 'position': 0
				}]),
			create_transaction_entry(
				3, 'namespace', type=metadata_types[2][0], type_name=TRANSACTION_TYPE_LABELS[metadata_types[2][0]],
				signer_address=b'signer-namespace', target_address=b'target-namespace',
				body={'scopedMetadataKey': '0000000000000003', 'targetNamespaceId': 'a95f1f8a96159516'}),
			create_transaction_entry(4, 'ignored-transfer')
		]
		# Seed the higher parent height first so id-only ordering returns the wrong sequence.
		for height, height_entries in ((3, entries[3:4]), (2, entries[1:3]), (1, entries[:1]), (4, entries[4:])):
			database.upsert_transactions_for_height(height, height_entries)

		# Act:
		keys = database.get_confirmed_metadata_keys_since(2)

		# Assert:
		self.assertEqual([
			{'metadata_type': 'account', 'source_address': b'signer-account', 'target_address': b'target-account',
				'scoped_metadata_key': 'ABCDEF0123456789', 'target_id': None},
			{'metadata_type': 'mosaic', 'source_address': b'signer-mosaic', 'target_address': b'target-mosaic',
				'scoped_metadata_key': '1234567890ABCDEF', 'target_id': '72C0212E67A08BCE'},
			{'metadata_type': 'namespace', 'source_address': b'signer-namespace', 'target_address': b'target-namespace',
				'scoped_metadata_key': '0000000000000003', 'target_id': 'A95F1F8A96159516'}
		], keys)

	def test_get_confirmed_metadata_keys_since_rejects_invalid_relation_cardinality(self):
		for metadata_type, mosaic_rows, error in (
			(TransactionType.MOSAIC_METADATA.value, [], 'mosaic Metadata target relation count'),
			(TransactionType.ACCOUNT_METADATA.value, [{
				'mosaic_id': '0000000000000001', 'amount': 0, 'role': 'metadata_target', 'position': 0
			}], 'account Metadata target relation')):
			with self.subTest(metadata_type=metadata_type):
				# Arrange:
				database = self._create_database()
				database.upsert_blocks([_create_block(1)])
				body = {'scopedMetadataKey': '0000000000000001'}
				if TransactionType.MOSAIC_METADATA.value == metadata_type:
					body['targetMosaicId'] = '0000000000000001'
				database.upsert_transactions_for_height(1, [create_transaction_entry(
					1, f'metadata-{metadata_type}', type=metadata_type,
					type_name=TRANSACTION_TYPE_LABELS[metadata_type], target_address=b'target',
					body=body, mosaic_rows=mosaic_rows)])

				# Act + Assert:
				with self.assertRaisesRegex(ValueError, error):
					database.get_confirmed_metadata_keys_since(1)
				# Release the read transaction before the next subtest recreates the schema.
				database.connection.rollback()

	def test_get_confirmed_metadata_keys_since_rejects_duplicate_mosaic_relations(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1, 'duplicate-metadata-target', type=TransactionType.MOSAIC_METADATA.value,
			type_name=TRANSACTION_TYPE_LABELS[TransactionType.MOSAIC_METADATA.value], target_address=b'target',
			body={'scopedMetadataKey': '0000000000000001', 'targetMosaicId': '0000000000000001'},
			mosaic_rows=[{
				'mosaic_id': '0000000000000001', 'amount': 0, 'role': 'metadata_target', 'position': 0
			}])])
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			INSERT INTO symbol_transaction_mosaics (transaction_id, height, mosaic_id, amount, role, position)
			SELECT id, height, '0000000000000002', 0, 'metadata_target', 0 FROM symbol_transactions
			''')
		database.connection.commit()

		# Act + Assert:
		with self.assertRaisesRegex(ValueError, 'mosaic Metadata target relation count'):
			database.get_confirmed_metadata_keys_since(1)

	def test_get_confirmed_metadata_keys_since_rejects_non_object_body(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1, 'invalid-body', type=TransactionType.ACCOUNT_METADATA.value,
			type_name=TRANSACTION_TYPE_LABELS[TransactionType.ACCOUNT_METADATA.value],
			target_address=b'target', body=[])])

		# Act + Assert:
		with self.assertRaisesRegex(ValueError, 'Invalid confirmed Symbol account Metadata transaction body'):
			database.get_confirmed_metadata_keys_since(1)

	def test_get_confirmed_metadata_keys_since_rejects_invalid_relation_sentinel(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1, 'invalid-relation', type=TransactionType.MOSAIC_METADATA.value,
			type_name=TRANSACTION_TYPE_LABELS[TransactionType.MOSAIC_METADATA.value], target_address=b'target',
			body={'scopedMetadataKey': '0000000000000001', 'targetMosaicId': '0000000000000001'},
			mosaic_rows=[{
				'mosaic_id': '0000000000000001', 'amount': 1, 'role': 'metadata_target', 'position': 0
			}])])

		# Act + Assert:
		with self.assertRaisesRegex(ValueError, 'mosaic Metadata target relation at height 1'):
			database.get_confirmed_metadata_keys_since(1)

	def test_upsert_transactions_persists_private_metadata_target_relation_and_raw_payload(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		body = {'targetMosaicId': 'a95f1f8a96159516', 'scopedMetadataKey': '0000000000000001'}
		raw_payload = {'transaction': body.copy()}
		expected_body = copy.deepcopy(body)
		expected_raw_payload = copy.deepcopy(raw_payload)

		# Act:
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1, 'mosaic-metadata', type=TransactionType.MOSAIC_METADATA.value,
			type_name=TRANSACTION_TYPE_LABELS[TransactionType.MOSAIC_METADATA.value], body=body,
			raw_payload=raw_payload, mosaic_rows=[{
				'mosaic_id': '72c0212e67a08bce', 'amount': 0, 'role': 'metadata_target', 'position': 0
			}])])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT body, raw_payload FROM symbol_transactions')
		self.assertEqual([(expected_body, expected_raw_payload)], cursor.fetchall())
		cursor.execute('SELECT mosaic_id, amount, role, position FROM symbol_transaction_mosaics')
		self.assertEqual([('72C0212E67A08BCE', 0, 'metadata_target', 0)], cursor.fetchall())

	def test_upsert_namespace_refreshes_existing_mosaic_alias_names(self):
		# Arrange:
		database = self._create_database()
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(), 1))
		namespace_row = _create_namespace_row(alias_mosaic_id='72C0212E67A08BCE')

		# Act:
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT alias_names FROM symbol_mosaics')
		self.assertEqual([(['root'],)], cursor.fetchall())

	def test_upsert_namespace_refreshes_both_mosaics_when_alias_is_retargeted(self):
		# Arrange:
		database = self._create_database()
		first_mosaic_id = '72C0212E67A08BCE'
		second_mosaic_id = '0000000000000002'
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=first_mosaic_id), 1))
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=second_mosaic_id), 1))
		namespace_row = _create_namespace_row(alias_mosaic_id=first_mosaic_id)
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))
		retargeted_row = {**namespace_row, 'alias_mosaic_id': second_mosaic_id}

		# Act:
		database.upsert_namespace(retargeted_row, _create_alias_name_rows(retargeted_row))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT mosaic_id, alias_names FROM symbol_mosaics ORDER BY mosaic_id')
		self.assertEqual([
			(second_mosaic_id, ['root']),
			(first_mosaic_id, [])
		], cursor.fetchall())

	def test_delete_namespace_refreshes_mosaic_alias_names_to_empty(self):
		# Arrange:
		database = self._create_database()
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(), 1))
		namespace_row = _create_namespace_row(alias_mosaic_id='72C0212E67A08BCE')
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))

		# Act:
		database.delete_namespace(namespace_row['namespace_id'])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT alias_names FROM symbol_mosaics')
		self.assertEqual([([],)], cursor.fetchall())

	def test_delete_namespace_preserves_other_mosaic_alias_names(self):
		# Arrange:
		database = self._create_database()
		mosaic_row = create_expected_mosaic_row(create_mosaic_item(), 1)
		database.upsert_mosaic(mosaic_row)
		deleted_namespace_row = _create_namespace_row(NAMESPACE_ROOT_ID, 'deleted')
		kept_namespace_row = _create_namespace_row(NAMESPACE_SUB_ID, 'kept')
		database.upsert_namespace(deleted_namespace_row, _create_alias_name_rows(deleted_namespace_row))
		database.upsert_namespace(kept_namespace_row, _create_alias_name_rows(kept_namespace_row))

		# Act:
		database.delete_namespace(deleted_namespace_row['namespace_id'])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT mosaic_id, alias_names FROM symbol_mosaics')
		self.assertEqual([(mosaic_row['mosaic_id'], ['kept'])], cursor.fetchall())

	def test_upsert_namespace_alias_for_missing_mosaic_is_a_noop(self):
		# Arrange:
		database = self._create_database()
		namespace_row = _create_namespace_row(alias_mosaic_id='0000000000000002')

		# Act:
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT artifact_type, artifact_id, name FROM symbol_alias_names ORDER BY artifact_type')
		self.assertEqual([
			('mosaic', '0000000000000002', namespace_row['full_name']),
			('namespace', namespace_row['namespace_id'], namespace_row['full_name'])
		], cursor.fetchall())
		self.assertEqual([], fetch_mosaic_state(database))

	def test_delete_mosaic_removes_only_the_target_row(self):
		# Arrange:
		database = self._create_database()
		target_mosaic_id = '0000000000000001'
		other_mosaic_id = '0000000000000002'
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=target_mosaic_id), 1))
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=other_mosaic_id), 1))
		namespace_row = _create_namespace_row(alias_mosaic_id=target_mosaic_id)
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))

		# Act:
		database.delete_mosaic(target_mosaic_id)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT mosaic_id FROM symbol_mosaics')
		self.assertEqual([(other_mosaic_id,)], cursor.fetchall())
		cursor.execute(
			'SELECT artifact_type, artifact_id, name FROM symbol_alias_names ORDER BY artifact_type, artifact_id, name')
		self.assertEqual([
			('mosaic', target_mosaic_id, namespace_row['full_name']),
			('namespace', namespace_row['namespace_id'], namespace_row['full_name'])
		], cursor.fetchall())

	def test_delete_mosaic_is_noop_when_mosaic_id_is_missing(self):
		# Arrange:
		database = self._create_database()
		row = create_expected_mosaic_row(create_mosaic_item(), 1)
		database.upsert_mosaic(row)

		# Act:
		database.delete_mosaic('0000000000000001')

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT mosaic_id FROM symbol_mosaics')
		self.assertEqual([(row['mosaic_id'],)], cursor.fetchall())

	def test_get_mosaic_ids_updated_from_height_returns_only_matching_sorted_ids(self):
		# Arrange:
		database = self._create_database()
		for mosaic_id, observed_height in [('0000000000000003', 3), ('0000000000000001', 4), ('0000000000000002', 5)]:
			database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=mosaic_id), observed_height))

		# Act:
		mosaic_ids = database.get_mosaic_ids_updated_from_height(4)

		# Assert:
		self.assertEqual(['0000000000000001', '0000000000000002'], mosaic_ids)

	def test_repair_rollback_from_height_leaves_namespace_current_state_rows_in_place(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		namespace_row = _create_namespace_row(updated_at_height=2)
		database.upsert_namespace(namespace_row, _create_alias_name_rows(namespace_row))

		# Act:
		database.repair_rollback_from_height(2, _create_sync_state(
			status='repairing',
			last_synced_height=1,
			last_synced_block_hash=b'hash 1'), RollbackRefreshEntries())

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT namespace_id, full_name, updated_at_height FROM symbol_namespaces')
		self.assertEqual([(NAMESPACE_ROOT_ID, 'root', 2)], cursor.fetchall())
		cursor.execute('SELECT artifact_type, artifact_id, name, updated_at_height FROM symbol_alias_names ORDER BY artifact_type')
		self.assertEqual([
			('mosaic', '72C0212E67A08BCE', 'root', 2),
			('namespace', NAMESPACE_ROOT_ID, 'root', 2)
		], cursor.fetchall())

	def test_repair_rollback_from_height_leaves_mosaic_current_state_rows_in_place(self):
		# Arrange:
		database = self._create_database()
		fork_height = 2
		mosaic_row = create_expected_mosaic_row(
			create_mosaic_item(mosaic_id='0000000000000001', supply='4321', item_id='fork-survivor'),
			fork_height)
		database.upsert_mosaic(mosaic_row)
		original_mosaic_state = fetch_mosaic_state(database)

		# Act:
		database.repair_rollback_from_height(
			fork_height,
			_create_sync_state(status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'),
			RollbackRefreshEntries())

		# Assert:
		self.assertEqual(original_mosaic_state, fetch_mosaic_state(database))

	def test_repair_rollback_from_height_applies_namespace_mosaic_and_metadata_changes_in_same_transaction(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_sync_state(_create_sync_state())
		refreshed_row = _create_namespace_row()
		deleted_row = _create_namespace_row('B95F1F8A96159516', 'orphaned', 2)
		database.upsert_namespace(refreshed_row, _create_alias_name_rows(refreshed_row))
		database.upsert_namespace(deleted_row, _create_alias_name_rows(deleted_row))
		mosaic_id = '0000000000000001'
		deleted_mosaic_id = '0000000000000002'
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=mosaic_id), 2))
		database.upsert_mosaic(create_expected_mosaic_row(create_mosaic_item(mosaic_id=deleted_mosaic_id), 2))
		metadata_item = create_metadata_item(
			metadata_type=1,
			composite_hash='11' * 32,
			target_id='72C0212E67A08BCE')
		deleted_metadata_item = create_metadata_item(
			metadata_type=2,
			composite_hash='22' * 32,
			target_id='A95F1F8A96159516')
		database.upsert_metadata(create_expected_metadata_row(
			metadata_item, 2, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello'))
		database.upsert_metadata(create_expected_metadata_row(
			deleted_metadata_item, 2, composite_hash=bytes.fromhex('22' * 32), metadata_type='namespace',
			target_id='A95F1F8A96159516', value_utf8='hello'))
		refreshed_row = _create_namespace_row(
			alias_type='none',
			alias_mosaic_id=None,
			end_height=100,
			observed_height=1)
		refresh_entries = RollbackRefreshEntries(
			[
				{'row': refreshed_row, 'alias_rows': _create_alias_name_rows(refreshed_row)},
				{'namespace_id': deleted_row['namespace_id']}
			],
			[
				{'row': create_expected_mosaic_row(create_mosaic_item(mosaic_id=mosaic_id, supply='99'), 1)},
				{'mosaic_id': deleted_mosaic_id}
			],
			[
				{'row': create_expected_metadata_row(
					create_metadata_item(
						metadata_type=1,
						composite_hash='11' * 32,
						target_id='72C0212E67A08BCE',
						value='776F726C64',
						item_id='refreshed-metadata-item'),
					1, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
					target_id='72C0212E67A08BCE', value_hex='776F726C64', value_utf8='world')},
				{'key': {
					'metadata_type': 'namespace',
					'source_address': bytes.fromhex(SOURCE_ADDRESS),
					'target_address': bytes.fromhex(TARGET_ADDRESS),
					'scoped_metadata_key': SCOPED_METADATA_KEY,
					'target_id': 'A95F1F8A96159516'
				}}
			])
		refreshed_metadata_row = refresh_entries.metadata_entries[0]['row']
		expected_sync_state = _create_sync_state(
			status='repairing',
			last_synced_height=1,
			last_synced_block_hash=b'hash 1')
		expected_mosaic_row = refresh_entries.mosaic_entries[0]['row']
		expected_mosaic_state = [create_persisted_mosaic_state(expected_mosaic_row, [])]
		expected_namespace_state = (
			[
				(
					NAMESPACE_ROOT_ID, None, NAMESPACE_ROOT_ID, 'root', 'root', 1, 'root',
					ADDRESS1.lower(), 1, 100, 'none', None, None,
					{'namespace': {'level0': NAMESPACE_ROOT_ID}}, 1
				)
			],
			[('namespace', NAMESPACE_ROOT_ID, 'root', 1)]
		)

		# Act:
		database.repair_rollback_from_height(2, expected_sync_state, refresh_entries)

		# Assert:
		self.assertEqual(expected_namespace_state, fetch_namespace_state(database.connection))
		self.assertEqual(expected_mosaic_state, fetch_mosaic_state(database))
		self.assertEqual([refreshed_metadata_row], fetch_metadata_rows(database))
		self.assertEqual(expected_sync_state, fetch_normalized_sync_state(database))
		cursor = database.connection.cursor()
		cursor.execute('SELECT height FROM symbol_blocks ORDER BY height')
		self.assertEqual([(1,)], cursor.fetchall())

	def test_repair_rollback_rolls_back_namespace_mosaic_metadata_and_chain_state_after_metadata_failure(self):
		# pylint: disable=too-many-locals

		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_sync_state(_create_sync_state())
		original_namespace_row = _create_namespace_row(observed_height=2)
		deleted_namespace_row = _create_namespace_row('B95F1F8A96159516', 'gone', 2)
		database.upsert_namespace(original_namespace_row, _create_alias_name_rows(original_namespace_row))
		database.upsert_namespace(deleted_namespace_row, _create_alias_name_rows(deleted_namespace_row))
		original_mosaic_row = create_expected_mosaic_row(create_mosaic_item(mosaic_id='0000000000000001'), 2)
		deleted_mosaic_row = create_expected_mosaic_row(create_mosaic_item(mosaic_id='0000000000000002'), 2)
		database.upsert_mosaic(original_mosaic_row)
		database.upsert_mosaic(deleted_mosaic_row)
		original_metadata_item = create_metadata_item(metadata_type=1, composite_hash='11' * 32, target_id='72C0212E67A08BCE')
		deleted_metadata_item = create_metadata_item(metadata_type=2, composite_hash='22' * 32, target_id='A95F1F8A96159516')
		original_metadata_row = create_expected_metadata_row(
			original_metadata_item, 2, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_utf8='hello')
		deleted_metadata_row = create_expected_metadata_row(
			deleted_metadata_item, 2, composite_hash=bytes.fromhex('22' * 32), metadata_type='namespace',
			target_id='A95F1F8A96159516', value_utf8='hello')
		database.upsert_metadata(original_metadata_row)
		database.upsert_metadata(deleted_metadata_row)
		original_state = {
			'blocks': fetch_full_block_state(database),
			'sync_state': fetch_normalized_sync_state(database),
			'namespace': fetch_namespace_state(database.connection),
			'mosaic': fetch_mosaic_state(database),
			'metadata': fetch_metadata_rows(database)
		}
		self.assertEqual(2, len(original_state['namespace'][0]))
		self.assertEqual(2, len(original_state['mosaic']))
		self.assertEqual(2, len(original_state['metadata']))
		updated_namespace_row = _create_namespace_row(
			alias_type='none', alias_mosaic_id=None, end_height=100, observed_height=1,
			raw_payload={'namespace': {'state': 'updated'}})
		updated_mosaic_row = create_expected_mosaic_row(
			create_mosaic_item(mosaic_id='0000000000000001', supply='99'), 1)
		updated_metadata_item = create_metadata_item(
			metadata_type=1,
			composite_hash='11' * 32,
			target_id='72C0212E67A08BCE',
			value='776F726C64',
			item_id='updated-metadata-item')
		updated_metadata_row = create_expected_metadata_row(
			updated_metadata_item, 1, composite_hash=bytes.fromhex('11' * 32), metadata_type='mosaic',
			target_id='72C0212E67A08BCE', value_hex='776F726C64', value_utf8='world')
		invalid_metadata_row = {**updated_metadata_row, 'composite_hash': bytes.fromhex('33' * 32), 'value_utf8': None}
		refresh_entries = RollbackRefreshEntries(
			[
				{'row': updated_namespace_row, 'alias_rows': _create_alias_name_rows(updated_namespace_row)},
				{'namespace_id': deleted_namespace_row['namespace_id']}
			],
			[
				{'row': updated_mosaic_row},
				{'mosaic_id': deleted_mosaic_row['mosaic_id']}
			],
			[
				{'row': updated_metadata_row},
				{'row': invalid_metadata_row}
			])

		# Act:
		with self.assertRaises(PsycopgError):
			database.repair_rollback_from_height(2, _create_sync_state(
				status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'), refresh_entries)

		# Assert:
		self.assertEqual(original_state['blocks'], fetch_full_block_state(database))
		self.assertEqual(original_state['sync_state'], fetch_normalized_sync_state(database))
		self.assertEqual(original_state['namespace'], fetch_namespace_state(database.connection))
		self.assertEqual(original_state['mosaic'], fetch_mosaic_state(database))
		self.assertEqual(original_state['metadata'], fetch_metadata_rows(database))

	def test_repair_rollback_rolls_back_namespace_entries_and_chain_state_when_later_alias_insert_fails(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_sync_state(_create_sync_state())
		original_row = _create_namespace_row(observed_height=2)
		deleted_row = _create_namespace_row('B95F1F8A96159516', 'gone', 2)
		database.upsert_namespace(original_row, _create_alias_name_rows(original_row))
		database.upsert_namespace(deleted_row, _create_alias_name_rows(deleted_row))
		original_namespace_state = fetch_namespace_state(database.connection)
		original_sync_state = database.get_sync_state()
		updated_row = _create_namespace_row(
			end_height=100,
			raw_payload={'namespace': {'state': 'updated'}},
			observed_height=1)
		invalid_row = _create_namespace_row(NAMESPACE_SUB_ID, 'invalid', 1)
		refresh_entries = RollbackRefreshEntries(
			[
				{'row': updated_row, 'alias_rows': _create_alias_name_rows(updated_row)},
				{'namespace_id': deleted_row['namespace_id']},
				{'row': invalid_row, 'alias_rows': [{
					'artifact_type': 'invalid',
					'artifact_id': 'invalid',
					'name': 'invalid',
					'updated_at_height': 1
				}]}
			],
			[],
			[])

		# Act:
		with self.assertRaises(PsycopgError):
			database.repair_rollback_from_height(2, _create_sync_state(
				status='repairing',
				last_synced_height=1,
				last_synced_block_hash=b'hash 1'), refresh_entries)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT height FROM symbol_blocks ORDER BY height')
		self.assertEqual([(1,), (2,)], cursor.fetchall())
		self.assertEqual(original_namespace_state, fetch_namespace_state(database.connection))
		self.assertEqual(original_sync_state, database.get_sync_state())

	def setUp(self):
		self.exit_stack = ExitStack()
		self.addCleanup(self.exit_stack.close)

	def _create_database(self, **database_options):
		database = self.exit_stack.enter_context(
			SymbolDatabase(self.db_config, **database_options)
		)
		drop_symbol_block_tables_if_present(database)
		self.addCleanup(drop_symbol_block_tables_if_present, database)
		database.create_tables()

		return database

	def _create_uninitialized_database(self):
		database = self.exit_stack.enter_context(
			SymbolDatabase(self.db_config)
		)
		drop_symbol_block_tables_if_present(database)
		self.addCleanup(drop_symbol_block_tables_if_present, database)

		return database

	@staticmethod
	def _fetch_transaction_height_indexes(cursor):
		cursor.execute(
			'''
			SELECT index_class.relname, index_class.oid
			FROM pg_index AS index_data
			JOIN pg_class AS index_class ON index_class.oid = index_data.indexrelid
			JOIN pg_class AS table_class ON table_class.oid = index_data.indrelid
			JOIN pg_namespace AS table_namespace ON table_namespace.oid = table_class.relnamespace
			WHERE table_namespace.nspname = 'public'
				AND index_class.relname IN (%s, %s)
			ORDER BY index_class.relname
			''',
			('idx_symbol_transaction_mosaics_height', 'idx_symbol_transactions_height_all'))

		return cursor.fetchall()

	def test_create_tables_creates_symbol_tables(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name
			FROM information_schema.tables
			WHERE table_schema = 'public'
				AND table_name LIKE 'symbol_%'
			ORDER BY table_name
			'''
		)
		tables = [result[0] for result in cursor.fetchall()]

		self.assertEqual([
			'symbol_account_list_ranks',
			'symbol_account_mosaics',
			'symbol_account_refresh_accounts',
			'symbol_account_refresh_mosaics',
			'symbol_account_refresh_state',
			'symbol_account_restrictions',
			'symbol_accounts',
			'symbol_alias_names',
			'symbol_blocks',
			'symbol_hash_locks',
			'symbol_metadata',
			'symbol_mosaic_restrictions',
			'symbol_mosaics',
			'symbol_multisig',
			'symbol_namespaces',
			'symbol_nodes',
			'symbol_receipts',
			'symbol_secret_locks',
			'symbol_sync_observations',
			'symbol_sync_state',
			'symbol_transaction_addresses',
			'symbol_transaction_mosaics',
			'symbol_transactions'
		], tables)

	def test_create_tables_creates_symbol_account_enum_types(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT pg_type.typname, enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname IN (
				'symbol_account_type',
				'symbol_account_refresh_state_status'
			)
			ORDER BY pg_type.typname, enumsortorder
			'''
		)

		self.assertEqual([
			('symbol_account_refresh_state_status', 'healthy'),
			('symbol_account_refresh_state_status', 'refreshing'),
			('symbol_account_refresh_state_status', 'stale'),
			('symbol_account_refresh_state_status', 'unhealthy'),
			('symbol_account_type', 'unlinked'),
			('symbol_account_type', 'main'),
			('symbol_account_type', 'remote'),
			('symbol_account_type', 'remoteUnlinked')
		], cursor.fetchall())

	def test_create_tables_creates_symbol_namespace_enum_types(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT pg_type.typname, enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname IN (
				'symbol_namespace_registration_type',
				'symbol_namespace_alias_type'
			)
			ORDER BY pg_type.typname, enumsortorder
			''')
		self.assertEqual([
			('symbol_namespace_alias_type', 'none'),
			('symbol_namespace_alias_type', 'mosaic'),
			('symbol_namespace_alias_type', 'address'),
			('symbol_namespace_registration_type', 'root'),
			('symbol_namespace_registration_type', 'child')
		], cursor.fetchall())

	def test_create_tables_creates_symbol_alias_artifact_enum_types(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT pg_type.typname, enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname = 'symbol_alias_artifact_type'
			ORDER BY enumsortorder
			''')
		self.assertEqual([
			('symbol_alias_artifact_type', 'mosaic'),
			('symbol_alias_artifact_type', 'namespace'),
			('symbol_alias_artifact_type', 'account')
		], cursor.fetchall())

	def test_create_tables_creates_symbol_account_current_state_columns(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable
			FROM information_schema.columns
			WHERE table_name = 'symbol_accounts'
			ORDER BY ordinal_position
			'''
		)

		self.assertEqual([
			('address', 'bytea', 'NO'),
			('address_text', 'varchar', 'NO'),
			('public_key', 'bytea', 'YES'),
			('account_type', 'symbol_account_type', 'YES'),
			('address_height', 'int8', 'YES'),
			('importance', 'int8', 'NO'),
			('importance_percentage', 'numeric', 'NO'),
			('is_harvesting_active', 'bool', 'YES'),
			('is_eligible_for_harvesting', 'bool', 'YES'),
			('linked_public_key', 'bytea', 'YES'),
			('node_public_key', 'bytea', 'YES'),
			('vrf_public_key', 'bytea', 'YES'),
			('voting_public_keys', 'jsonb', 'NO'),
			('activity_buckets', 'jsonb', 'NO'),
			('raw_payload', 'jsonb', 'NO'),
			('first_seen_height', 'int8', 'YES'),
			('last_seen_height', 'int8', 'NO'),
			('updated_at', 'timestamp', 'NO')
		], cursor.fetchall())

	@staticmethod
	def _create_legacy_rank_page_index(cursor):
		cursor.execute(
			'CREATE INDEX idx_symbol_account_list_ranks_page '
			'ON symbol_account_list_ranks(refresh_run_id, rank_scope, rank)')

	def _assert_rank_primary_key_valid(self, cursor):
		cursor.execute(
			'''
			SELECT index_class.relname, index_data.indisprimary, index_data.indisunique,
				index_data.indisvalid, pg_get_indexdef(index_data.indexrelid)
			FROM pg_index AS index_data
			JOIN pg_class AS index_class ON index_class.oid = index_data.indexrelid
			WHERE index_data.indrelid = 'public.symbol_account_list_ranks'::regclass AND index_data.indisprimary
			''')
		self.assertEqual((
			'symbol_account_list_ranks_pkey', True, True, True,
			'CREATE UNIQUE INDEX symbol_account_list_ranks_pkey ON public.symbol_account_list_ranks '
			'USING btree (refresh_run_id, rank_scope, rank)'
		), cursor.fetchone())

	def test_create_tables_creates_symbol_account_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND indexname LIKE 'idx_symbol_account%'
			ORDER BY indexname
			'''
		)

		self.assertEqual([
			'idx_symbol_account_list_ranks_address',
			'idx_symbol_account_mosaics_address',
			'idx_symbol_account_mosaics_mosaic',
			'idx_symbol_account_refresh_accounts_address_height_desc',
			'idx_symbol_account_refresh_accounts_address_text',
			'idx_symbol_account_refresh_accounts_importance_desc',
			'idx_symbol_account_refresh_accounts_search_order',
			'idx_symbol_account_refresh_mosaics_address',
			'idx_symbol_account_refresh_mosaics_mosaic_amount_desc',
			'idx_symbol_account_refresh_state_last_completed_height',
			'idx_symbol_account_refresh_state_last_successful_run_id',
			'idx_symbol_account_refresh_state_status',
			'idx_symbol_account_restrictions_updated_height',
			'idx_symbol_accounts_address_height',
			'idx_symbol_accounts_eligible',
			'idx_symbol_accounts_harvesting',
			'idx_symbol_accounts_importance_desc'
		], [row[0] for row in cursor.fetchall()])
		self._assert_rank_primary_key_valid(cursor)

	def test_create_tables_creates_account_refresh_height_index_with_expected_definition(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([ACCOUNT_REFRESH_HEIGHT_INDEX], self._fetch_account_refresh_height_index(database))

	def test_create_tables_adds_missing_account_refresh_height_index(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP INDEX public.idx_symbol_account_refresh_accounts_address_height_desc')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([ACCOUNT_REFRESH_HEIGHT_INDEX], self._fetch_account_refresh_height_index(database))

	def test_create_tables_preserves_account_refresh_height_index_when_run_again(self):
		# Arrange:
		database = self._create_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([ACCOUNT_REFRESH_HEIGHT_INDEX], self._fetch_account_refresh_height_index(database))

	@staticmethod
	def _fetch_account_refresh_height_index(database):
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public' AND indexname = %s
			''',
			(ACCOUNT_REFRESH_HEIGHT_INDEX[0],))

		return cursor.fetchall()

	def test_create_tables_preserves_legacy_index_and_published_data(self):
		# Arrange:
		database = self._create_database()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published',
			'previous_successful_run_id': 'previous',
			'running_run_id': 'running',
			'is_retention_ready': True
		})
		cursor = database.connection.cursor()
		self._create_legacy_rank_page_index(cursor)
		cursor.execute(
			'INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address) VALUES (\'published\', \'ID\', 0, %s)',
			(bytes.fromhex('11' * 24),))
		database.connection.commit()

		# Act:
		database.create_tables()
		database.create_tables()

		# Assert:
		cursor.execute(
			"SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' "
			"AND indexname = 'idx_symbol_account_list_ranks_page'")
		self.assertEqual((
			'CREATE INDEX idx_symbol_account_list_ranks_page ON public.symbol_account_list_ranks '
			'USING btree (refresh_run_id, rank_scope, rank)',
		), cursor.fetchone())
		cursor.execute('SELECT last_successful_run_id, previous_successful_run_id, running_run_id FROM symbol_account_refresh_state WHERE id = 1')
		self.assertEqual(('published', 'previous', 'running'), cursor.fetchone())
		cursor.execute('SELECT refresh_run_id, rank_scope, rank, address FROM symbol_account_list_ranks')
		row = cursor.fetchone()
		self.assertEqual(('published', 'ID', 0, bytes.fromhex('11' * 24)), (*row[:3], bytes(row[3])))
		self._assert_rank_primary_key_valid(cursor)

	def test_create_tables_with_legacy_index_does_not_block_on_reader(self):
		# Arrange: the reader retains a transaction on the table throughout initialization.
		database = self._create_database()
		with database.connection.cursor() as cursor:
			self._create_legacy_rank_page_index(cursor)

		database.connection.commit()
		reader = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		writer = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		self.addCleanup(reader.connection.rollback)
		with reader.connection.cursor() as cursor:
			cursor.execute('SELECT count(*) FROM symbol_account_list_ranks')
			cursor.fetchone()

		with writer.connection.cursor() as cursor:
			cursor.execute('SET lock_timeout = \'3s\'')

		writer.connection.commit()

		# Act:
		with writer.workflow_lock():
			writer.create_tables()

		# Assert: the old index and primary key remain available.
		with writer.connection.cursor() as cursor:
			cursor.execute("SELECT to_regclass('public.idx_symbol_account_list_ranks_page') IS NOT NULL")
			self.assertEqual((True,), cursor.fetchone())
			self._assert_rank_primary_key_valid(cursor)

	def test_create_tables_with_complete_account_columns_does_not_block_on_readers(self):
		# Arrange: readers hold locks on both tables while all migration columns already exist.
		database = self._create_database()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'valid_run_id': 'published', 'height_ready_run_id': 'published'
		})
		reader = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		writer = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		self.addCleanup(reader.connection.rollback)
		with reader.connection.cursor() as cursor:
			cursor.execute('SELECT count(*) FROM symbol_account_refresh_state')
			cursor.fetchone()
			cursor.execute('SELECT count(*) FROM symbol_account_refresh_accounts')
			cursor.fetchone()

		with writer.connection.cursor() as cursor:
			cursor.execute("SET lock_timeout = '3s'")

		writer.connection.commit()

		# Act: any unnecessary ALTER TABLE would time out behind the held reader locks.
		with writer.workflow_lock():
			writer.create_tables()

		# Assert: the publication remains intact.
		state = writer.get_account_refresh_state()
		self.assertEqual(('published', 'published', 'published'), (
			state['last_successful_run_id'], state['valid_run_id'], state['height_ready_run_id']))

	def test_create_tables_creates_account_refresh_state_schema(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_account_refresh_state'
			ORDER BY ordinal_position
			''')

		self.assertEqual([
			('id', 'int4', 'NO', '1'),
			('last_successful_run_id', 'varchar', 'YES', None),
			('last_started_at', 'timestamp', 'YES', None),
			('last_completed_at', 'timestamp', 'YES', None),
			('last_completed_height', 'int8', 'YES', None),
			('last_scanned_page', 'int4', 'YES', None),
			('status', 'symbol_account_refresh_state_status', 'NO', "'healthy'::symbol_account_refresh_state_status"),
			('last_error', 'text', 'YES', None),
			('updated_at', 'timestamp', 'YES', 'CURRENT_TIMESTAMP'),
			('previous_successful_run_id', 'varchar', 'YES', None),
			('running_run_id', 'varchar', 'YES', None),
			('is_retention_ready', 'bool', 'NO', 'false'),
			('valid_run_id', 'varchar', 'YES', None),
			('height_ready_run_id', 'varchar', 'YES', None)
		], cursor.fetchall())

		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (constraint_name, table_schema, table_name)
			WHERE table_name = 'symbol_account_refresh_state'
			ORDER BY constraint_type, column_name
			''')
		self.assertEqual([('PRIMARY KEY', 'id')], cursor.fetchall())

		cursor.execute(
			'''
			SELECT pg_get_constraintdef(oid)
			FROM pg_constraint
			WHERE conrelid = 'symbol_account_refresh_state'::regclass AND contype = 'c'
			''')
		self.assertEqual(('CHECK ((id = 1))',), cursor.fetchone())

	def test_create_tables_creates_account_refresh_account_schema(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_account_refresh_accounts'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('refresh_run_id', 'varchar', 'NO', None),
			('address', 'bytea', 'NO', None),
			('address_text', 'varchar', 'NO', None),
			('account_search_order', 'int8', 'NO', None),
			('public_key', 'bytea', 'YES', None),
			('account_type', 'symbol_account_type', 'YES', None),
			('importance', 'int8', 'NO', None),
			('importance_percentage', 'numeric', 'NO', '0'),
			('snapshot_height', 'int8', 'NO', None),
			('snapshot_at', 'timestamp', 'NO', None),
			('address_height', 'int8', 'YES', None)
		], cursor.fetchall())

		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (constraint_name, table_schema, table_name)
			WHERE table_name = 'symbol_account_refresh_accounts'
			ORDER BY constraint_type, column_name
			''')
		self.assertEqual([
			('PRIMARY KEY', 'address'),
			('PRIMARY KEY', 'refresh_run_id')
		], cursor.fetchall())

	def test_create_tables_creates_account_refresh_mosaic_schema_and_foreign_key(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_account_refresh_mosaics'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('refresh_run_id', 'varchar', 'NO', None),
			('address', 'bytea', 'NO', None),
			('mosaic_id', 'varchar', 'NO', None),
			('amount', 'int8', 'NO', None),
			('snapshot_height', 'int8', 'NO', None),
			('snapshot_at', 'timestamp', 'NO', None)
		], cursor.fetchall())

		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (constraint_name, table_schema, table_name)
			WHERE table_name = 'symbol_account_refresh_mosaics'
			ORDER BY constraint_type, column_name
			''')
		self.assertEqual([
			('FOREIGN KEY', 'address'),
			('FOREIGN KEY', 'refresh_run_id'),
			('PRIMARY KEY', 'address'),
			('PRIMARY KEY', 'mosaic_id'),
			('PRIMARY KEY', 'refresh_run_id')
		], cursor.fetchall())
		cursor.execute(
			'''
			SELECT conname, pg_get_constraintdef(oid)
			FROM pg_constraint
			WHERE conrelid = 'symbol_account_refresh_mosaics'::regclass
				AND contype = 'f'
			''')
		self.assertEqual([
			(
				'symbol_account_refresh_mosaics_account_fk',
				'FOREIGN KEY (refresh_run_id, address) REFERENCES symbol_account_refresh_accounts(refresh_run_id, address)'
			)
		], cursor.fetchall())

	def test_create_tables_creates_account_list_rank_schema(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_account_list_ranks'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('refresh_run_id', 'varchar', 'NO', None),
			('rank_scope', 'varchar', 'NO', None),
			('rank', 'int8', 'NO', None),
			('address', 'bytea', 'NO', None),
			('sort_value_numeric', 'numeric', 'YES', None),
			('mosaic_id', 'varchar', 'YES', None),
			('updated_at', 'timestamp', 'NO', 'CURRENT_TIMESTAMP')
		], cursor.fetchall())

		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (constraint_name, table_schema, table_name)
			WHERE table_name = 'symbol_account_list_ranks'
			ORDER BY constraint_type, column_name
			''')
		self.assertEqual([
			('PRIMARY KEY', 'rank'),
			('PRIMARY KEY', 'rank_scope'),
			('PRIMARY KEY', 'refresh_run_id')
		], cursor.fetchall())

	def test_account_refresh_state_rejects_invalid_status(self):
		# Arrange:
		database = self._create_database()

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			seed_account_refresh_state(database, {'status': 'invalid'})

	def test_prune_account_refresh_generations_preserves_protected_runs_and_resumes_batches(self):
		# Arrange: protect the invalidated published run, previous and running runs during batched cleanup.
		database = self._create_database()
		cursor = database.connection.cursor()
		for index, run_id in enumerate(('published', 'previous', 'running', 'old', 'failed')):
			address = bytes([index + 1]) * 24
			cursor.execute('''
				INSERT INTO symbol_account_refresh_accounts
				(refresh_run_id, address, address_text, account_search_order, importance, snapshot_height, snapshot_at)
				VALUES (%s, %s, %s, 0, 1, 1, CURRENT_TIMESTAMP)
			''', (run_id, address, str(index)))
			cursor.execute('''
				INSERT INTO symbol_account_refresh_mosaics
				(refresh_run_id, address, mosaic_id, amount, snapshot_height, snapshot_at)
				VALUES (%s, %s, '1', 1, 1, CURRENT_TIMESTAMP)
			''', (run_id, address))
			cursor.execute('''
				INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
				VALUES (%s, 'ID', 0, %s)
			''', (run_id, address))

		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			VALUES ('rank-only', 'ID', 0, %s)
		''', (bytes([9]) * 24,))
		database.connection.commit()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous',
			'running_run_id': 'running', 'is_retention_ready': True, 'valid_run_id': None,
			'height_ready_run_id': 'published', 'status': 'refreshing'
		})

		# Act: the first pass commits only two rows.
		with database.workflow_lock():
			database.prune_account_refresh_generations(batch_size=1, max_batches=2)

		# Assert: the configured batch limit leaves work for another pass.
		cursor.execute('SELECT COUNT(*) FROM symbol_account_list_ranks')
		self.assertEqual((4,), cursor.fetchone())

		# Act: resume cleanup.
		with database.workflow_lock():
			database.prune_account_refresh_generations(batch_size=1, max_batches=50)

		# Assert: all three tables contain exactly the protected generations.
		for table in ('symbol_account_list_ranks', 'symbol_account_refresh_mosaics', 'symbol_account_refresh_accounts'):
			cursor.execute(f'SELECT refresh_run_id FROM {table} ORDER BY refresh_run_id')
			self.assertEqual([('previous',), ('published',), ('running',)], cursor.fetchall())

	def test_prune_account_refresh_generations_defers_legacy_rows_until_first_success(self):
		# Arrange: a migrated database has an unknown old generation and a published ID.
		database = self._create_database()
		seed_account_refresh_state(database, {'last_successful_run_id': 'published'})
		cursor = database.connection.cursor()
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			VALUES ('unknown', 'ID', 0, %s)
		''', (bytes([9]) * 24,))
		database.connection.commit()

		# Act: cleanup runs before the first successful publication and after a failed refresh.
		with database.workflow_lock():
			database.prune_account_refresh_generations()

		database.begin_account_refresh('failed', datetime.datetime(2026, 1, 1))
		database.mark_account_refresh_failed('failed', 'failure')
		with database.workflow_lock():
			database.prune_account_refresh_generations()

		# Assert: the unknown legacy generation remains protected.
		cursor.execute('SELECT refresh_run_id FROM symbol_account_list_ranks')
		self.assertEqual([('unknown',)], cursor.fetchall())

		# Act: the first success records the former publication and enables cleanup atomically.
		database.begin_account_refresh('new', datetime.datetime(2026, 1, 1))
		database.finalize_account_refresh('new', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 1))
		with database.workflow_lock():
			database.prune_account_refresh_generations()

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual(('new', 'published', None, True), (
			state['last_successful_run_id'], state['previous_successful_run_id'], state['running_run_id'], state['is_retention_ready']))
		cursor.execute('SELECT refresh_run_id FROM symbol_account_list_ranks')
		self.assertEqual([], cursor.fetchall())

	def test_migration_tool_repeats_account_state_migration_and_preserves_publication(self):
		# Arrange: reconstruct the pre-migration state table with an existing public ID.
		database = self._create_database()
		seed_account_refresh_state(database, {'last_successful_run_id': 'published'})
		cursor = database.connection.cursor()
		cursor.execute('''
			ALTER TABLE symbol_account_refresh_state DROP COLUMN previous_successful_run_id,
			DROP COLUMN running_run_id, DROP COLUMN is_retention_ready
		''')
		database.connection.commit()

		# Act: the explicit upgrade may run repeatedly.
		_migrate_account_refresh(self.db_config)
		_migrate_account_refresh(self.db_config)

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual(('published', None, None, False), (
			state['last_successful_run_id'], state['previous_successful_run_id'], state['running_run_id'], state['is_retention_ready']))

	def test_migration_tool_migrates_snapshot_validity_without_promoting_existing_generations(self):
		# Arrange: reconstruct the previous schema with a published snapshot and running owner.
		database = self._create_database()
		completed_at = datetime.datetime(2026, 1, 1)
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous',
			'running_run_id': 'running', 'last_completed_at': completed_at, 'last_completed_height': 99,
			'last_scanned_page': 4, 'is_retention_ready': True, 'status': 'refreshing'
		})
		cursor = database.connection.cursor()
		cursor.execute("""
			INSERT INTO symbol_account_refresh_accounts
			(refresh_run_id, address, address_text, account_search_order, importance, snapshot_height, snapshot_at)
			VALUES ('published', %s, 'account', 0, 1, 99, %s)
		""", (bytes.fromhex(ADDRESS1), completed_at))
		cursor.execute('''
			INSERT INTO symbol_account_refresh_mosaics
			(refresh_run_id, address, mosaic_id, amount, snapshot_height, snapshot_at)
			VALUES ('published', %s, %s, 123, 99, %s)
		''', (bytes.fromhex(ADDRESS1), NATIVE_MOSAIC_ID, completed_at))
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			VALUES ('published', 'ID', 0, %s)
		''', (bytes.fromhex(ADDRESS1),))
		cursor.execute('ALTER TABLE symbol_account_refresh_accounts DROP COLUMN address_height')
		cursor.execute('ALTER TABLE symbol_account_refresh_state DROP COLUMN valid_run_id, DROP COLUMN height_ready_run_id')
		database.connection.commit()

		# The new columns did not exist before migration; specify their expected initial values explicitly.
		expected = _expected_account_refresh_state(
			last_successful_run_id='published', previous_successful_run_id='previous', running_run_id='running',
			last_completed_at=completed_at, last_completed_height=99, last_scanned_page=4,
			is_retention_ready=True, status='refreshing')

		# Act: apply the additive migration.
		_migrate_account_refresh(self.db_config)

		# Assert: the publication is preserved and remains unverified.
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

		# Act: rerun the explicit upgrade.
		_migrate_account_refresh(self.db_config)

		# Assert: publication and generation data remain unchanged after the second migration.
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)
		cursor.execute('SELECT refresh_run_id, address_height, snapshot_height FROM symbol_account_refresh_accounts')
		self.assertEqual([('published', None, 99)], cursor.fetchall())
		cursor.execute('SELECT refresh_run_id, mosaic_id, amount FROM symbol_account_refresh_mosaics')
		self.assertEqual([('published', NATIVE_MOSAIC_ID, 123)], cursor.fetchall())
		cursor.execute('SELECT refresh_run_id, rank_scope, rank FROM symbol_account_list_ranks')
		self.assertEqual([('published', 'ID', 0)], cursor.fetchall())

	def test_migration_tool_adds_missing_account_columns_without_changing_existing_values(self):
		# Arrange: some retention and validity columns already contain values.
		database = self._create_database()
		completed_at = datetime.datetime(2026, 1, 1)
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous',
			'running_run_id': 'running', 'last_completed_at': completed_at, 'valid_run_id': 'published'
		})
		cursor = database.connection.cursor()
		cursor.execute('''
			INSERT INTO symbol_account_refresh_accounts
			(refresh_run_id, address, address_text, account_search_order, importance, snapshot_height, snapshot_at, address_height)
			VALUES ('published', %s, 'account', 0, 1, 99, %s, 17)
		''', (bytes.fromhex(ADDRESS1), completed_at))
		cursor.execute('ALTER TABLE symbol_account_refresh_state DROP COLUMN is_retention_ready, DROP COLUMN height_ready_run_id')
		database.connection.commit()

		# Act: migrate a partially upgraded schema.
		_migrate_account_refresh(self.db_config)

		# Assert: existing values remain and the missing proof is not invented.
		state = database.get_account_refresh_state()
		expected = _expected_account_refresh_state(
			last_successful_run_id='published', previous_successful_run_id='previous', running_run_id='running',
			last_completed_at=completed_at, valid_run_id='published')
		self.assertEqual(expected, state)
		cursor.execute('SELECT refresh_run_id, address_height, snapshot_height FROM symbol_account_refresh_accounts')
		self.assertEqual([('published', 17, 99)], cursor.fetchall())

	def test_prune_account_refresh_generations_retries_after_child_delete_failure(self):
		# Arrange: leave an account and mosaic after committing its rank deletion.
		database = self._create_database()
		address = bytes([1]) * 24
		cursor = database.connection.cursor()
		cursor.execute('''
			INSERT INTO symbol_account_refresh_accounts
			(refresh_run_id, address, address_text, account_search_order, importance, snapshot_height, snapshot_at)
			VALUES ('old', %s, 'old', 0, 1, 1, CURRENT_TIMESTAMP)
		''', (address,))
		cursor.execute('''
			INSERT INTO symbol_account_refresh_mosaics
			(refresh_run_id, address, mosaic_id, amount, snapshot_height, snapshot_at)
			VALUES ('old', %s, '1', 1, 1, CURRENT_TIMESTAMP)
		''', (address,))
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address) VALUES ('old', 'ID', 0, %s)
		''', (address,))
		database.connection.commit()
		seed_account_refresh_state(database, {'last_successful_run_id': 'published', 'is_retention_ready': True})
		with database.workflow_lock():
			database.prune_account_refresh_generations(batch_size=1, max_batches=1)

		cursor.execute('''
			CREATE FUNCTION reject_retention_delete() RETURNS trigger LANGUAGE plpgsql AS $$
			BEGIN RAISE EXCEPTION 'injected retention failure'; END $$
		''')

		def cleanup_failure_trigger():
			database.connection.rollback()
			with database.connection.cursor() as cleanup_cursor:
				cleanup_cursor.execute('DROP FUNCTION IF EXISTS reject_retention_delete() CASCADE')

			database.connection.commit()

		self.addCleanup(cleanup_failure_trigger)
		cursor.execute('''
			CREATE TRIGGER reject_retention_delete BEFORE DELETE ON symbol_account_refresh_mosaics
			FOR EACH ROW EXECUTE FUNCTION reject_retention_delete()
		''')
		database.connection.commit()

		# Act: the child deletion fails after the previous rank batch committed.
		with database.workflow_lock():
			with self.assertRaisesRegex(PsycopgError, 'injected retention failure'):
				database.prune_account_refresh_generations(batch_size=1, max_batches=5)

		# Assert: the committed rank deletion remains and the child deletion rolled back.
		cursor.execute('SELECT COUNT(*) FROM symbol_account_list_ranks')
		self.assertEqual((0,), cursor.fetchone())
		cursor.execute('SELECT COUNT(*) FROM symbol_account_refresh_mosaics')
		self.assertEqual((1,), cursor.fetchone())

		# Arrange: remove the injected failure before retrying.
		cursor.execute('DROP TRIGGER reject_retention_delete ON symbol_account_refresh_mosaics')
		cursor.execute('DROP FUNCTION reject_retention_delete()')
		database.connection.commit()

		# Act: resume cleanup.
		with database.workflow_lock():
			database.prune_account_refresh_generations(batch_size=1, max_batches=5)

		# Assert:
		cursor.execute('SELECT COUNT(*) FROM symbol_account_refresh_mosaics')
		self.assertEqual((0,), cursor.fetchone())
		cursor.execute('SELECT COUNT(*) FROM symbol_account_refresh_accounts')
		self.assertEqual((0,), cursor.fetchone())

	def test_workflow_lock_rejects_reentry_on_same_connection(self):
		# Arrange: hold the workflow lock on this connection.
		database = self._create_database()
		with database.workflow_lock():
			# Act:
			with self.assertRaises(RuntimeError) as context:
				with database.workflow_lock():
					self.fail('reentrant lock succeeded')

			# Assert:
			self.assertEqual('Symbol workflow is already running on this connection', str(context.exception))

	def test_workflow_lock_rejects_another_session_while_held(self):
		# Arrange: a separate session attempts to acquire the same lock.
		database = self._create_database()
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		with database.workflow_lock():
			# Act:
			with self.assertRaises(RuntimeError) as context:
				with other.workflow_lock():
					self.fail('concurrent lock succeeded')

			# Assert:
			self.assertEqual('Another Symbol workflow is running', str(context.exception))

	def test_workflow_lock_allows_next_session_to_replace_running_owner(self):
		# Arrange: the former owner leaves its ID behind after releasing the lock.
		database = self._create_database()
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		with database.workflow_lock():
			database.begin_account_refresh('active', datetime.datetime(2026, 1, 1))

		# Act: the next owner acquires the released lock and starts its own refresh.
		with other.workflow_lock():
			other.begin_account_refresh('replacement', datetime.datetime(2026, 1, 1))

		# Assert:
		self.assertEqual('replacement', database.get_account_refresh_state()['running_run_id'])

	def test_mark_account_refresh_failed_ignores_different_owner(self):
		# Arrange: one run owns the refresh and its publication state must remain unchanged.
		database = self._create_database()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous',
			'valid_run_id': 'published', 'height_ready_run_id': 'published'
		})
		database.begin_account_refresh('active', datetime.datetime(2026, 1, 1))
		before = database.get_account_refresh_state()

		# Act: a different run tries to record its failure.
		database.mark_account_refresh_failed('different', 'must not be recorded')

		# Assert: the owner and every persisted state field remain unchanged.
		self.assertEqual(before, database.get_account_refresh_state())

	def test_workflow_lock_is_released_when_refresh_connection_dies(self):
		# Arrange: acquire the real session lock and persist an owner before connection loss.
		database = self._create_database()
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		cursor = other.connection.cursor()
		cursor.execute('SELECT pg_try_advisory_lock(%s, %s)', (0x53594D42, 0x41434354))
		self.assertEqual((True,), cursor.fetchone())
		other.connection.commit()
		other.begin_account_refresh('abandoned', datetime.datetime(2026, 1, 1))
		backend_pid = other.connection.get_backend_pid()

		# Act: terminating the owner connection releases its session lock.
		other.connection.close()
		wait_for_backend_exit(database, backend_pid)
		with database.workflow_lock():
			database.begin_account_refresh('replacement', datetime.datetime(2026, 1, 1))

		# Assert:
		self.assertEqual('replacement', database.get_account_refresh_state()['running_run_id'])

	def test_workflow_lock_reports_missing_lock_when_operation_succeeds(self):
		# Arrange: acquire a real session lock and deliberately release it before the context exits.
		database = self._create_database()

		# Act: release the lock before the context exits.
		with self.assertRaises(RuntimeError) as context:
			with database.workflow_lock():
				cursor = database.connection.cursor()
				cursor.execute('SELECT pg_advisory_unlock(%s, %s)', (0x53594D42, 0x41434354))
				self.assertEqual((True,), cursor.fetchone())
				database.connection.commit()

		# Assert: the failed release is reported and the local guard is reusable.
		self.assertEqual('Symbol workflow lock was not held', str(context.exception))
		with database.workflow_lock():
			self.assertIsNotNone(database.connection)

	def test_workflow_lock_releases_normally_inside_an_outer_except(self):
		# Arrange: the caller handles an unrelated exception while the workflow body succeeds.
		database = self._create_database()
		other = self.exit_stack.enter_context(SymbolDatabase(self.db_config))

		# Act: acquire and release the lock from within the outer handler.
		try:
			raise ValueError('handled outside')
		except ValueError:
			with database.workflow_lock():
				pass

		# Assert: both the session lock and local guard are available again.
		with other.workflow_lock():
			self.assertIsNotNone(other.connection)

		with database.workflow_lock():
			self.assertIsNotNone(database.connection)

	def test_workflow_lock_propagates_release_failure_when_caller_is_in_an_outer_except(self):
		# Arrange: an outer handled exception must not be mistaken for a workflow failure.
		database = self._create_database()

		# Act: the body succeeds after its lock is released, but cleanup detects the missing lock.
		try:
			raise ValueError('handled outside')
		except ValueError:
			with self.assertRaisesRegex(RuntimeError, 'Symbol workflow lock was not held'):
				with database.workflow_lock():
					cursor = database.connection.cursor()
					cursor.execute('SELECT pg_advisory_unlock(%s, %s)', (0x53594D42, 0x41434354))
					self.assertEqual((True,), cursor.fetchone())
					database.connection.commit()

		# Assert: cleanup failure propagates and the local guard was released.
		with database.workflow_lock():
			self.assertIsNotNone(database.connection)

	def test_workflow_lock_preserves_primary_failure_when_lock_release_also_fails(self):
		# Arrange: simulate a lost lock while preserving an independently identifiable primary error.
		logger = Mock()
		database = self._create_database(retention_logger=logger)
		primary_error = ValueError('primary workflow failure')

		# Act: release the real PostgreSQL lock early, then fail the operation.
		with self.assertRaisesRegex(ValueError, 'primary workflow failure') as context:
			with database.workflow_lock():
				cursor = database.connection.cursor()
				cursor.execute('SELECT pg_advisory_unlock(%s, %s)', (0x53594D42, 0x41434354))
				self.assertEqual((True,), cursor.fetchone())
				database.connection.commit()
				raise primary_error

		# Assert: the original failure survives and the secondary release error is observable.
		self.assertIs(primary_error, context.exception)
		logger.error.assert_called_once_with('Failed to release Symbol workflow lock: error_type=RuntimeError sqlstate=None')
		with database.workflow_lock():
			self.assertIsNotNone(database.connection)

	def test_workflow_lock_preserves_base_exception_when_release_fails(self):
		# Arrange: both cancellation and interruption must remain the primary failure.
		for primary_error in (asyncio.CancelledError('cancelled'), KeyboardInterrupt('interrupted')):
			with self.subTest(error=type(primary_error).__name__):
				database = self._create_database(retention_logger=Mock())

				# Act: lose the real session lock and then interrupt the protected operation.
				with self.assertRaises(type(primary_error)) as context:
					with database.workflow_lock():
						cursor = database.connection.cursor()
						cursor.execute('SELECT pg_advisory_unlock(%s, %s)', (0x53594D42, 0x41434354))
						self.assertEqual((True,), cursor.fetchone())
						database.connection.commit()
						raise primary_error

				# Assert: cleanup neither replaces the exception nor retains the guard.
				self.assertIs(primary_error, context.exception)
				with database.workflow_lock():
					self.assertIsNotNone(database.connection)

	def test_workflow_lock_keeps_primary_error_when_logging_release_failure_fails(self):
		# Arrange: cause the real session lock to be missing on exit and make its logger fail.
		logger = Mock()
		logger.error.side_effect = RuntimeError('logging failed')
		database = self._create_database(retention_logger=logger)
		primary_error = ValueError('primary workflow failure')

		# Act: trigger both the primary error and the secondary lock-release error.
		with self.assertRaisesRegex(ValueError, 'primary workflow failure') as context:
			with database.workflow_lock():
				cursor = database.connection.cursor()
				cursor.execute('SELECT pg_advisory_unlock(%s, %s)', (0x53594D42, 0x41434354))
				self.assertEqual((True,), cursor.fetchone())
				database.connection.commit()
				raise primary_error

		# Assert: the logger failure does not replace the original exception or retain the lock.
		self.assertIs(primary_error, context.exception)
		with database.workflow_lock():
			self.assertIsNotNone(database.connection)

	def test_finalize_account_refresh_rejects_a_different_running_owner(self):
		# Arrange: another run owns the refresh and existing publication must remain untouched.
		database = self._create_database()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous', 'is_retention_ready': True,
			'valid_run_id': 'published', 'height_ready_run_id': 'published'
		})
		database.begin_account_refresh('owner', datetime.datetime(2026, 1, 1))
		before = database.get_account_refresh_state()

		# Act: a different run attempts to publish.
		with self.assertRaisesRegex(RuntimeError, '^Symbol account refresh does not own the running ID$'):
			database.finalize_account_refresh('other', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 1))

		# Assert: the publication and owner are unchanged.
		self.assertEqual(before, database.get_account_refresh_state())

	def test_prune_account_refresh_generations_stops_at_deadline_and_can_resume(self):
		# Arrange: a candidate exists when the pass reaches its time limit.
		database = self._create_database(retention_time_source=lambda: 0, retention_time_budget_seconds=0)
		seed_account_refresh_state(database, {'last_successful_run_id': 'published', 'is_retention_ready': True})
		cursor = database.connection.cursor()
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			VALUES ('abandoned', 'ID', 0, %s)
		''', (bytes([1]) * 24,))
		database.connection.commit()

		# Act: the injected retention clock has no remaining budget for a SQL statement.
		with database.workflow_lock():
			database.prune_account_refresh_generations()

		# Assert: the candidate remains for another attempt.
		cursor.execute('SELECT refresh_run_id FROM symbol_account_list_ranks')
		self.assertEqual([('abandoned',)], cursor.fetchall())

		database.connection.commit()

		# Act: retry on a separate connection without recreating its tables.
		with SymbolDatabase(self.db_config) as retry_database:
			with retry_database.workflow_lock():
				retry_database.prune_account_refresh_generations()

			# Assert: the eligible row is gone before the retry connection closes.
			cursor = retry_database.connection.cursor()
			cursor.execute('SELECT refresh_run_id FROM symbol_account_list_ranks')
			self.assertEqual([], cursor.fetchall())

	def test_prune_account_refresh_generations_finds_run_after_large_protected_runs(self):
		# Arrange: the first three run IDs each contain many ranks; the last run is removable.
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			SELECT run_id, 'ID', n, decode(lpad(to_hex(n), 48, '0'), 'hex')
			FROM unnest(ARRAY['a-published', 'b-previous', 'c-running']) run_id, generate_series(1, 10000) n
		''')
		cursor.execute('''
			INSERT INTO symbol_account_list_ranks (refresh_run_id, rank_scope, rank, address)
			VALUES ('z-abandoned', 'ID', 0, %s)
		''', (bytes([1]) * 24,))
		database.connection.commit()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'a-published', 'previous_successful_run_id': 'b-previous',
			'running_run_id': 'c-running', 'is_retention_ready': True
		})
		cursor.execute('ANALYZE symbol_account_list_ranks')
		cursor.execute('''
			EXPLAIN SELECT refresh_run_id FROM symbol_account_list_ranks
			WHERE refresh_run_id > %s ORDER BY refresh_run_id LIMIT 1
		''', ('b-previous',))
		self.assertIn('Index', '\n'.join(row[0] for row in cursor.fetchall()))
		database.connection.commit()

		# Act: one small batch can skip the protected runs and delete the abandoned rank.
		with database.workflow_lock():
			database.prune_account_refresh_generations(batch_size=1, max_batches=1)

		# Assert:
		cursor.execute('SELECT refresh_run_id, COUNT(*) FROM symbol_account_list_ranks GROUP BY refresh_run_id ORDER BY refresh_run_id')
		self.assertEqual([('a-published', 10000), ('b-previous', 10000), ('c-running', 10000)], cursor.fetchall())

	def test_get_account_refresh_state_rolls_back_when_state_table_is_missing(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP TABLE symbol_account_refresh_state')
		database.connection.commit()

		# Act:
		with self.assertRaises(PsycopgError):
			database.get_account_refresh_state()

		# Assert:
		self.assertIsNone(database.get_block_hash(1))

	def test_mark_account_refresh_failed_rolls_back_when_state_table_is_missing(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP TABLE symbol_account_refresh_state')
		database.connection.commit()

		# Act:
		with self.assertRaises(PsycopgError):
			database.mark_account_refresh_failed('run-1', 'refresh failed')

		# Assert: the failed transaction was cleared by the error handler.
		self.assertIsNone(database.get_block_hash(1))

	def test_get_recently_harvesting_addresses_rolls_back_before_failure_state_recording(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP TABLE symbol_blocks CASCADE')
		database.connection.commit()

		# Act:
		with self.assertRaises(PsycopgError):
			database.get_recently_harvesting_addresses(datetime.datetime(2026, 1, 1))

		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		database.mark_account_refresh_failed('run-1', 'refresh failed')

		# Assert:
		self.assertEqual('unhealthy', database.get_account_refresh_state()['status'])

	def test_create_tables_creates_symbol_sync_state_schema(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name
			FROM information_schema.columns
			WHERE table_name = 'symbol_sync_state'
			ORDER BY ordinal_position
			'''
		)
		sync_state_columns = cursor.fetchall()

		cursor.execute(
			'''
			SELECT udt_name, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_sync_state'
				AND column_name = 'status'
			'''
		)
		status_type, status_default = cursor.fetchone()

		self.assertEqual([
			('id', 'int4'),
			('status', 'symbol_sync_state_status'),
			('chain_height', 'int4'),
			('finalized_height', 'int4'),
			('finalized_hash', 'bytea'),
			('finalized_epoch', 'int4'),
			('finalized_point', 'int4'),
			('last_synced_height', 'int4'),
			('last_synced_block_hash', 'bytea'),
			('dirty_state_from_height', 'int8'),
			('updated_at', 'timestamp')
		], sync_state_columns)
		self.assertEqual('symbol_sync_state_status', status_type)
		self.assertIsNone(status_default)

	def test_create_tables_creates_exact_sync_observation_columns_types_and_nullability(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		with database.connection.cursor() as cursor:
			cursor.execute(
				'''
				SELECT column_name, data_type, is_nullable
				FROM information_schema.columns
				WHERE table_schema = 'public' AND table_name = 'symbol_sync_observations'
				ORDER BY ordinal_position
				''')
			self.assertEqual([
				('persisted_height', 'bigint', 'NO'),
				('refresh_from_height', 'bigint', 'NO'),
				('observed_chain_height', 'bigint', 'NO'),
				('observed_finalized_height', 'bigint', 'NO')
			], cursor.fetchall())

	def test_create_tables_defines_sync_observation_primary_key_on_persisted_height(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		with database.connection.cursor() as cursor:
			cursor.execute(
				'''
				SELECT pg_get_constraintdef(oid) FROM pg_constraint
				WHERE conrelid = 'public.symbol_sync_observations'::regclass AND contype = 'p'
				''')
			self.assertEqual([('PRIMARY KEY (persisted_height)',)], cursor.fetchall())

	def test_record_sync_observation_inserts_observed_heights(self):
		# Arrange:
		database = self._create_database()

		# Act:
		database.record_sync_observation(100, 98, 110, 90)

		# Assert:
		with SymbolDatabase(self.db_config) as reader:
			self.assertEqual([(100, 98, 110, 90)], fetch_sync_observations(reader))

	def _assert_record_sync_observation_merges_conflict(self, existing_observation, new_observation, expected_observation):
		# Arrange:
		database = self._create_database()
		database.record_sync_observation(*existing_observation)

		# Act:
		database.record_sync_observation(*new_observation)

		# Assert:
		self.assertEqual([expected_observation], fetch_sync_observations(database))

	def test_record_sync_observation_keeps_earlier_finality_when_chain_height_increases(self):
		self._assert_record_sync_observation_merges_conflict((100, 100, 110, 90), (100, 100, 112, 92), (100, 100, 112, 90))

	def test_record_sync_observation_keeps_higher_chain_height_when_finality_decreases(self):
		self._assert_record_sync_observation_merges_conflict((100, 100, 112, 92), (100, 100, 110, 90), (100, 100, 112, 90))

	def test_record_sync_observation_lowers_refresh_floor_when_new_floor_is_earlier(self):
		self._assert_record_sync_observation_merges_conflict((100, 100, 110, 90), (100, 98, 110, 90), (100, 98, 110, 90))

	def test_record_sync_observation_keeps_refresh_floor_when_new_floor_is_later(self):
		self._assert_record_sync_observation_merges_conflict((100, 98, 110, 90), (100, 100, 110, 90), (100, 98, 110, 90))

	def _assert_rollback_refresh_floor(self, observations, expected_floor):
		# Arrange:
		database = self._create_database()
		for observation in observations:
			database.record_sync_observation(*observation)

		# Act:
		floor = database.get_rollback_refresh_floor(105)

		# Assert:
		self.assertEqual(expected_floor, floor)

	def test_get_rollback_refresh_floor_returns_fork_height_when_observations_are_empty(self):
		self._assert_rollback_refresh_floor([], 105)

	def test_get_rollback_refresh_floor_returns_minimum_qualifying_refresh_from_height(self):
		self._assert_rollback_refresh_floor([(103, 99, 111, 104), (100, 100, 105, 104), (102, 101, 110, 104)], 99)

	def test_get_rollback_refresh_floor_ignores_observation_with_chain_height_below_fork(self):
		self._assert_rollback_refresh_floor([(100, 100, 104, 103), (101, 101, 106, 103)], 101)

	def test_get_rollback_refresh_floor_ignores_observation_with_finalized_height_at_fork(self):
		self._assert_rollback_refresh_floor([(100, 100, 110, 105), (101, 101, 110, 104)], 101)

	def test_get_rollback_refresh_floor_ignores_observation_with_finalized_height_above_fork(self):
		self._assert_rollback_refresh_floor([(100, 100, 110, 106), (101, 101, 110, 104)], 101)

	def test_get_rollback_refresh_floor_includes_observation_when_batch_straddles_fork(self):
		self._assert_rollback_refresh_floor([(105, 100, 110, 104)], 100)

	def test_get_rollback_refresh_floor_returns_fork_height_when_refresh_from_height_equals_fork(self):
		self._assert_rollback_refresh_floor([(106, 105, 110, 104)], 105)

	def test_get_rollback_refresh_floor_returns_fork_height_when_refresh_from_height_is_above_fork(self):
		self._assert_rollback_refresh_floor([(107, 106, 110, 104)], 105)

	def test_delete_blocks_from_height_deletes_sync_observations_at_or_above_fork(self):
		# Arrange:
		database = self._create_database()
		database.record_sync_observation(104, 104, 110, 100)
		database.record_sync_observation(105, 103, 110, 100)
		database.record_sync_observation(106, 106, 110, 100)

		# Act:
		database.delete_blocks_from_height(105)

		# Assert:
		self.assertEqual([(104, 104, 110, 100)], fetch_sync_observations(database))

	def test_repair_rollback_from_height_deletes_sync_observations_at_or_above_fork_without_replacement(self):
		# Arrange:
		database = self._create_database()
		database.record_sync_observation(104, 104, 110, 100)
		database.record_sync_observation(105, 103, 110, 100)
		database.record_sync_observation(106, 106, 110, 100)
		sync_state = _create_sync_state(status='repairing', chain_height=110, finalized_height=100, last_synced_height=104)

		# Act:
		database.repair_rollback_from_height(105, sync_state, RollbackRefreshEntries(), observation=None)

		# Assert:
		self.assertEqual([(104, 104, 110, 100)], fetch_sync_observations(database))

	def test_repair_rollback_from_height_inserts_sync_observation_when_provided(self):
		# Arrange:
		database = self._create_database()
		sync_state = _create_sync_state(status='repairing', chain_height=110, finalized_height=100, last_synced_height=104)

		# Act:
		database.repair_rollback_from_height(105, sync_state, RollbackRefreshEntries(), observation=(104, 102, 110, 100))

		# Assert:
		with SymbolDatabase(self.db_config) as reader:
			self.assertEqual([(104, 102, 110, 100)], fetch_sync_observations(reader))

	def test_repair_rollback_from_height_merges_sync_observation_at_surviving_height(self):
		# Arrange:
		database = self._create_database()
		database.record_sync_observation(104, 104, 109, 99)
		sync_state = _create_sync_state(status='repairing', chain_height=110, finalized_height=100, last_synced_height=104)

		# Act:
		database.repair_rollback_from_height(105, sync_state, RollbackRefreshEntries(), observation=(104, 102, 110, 100))

		# Assert:
		self.assertEqual([(104, 102, 110, 99)], fetch_sync_observations(database))

	def test_create_tables_creates_enum_types(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT pg_type.typname, enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname IN (
				'symbol_block_type',
				'symbol_receipt_group',
				'symbol_receipt_type',
				'symbol_sync_state_status'
			)
			ORDER BY pg_type.typname, enumsortorder
			'''
		)
		enum_values = cursor.fetchall()

		self.assertEqual([
			('symbol_block_type', 'nemesis'),
			('symbol_block_type', 'importance'),
			('symbol_block_type', 'normal'),
			('symbol_receipt_group', 'balanceChange'),
			('symbol_receipt_group', 'balanceTransfer'),
			('symbol_receipt_group', 'artifactExpiry'),
			('symbol_receipt_group', 'inflation'),
			('symbol_receipt_type', 'mosaicRentalFee'),
			('symbol_receipt_type', 'namespaceRentalFee'),
			('symbol_receipt_type', 'harvestFee'),
			('symbol_receipt_type', 'lockHashCompleted'),
			('symbol_receipt_type', 'lockHashExpired'),
			('symbol_receipt_type', 'lockSecretCompleted'),
			('symbol_receipt_type', 'lockSecretExpired'),
			('symbol_receipt_type', 'lockHashCreated'),
			('symbol_receipt_type', 'lockSecretCreated'),
			('symbol_receipt_type', 'mosaicExpired'),
			('symbol_receipt_type', 'namespaceExpired'),
			('symbol_receipt_type', 'namespaceDeleted'),
			('symbol_receipt_type', 'inflation'),
			('symbol_sync_state_status', 'initialized'),
			('symbol_sync_state_status', 'healthy'),
			('symbol_sync_state_status', 'repairing'),
			('symbol_sync_state_status', 'unhealthy')
		], enum_values)

	@staticmethod
	def _fetch_block_transaction_statistics_index(database):
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND indexname = 'idx_symbol_blocks_tx_statistics_cover'
			'''
		)

		return cursor.fetchall()

	def test_create_tables_creates_symbol_block_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname
			FROM pg_indexes
			WHERE schemaname = 'public'
			ORDER BY indexname
			'''
		)
		indexes = [result[0] for result in cursor.fetchall()]

		self.assertIn('idx_symbol_blocks_beneficiary_timestamp_cover', indexes)
		self.assertIn('idx_symbol_blocks_height_desc', indexes)
		self.assertIn('idx_symbol_blocks_signer_address', indexes)
		self.assertIn('idx_symbol_blocks_timestamp', indexes)
		self.assertIn('idx_symbol_blocks_tx_statistics_cover', indexes)

	@staticmethod
	def _fetch_block_beneficiary_index(database):
		cursor = database.connection.cursor()
		cursor.execute(
			"SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND indexname = %s",
			(BLOCK_BENEFICIARY_INDEX[0],))

		return cursor.fetchall()

	def test_create_tables_creates_block_beneficiary_index_with_expected_definition(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([BLOCK_BENEFICIARY_INDEX], self._fetch_block_beneficiary_index(database))

	def test_create_tables_adds_missing_block_beneficiary_index(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP INDEX idx_symbol_blocks_beneficiary_timestamp_cover')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([BLOCK_BENEFICIARY_INDEX], self._fetch_block_beneficiary_index(database))

	def test_create_tables_preserves_block_beneficiary_index_when_run_again(self):
		# Arrange:
		database = self._create_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([BLOCK_BENEFICIARY_INDEX], self._fetch_block_beneficiary_index(database))

	def test_create_tables_creates_block_transaction_statistics_index_with_expected_definition(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([BLOCK_TRANSACTION_STATISTICS_INDEX], self._fetch_block_transaction_statistics_index(database))

	def test_create_tables_adds_missing_block_transaction_statistics_index(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP INDEX idx_symbol_blocks_tx_statistics_cover')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([BLOCK_TRANSACTION_STATISTICS_INDEX], self._fetch_block_transaction_statistics_index(database))

	def test_create_tables_preserves_block_transaction_statistics_index_when_run_again(self):
		# Arrange:
		database = self._create_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([BLOCK_TRANSACTION_STATISTICS_INDEX], self._fetch_block_transaction_statistics_index(database))

	def test_create_tables_declares_block_autovacuum_insert_settings(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([('symbol_blocks', BLOCK_STORAGE_PARAMETERS)], self._fetch_table_storage_parameters(database))

	def test_create_tables_preserves_existing_block_storage_parameters(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('ALTER TABLE symbol_blocks RESET (autovacuum_vacuum_insert_threshold, autovacuum_vacuum_insert_scale_factor)')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([], self._fetch_table_storage_parameters(database))

	def test_create_tables_keeps_block_autovacuum_insert_settings_when_run_again(self):
		# Arrange:
		database = self._create_database()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([('symbol_blocks', BLOCK_STORAGE_PARAMETERS)], self._fetch_table_storage_parameters(database))

	@staticmethod
	def _fetch_table_storage_parameters(database):
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT table_class.relname, table_class.reloptions
			FROM pg_class AS table_class
			JOIN pg_namespace AS table_namespace ON table_namespace.oid = table_class.relnamespace
			WHERE table_namespace.nspname = 'public' AND table_class.relkind = 'r'
				AND table_class.reloptions IS NOT NULL
			ORDER BY table_class.relname
			''')

		return cursor.fetchall()

	def test_create_tables_creates_symbol_receipt_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND tablename = 'symbol_receipts'
			ORDER BY indexname
			'''
		)
		indexes = cursor.fetchall()

		self.assertEqual([
			(
				'idx_symbol_receipts_group_height',
				'CREATE INDEX idx_symbol_receipts_group_height ON public.symbol_receipts USING btree (receipt_group, height DESC)'
			),
			(
				'idx_symbol_receipts_height_type',
				'CREATE INDEX idx_symbol_receipts_height_type ON public.symbol_receipts USING btree (height DESC, receipt_type)'
			),
			(
				'idx_symbol_receipts_mosaic',
				'CREATE INDEX idx_symbol_receipts_mosaic ON public.symbol_receipts USING btree (mosaic_id)'
			),
			(
				'idx_symbol_receipts_recipient_group_height',
				'CREATE INDEX idx_symbol_receipts_recipient_group_height ON public.symbol_receipts '
				'USING btree (recipient_address, receipt_group, height DESC)'
			),
			(
				'idx_symbol_receipts_sender_group_height',
				'CREATE INDEX idx_symbol_receipts_sender_group_height ON public.symbol_receipts '
				'USING btree (sender_address, receipt_group, height DESC)'
			),
			(
				'idx_symbol_receipts_target',
				'CREATE INDEX idx_symbol_receipts_target ON public.symbol_receipts USING btree (target_address)'
			),
			(
				'idx_symbol_receipts_target_group_height',
				'CREATE INDEX idx_symbol_receipts_target_group_height ON public.symbol_receipts '
				'USING btree (target_address, receipt_group, height DESC)'
			),
			(
				'idx_symbol_receipts_target_type_height',
				'CREATE INDEX idx_symbol_receipts_target_type_height ON public.symbol_receipts USING btree (target_address, receipt_type, height DESC)'
			),
			(
				'idx_symbol_receipts_type_height',
				'CREATE INDEX idx_symbol_receipts_type_height ON public.symbol_receipts USING btree (receipt_type, height DESC)'
			),
			(
				'symbol_receipts_pkey',
				'CREATE UNIQUE INDEX symbol_receipts_pkey ON public.symbol_receipts USING btree (id)'
			)
		], indexes)

	def test_create_tables_creates_symbol_block_columns_and_constraints(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_blocks'
			ORDER BY ordinal_position
			'''
		)
		columns = cursor.fetchall()

		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (
				constraint_name,
				table_schema,
				table_name
			)
			WHERE table_name = 'symbol_blocks'
			ORDER BY constraint_type, column_name
			'''
		)
		key_constraints = cursor.fetchall()

		self.assertEqual([
			('height', 'int8', 'NO', None),
			('hash', 'bytea', 'NO', None),
			('previous_hash', 'bytea', 'NO', None),
			('timestamp', 'timestamp', 'NO', None),
			('network_timestamp', 'int8', 'NO', None),
			('total_fee', 'int8', 'NO', None),
			('transactions_count', 'int4', 'NO', None),
			('total_transactions_count', 'int4', 'NO', None),
			('statements_count', 'int4', 'NO', None),
			('difficulty', 'int8', 'NO', None),
			('fee_multiplier', 'int4', 'NO', None),
			('block_type', 'symbol_block_type', 'NO', None),
			('signer_public_key', 'bytea', 'NO', None),
			('signer_address', 'bytea', 'NO', None),
			('beneficiary_address', 'bytea', 'NO', None),
			('signature', 'bytea', 'NO', None),
			('size', 'int4', 'NO', None),
			('proof_gamma', 'bytea', 'NO', None),
			('proof_verification_hash', 'bytea', 'NO', None),
			('proof_scalar', 'bytea', 'NO', None),
			('state_hash', 'bytea', 'NO', None),
			('transactions_hash', 'bytea', 'NO', None),
			('receipts_hash', 'bytea', 'NO', None),
			('state_hash_sub_cache_roots', 'jsonb', 'NO', "'[]'::jsonb"),
			('voting_eligible_accounts_count', 'int4', 'YES', None),
			('harvesting_eligible_accounts_count', 'int4', 'YES', None),
			('total_voting_balance', 'int8', 'YES', None),
			('previous_importance_block_hash', 'bytea', 'YES', None),
			('block_reward', 'int4', 'YES', None),
			('raw_payload', 'jsonb', 'NO', None),
			('created_at', 'timestamp', 'NO', 'CURRENT_TIMESTAMP'),
			('updated_at', 'timestamp', 'NO', 'CURRENT_TIMESTAMP')
		], columns)
		self.assertEqual([
			('PRIMARY KEY', 'height'),
			('UNIQUE', 'hash')
		], key_constraints)

	def test_create_tables_creates_symbol_transaction_columns_and_constraints(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_transactions'
			ORDER BY ordinal_position
			'''
		)
		columns = cursor.fetchall()

		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (
				constraint_name,
				table_schema,
				table_name
			)
			WHERE table_name = 'symbol_transactions'
			ORDER BY constraint_type, column_name
			'''
		)
		key_constraints = cursor.fetchall()

		self.assertEqual([
			('id', 'int8', 'NO', "nextval('symbol_transactions_id_seq'::regclass)"),
			('hash', 'bytea', 'YES', None),
			('aggregate_hash', 'bytea', 'YES', None),
			('embedded_index', 'int4', 'YES', None),
			('is_embedded', 'bool', 'NO', None),
			('height', 'int8', 'NO', None),
			('list_sequence', 'int8', 'YES', None),
			('timestamp', 'timestamp', 'NO', None),
			('type', 'int4', 'NO', None),
			('type_name', 'symbol_transaction_type', 'NO', None),
			('signer_public_key', 'bytea', 'NO', None),
			('signer_address', 'bytea', 'NO', None),
			('recipient_address', 'bytea', 'YES', None),
			('target_address', 'bytea', 'YES', None),
			('deadline', 'timestamp', 'YES', None),
			('network_deadline', 'int8', 'YES', None),
			('max_fee', 'int8', 'YES', None),
			('effective_fee', 'int8', 'YES', None),
			('size', 'int4', 'YES', None),
			('message_type', 'symbol_transaction_message_type', 'YES', None),
			('message_payload', 'text', 'YES', None),
			('body', 'jsonb', 'YES', None),
			('raw_payload', 'jsonb', 'NO', None),
			('created_at', 'timestamp', 'NO', 'CURRENT_TIMESTAMP'),
			('updated_at', 'timestamp', 'NO', 'CURRENT_TIMESTAMP')
		], columns)
		self.assertEqual([
			('FOREIGN KEY', 'height'),
			('PRIMARY KEY', 'id'),
			('UNIQUE', 'aggregate_hash'),
			('UNIQUE', 'embedded_index'),
			('UNIQUE', 'hash')
		], key_constraints)

	def test_create_tables_creates_symbol_transaction_child_table_columns_and_constraints(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, column_name, udt_name, is_nullable
			FROM information_schema.columns
			WHERE table_name IN ('symbol_transaction_mosaics', 'symbol_transaction_addresses')
			ORDER BY table_name, ordinal_position
			'''
		)
		columns = cursor.fetchall()

		cursor.execute(
			'''
			SELECT table_name, constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (
				constraint_name,
				table_schema,
				table_name
			)
			WHERE table_name IN ('symbol_transaction_mosaics', 'symbol_transaction_addresses')
			ORDER BY table_name, constraint_type, column_name
			'''
		)
		key_constraints = cursor.fetchall()

		self.assertEqual([
			('symbol_transaction_addresses', 'transaction_id', 'int8', 'NO'),
			('symbol_transaction_addresses', 'height', 'int8', 'NO'),
			('symbol_transaction_addresses', 'address', 'bytea', 'NO'),
			('symbol_transaction_addresses', 'role', 'symbol_transaction_address_role', 'NO'),
			('symbol_transaction_mosaics', 'transaction_id', 'int8', 'NO'),
			('symbol_transaction_mosaics', 'height', 'int8', 'NO'),
			('symbol_transaction_mosaics', 'mosaic_id', 'varchar', 'NO'),
			('symbol_transaction_mosaics', 'amount', 'int8', 'NO'),
			('symbol_transaction_mosaics', 'role', 'symbol_transaction_mosaic_role', 'NO'),
			('symbol_transaction_mosaics', 'position', 'int4', 'NO')
		], columns)
		self.assertEqual([
			('symbol_transaction_addresses', 'FOREIGN KEY', 'height'),
			('symbol_transaction_addresses', 'FOREIGN KEY', 'transaction_id'),
			('symbol_transaction_addresses', 'PRIMARY KEY', 'address'),
			('symbol_transaction_addresses', 'PRIMARY KEY', 'role'),
			('symbol_transaction_addresses', 'PRIMARY KEY', 'transaction_id'),
			('symbol_transaction_mosaics', 'FOREIGN KEY', 'height'),
			('symbol_transaction_mosaics', 'FOREIGN KEY', 'transaction_id'),
			('symbol_transaction_mosaics', 'PRIMARY KEY', 'mosaic_id'),
			('symbol_transaction_mosaics', 'PRIMARY KEY', 'position'),
			('symbol_transaction_mosaics', 'PRIMARY KEY', 'role'),
			('symbol_transaction_mosaics', 'PRIMARY KEY', 'transaction_id')
		], key_constraints)

	def test_create_tables_adds_private_metadata_target_role(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname = 'symbol_transaction_mosaic_role'
			ORDER BY enumsortorder
			''')
		self.assertEqual([
			('transfer',), ('hash_lock',), ('secret_lock',), ('revocation',),
			('restriction',), ('definition',), ('metadata_target',)
		], cursor.fetchall())

	def test_create_tables_does_not_add_metadata_target_parent_column(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name
			FROM information_schema.columns
			WHERE table_name = 'symbol_transactions' AND column_name LIKE '%metadata%target%id%'
			''')
		self.assertEqual([], cursor.fetchall())

	def test_create_tables_creates_symbol_transaction_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND indexname LIKE 'idx_symbol_transaction%'
			ORDER BY indexname
			'''
		)
		indexes = [result[0] for result in cursor.fetchall()]

		self.assertEqual([
			'idx_symbol_transaction_addresses_address_list_order',
			'idx_symbol_transaction_addresses_height',
			'idx_symbol_transaction_mosaics_height',
			'idx_symbol_transaction_mosaics_mosaic_height',
			'idx_symbol_transaction_mosaics_mosaic_role_list_order',
			'idx_symbol_transactions_height_all',
			'idx_symbol_transactions_height_desc',
			'idx_symbol_transactions_list_sequence_desc',
			'idx_symbol_transactions_recipient_height',
			'idx_symbol_transactions_signer_address',
			'idx_symbol_transactions_signer_height',
			'idx_symbol_transactions_timestamp',
			'idx_symbol_transactions_top_level_signer_address_height',
			'idx_symbol_transactions_top_level_type_height',
			'idx_symbol_transactions_type_height'
		], indexes)

	@staticmethod
	def _fetch_transaction_top_level_type_index(cursor):
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND indexname = 'idx_symbol_transactions_top_level_type_height'
			''')
		return cursor.fetchall()

	def test_create_tables_adds_missing_transaction_top_level_type_index(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP INDEX idx_symbol_transactions_top_level_type_height')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([TRANSACTION_TOP_LEVEL_TYPE_INDEX], self._fetch_transaction_top_level_type_index(cursor))

	def test_create_tables_preserves_transaction_top_level_type_index_when_run_again(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([TRANSACTION_TOP_LEVEL_TYPE_INDEX], self._fetch_transaction_top_level_type_index(cursor))

	@staticmethod
	def _fetch_transaction_top_level_signer_address_index(cursor):
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND indexname = 'idx_symbol_transactions_top_level_signer_address_height'
			''')
		return cursor.fetchall()

	def test_create_tables_adds_missing_transaction_top_level_signer_address_index(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP INDEX idx_symbol_transactions_top_level_signer_address_height')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([TRANSACTION_TOP_LEVEL_SIGNER_ADDRESS_INDEX], self._fetch_transaction_top_level_signer_address_index(cursor))

	def test_create_tables_preserves_transaction_top_level_signer_address_index_when_run_again(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual([TRANSACTION_TOP_LEVEL_SIGNER_ADDRESS_INDEX], self._fetch_transaction_top_level_signer_address_index(cursor))

	@staticmethod
	def _fetch_transaction_relation_list_order_indexes(cursor):
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND indexname IN (
					'idx_symbol_transaction_addresses_address_list_order',
					'idx_symbol_transaction_mosaics_mosaic_role_list_order'
				)
			ORDER BY indexname
			''')
		return cursor.fetchall()

	def test_create_tables_adds_missing_transaction_relation_list_order_indexes(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP INDEX idx_symbol_transaction_addresses_address_list_order')
		cursor.execute('DROP INDEX idx_symbol_transaction_mosaics_mosaic_role_list_order')
		database.connection.commit()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual(
			[TRANSACTION_ADDRESS_LIST_ORDER_INDEX, TRANSACTION_MOSAIC_LIST_ORDER_INDEX],
			self._fetch_transaction_relation_list_order_indexes(cursor))

	def test_create_tables_preserves_transaction_relation_list_order_indexes_when_run_again(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual(
			[TRANSACTION_ADDRESS_LIST_ORDER_INDEX, TRANSACTION_MOSAIC_LIST_ORDER_INDEX],
			self._fetch_transaction_relation_list_order_indexes(cursor))

	def test_create_tables_creates_transaction_height_indexes_with_expected_definitions(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT
				index_class.relname,
				table_class.relname,
				access_method.amname,
				index_data.indisunique,
				index_data.indnkeyatts,
				index_data.indnatts,
				index_data.indisvalid,
				index_data.indisready,
				index_data.indislive,
				pg_get_indexdef(index_data.indexrelid, 1, true),
				pg_get_expr(index_data.indexprs, index_data.indrelid),
				pg_get_expr(index_data.indpred, index_data.indrelid)
			FROM pg_index AS index_data
			JOIN pg_class AS index_class ON index_class.oid = index_data.indexrelid
			JOIN pg_class AS table_class ON table_class.oid = index_data.indrelid
			JOIN pg_namespace AS table_namespace ON table_namespace.oid = table_class.relnamespace
			JOIN pg_am AS access_method ON access_method.oid = index_class.relam
			WHERE table_namespace.nspname = 'public'
				AND index_class.relname IN (%s, %s)
			ORDER BY index_class.relname
			''',
			('idx_symbol_transaction_mosaics_height', 'idx_symbol_transactions_height_all'))
		self.assertEqual([
			(
				'idx_symbol_transaction_mosaics_height',
				'symbol_transaction_mosaics',
				'btree',
				False,
				1,
				1,
				True,
				True,
				True,
				'height',
				None,
				None
			),
			(
				'idx_symbol_transactions_height_all',
				'symbol_transactions',
				'btree',
				False,
				1,
				1,
				True,
				True,
				True,
				'height',
				None,
				None
			)
		], cursor.fetchall())

	def test_create_tables_adds_missing_height_indexes_to_existing_tables_idempotently(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		cursor.execute('DROP INDEX idx_symbol_transaction_mosaics_height')
		cursor.execute('DROP INDEX idx_symbol_transactions_height_all')
		database.connection.commit()
		cursor.execute(
			'''
			SELECT table_name
			FROM information_schema.tables
			WHERE table_schema = 'public'
				AND table_name IN ('symbol_transaction_mosaics', 'symbol_transactions')
			ORDER BY table_name
			''')
		self.assertEqual(['symbol_transaction_mosaics', 'symbol_transactions'], [row[0] for row in cursor.fetchall()])

		# Act:
		database.create_tables()

		# Assert:
		created_indexes = self._fetch_transaction_height_indexes(cursor)
		self.assertEqual([
			'idx_symbol_transaction_mosaics_height',
			'idx_symbol_transactions_height_all'
		], [row[0] for row in created_indexes])

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual(created_indexes, self._fetch_transaction_height_indexes(cursor))

	def test_create_tables_creates_symbol_transaction_partial_indexes_with_predicate(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE schemaname = 'public'
				AND indexname IN (
					'idx_symbol_transactions_height_desc',
					'idx_symbol_transactions_list_sequence_desc',
					'idx_symbol_transactions_top_level_signer_address_height',
					'idx_symbol_transactions_top_level_type_height'
				)
			ORDER BY indexname
			'''
		)
		indexes = cursor.fetchall()

		self.assertEqual([
			(
				'idx_symbol_transactions_height_desc',
				'CREATE INDEX idx_symbol_transactions_height_desc ON public.symbol_transactions USING btree '
				'(height DESC, id DESC) WHERE (is_embedded = false)'
			),
			(
				'idx_symbol_transactions_list_sequence_desc',
				'CREATE INDEX idx_symbol_transactions_list_sequence_desc ON public.symbol_transactions USING btree '
				'(list_sequence DESC) WHERE (is_embedded = false)'
			),
			TRANSACTION_TOP_LEVEL_SIGNER_ADDRESS_INDEX,
			TRANSACTION_TOP_LEVEL_TYPE_INDEX
		], indexes)

	def test_create_tables_creates_symbol_transaction_list_sequence(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT relname
			FROM pg_class
			WHERE relkind = 'S'
				AND relname = 'symbol_transaction_list_sequence_seq'
			'''
		)
		sequences = cursor.fetchall()

		self.assertEqual([('symbol_transaction_list_sequence_seq',)], sequences)

	def test_create_tables_creates_symbol_receipt_columns_and_constraints(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT column_name, udt_name, is_nullable, column_default
			FROM information_schema.columns
			WHERE table_name = 'symbol_receipts'
			ORDER BY ordinal_position
			'''
		)
		columns = cursor.fetchall()

		cursor.execute(
			'''
			SELECT constraint_type, column_name
			FROM information_schema.table_constraints
			JOIN information_schema.key_column_usage USING (
				constraint_name,
				table_schema,
				table_name
			)
			WHERE table_name = 'symbol_receipts'
			ORDER BY constraint_type, column_name
			'''
		)
		key_constraints = cursor.fetchall()

		self.assertEqual([
			('id', 'int8', 'NO', "nextval('symbol_receipts_id_seq'::regclass)"),
			('height', 'int8', 'NO', None),
			('receipt_type', 'symbol_receipt_type', 'NO', None),
			('receipt_group', 'symbol_receipt_group', 'NO', None),
			('version', 'int4', 'NO', None),
			('source_primary_id', 'int8', 'YES', None),
			('source_secondary_id', 'int8', 'YES', None),
			('sender_address', 'bytea', 'YES', None),
			('recipient_address', 'bytea', 'YES', None),
			('target_address', 'bytea', 'YES', None),
			('mosaic_id', 'varchar', 'YES', None),
			('amount', 'int8', 'NO', '0'),
			('artifact_id', 'varchar', 'YES', None),
			('raw_payload', 'jsonb', 'NO', None)
		], columns)
		self.assertEqual([
			('FOREIGN KEY', 'height'),
			('PRIMARY KEY', 'id')
		], key_constraints)

	def test_check_connection_returns_true_when_sync_state_exists(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state())

		# Act:
		result = database.check_connection()

		# Assert:
		self.assertTrue(result)

	def test_check_connection_returns_false_when_sync_state_is_absent(self):
		# Arrange:
		database = self._create_database()

		# Act:
		result = database.check_connection()

		# Assert:
		self.assertFalse(result)

	def test_get_sync_state_returns_none_when_empty(self):
		# Arrange:
		database = self._create_database()

		# Act:
		result = database.get_sync_state()

		# Assert:
		self.assertIsNone(result)

	def test_can_upsert_sync_state(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()

		# Act:
		database.upsert_sync_state(_create_sync_state())

		# Assert:
		cursor.execute(
			'''
			SELECT
				status,
				chain_height,
				finalized_height,
				finalized_hash,
				finalized_epoch,
				finalized_point,
				last_synced_height,
				last_synced_block_hash
			FROM symbol_sync_state
			WHERE id = 1
			'''
		)
		result = cursor.fetchone()

		self.assertEqual('healthy', result[0])
		self.assertEqual(10, result[1])
		self.assertEqual(8, result[2])
		self.assertEqual(bytes(b'finalized'), bytes(result[3]))
		self.assertEqual(2, result[4])
		self.assertEqual(3, result[5])
		self.assertEqual(10, result[6])
		self.assertEqual(bytes(b'last'), bytes(result[7]))

	def test_get_sync_state_returns_upserted_value(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state())

		# Act:
		result = database.get_sync_state()

		# Assert:
		self.assertEqual('healthy', result['status'])
		self.assertEqual(10, result['chain_height'])
		self.assertEqual(8, result['finalized_height'])
		self.assertEqual(bytes(b'finalized'), bytes(result['finalized_hash']))
		self.assertEqual(2, result['finalized_epoch'])
		self.assertEqual(3, result['finalized_point'])
		self.assertEqual(10, result['last_synced_height'])
		self.assertEqual(
			bytes(b'last'),
			bytes(result['last_synced_block_hash'])
		)

	def test_mark_sync_write_intent_creates_initialized_state_without_watermarks(self):
		# Arrange:
		database = self._create_database()

		# Act:
		database.mark_sync_write_intent(7)

		# Assert:
		self.assertEqual({
			'status': 'initialized',
			'chain_height': None,
			'finalized_height': None,
			'finalized_hash': None,
			'finalized_epoch': None,
			'finalized_point': None,
			'last_synced_height': None,
			'last_synced_block_hash': None,
			'dirty_state_from_height': 7
		}, database.get_sync_state())

	def test_mark_sync_write_intent_preserves_existing_state_and_updated_at_for_higher_height(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state(status='repairing', dirty_state_from_height=10))
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT status, chain_height, finalized_height, finalized_hash, finalized_epoch, finalized_point, '
			'last_synced_height, last_synced_block_hash, dirty_state_from_height, updated_at '
			'FROM symbol_sync_state WHERE id = 1')
		before = cursor.fetchone()

		# Act:
		database.mark_sync_write_intent(20)

		# Assert:
		cursor.execute(
			'SELECT status, chain_height, finalized_height, finalized_hash, finalized_epoch, finalized_point, '
			'last_synced_height, last_synced_block_hash, dirty_state_from_height, updated_at '
			'FROM symbol_sync_state WHERE id = 1')
		self.assertEqual(before, cursor.fetchone())

	def test_mark_sync_write_intent_converges_to_minimum(self):
		# Arrange:
		database = self._create_database()
		database.mark_sync_write_intent(10)
		database.mark_sync_write_intent(20)

		# Act:
		database.mark_sync_write_intent(5)

		# Assert:
		self.assertEqual(5, database.get_sync_state()['dirty_state_from_height'])

	def test_mark_sync_unhealthy_rolls_back_update_failure_and_keeps_connection_usable(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state(dirty_state_from_height=3))
		cursor = database.connection.cursor()
		cursor.execute('DROP TABLE symbol_sync_state')
		# The DROP is uncommitted; PostgreSQL transactional DDL lets the later rollback undo the DROP itself.

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.mark_sync_unhealthy()

		# Assert:
		cursor.execute("SELECT to_regclass('symbol_sync_state')")
		self.assertEqual(('symbol_sync_state',), cursor.fetchone())

		# Act:
		database.mark_sync_unhealthy()

		# Assert:
		sync_state = database.get_sync_state()
		self.assertEqual('unhealthy', sync_state['status'])
		self.assertEqual(3, sync_state['dirty_state_from_height'])

	def test_can_update_existing_sync_state(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state())

		# Act:
		database.upsert_sync_state(_create_sync_state(
			status='repairing',
			last_synced_height=4,
			last_synced_block_hash=b'repaired'
		))

		# Assert:
		result = database.get_sync_state()

		self.assertEqual('repairing', result['status'])
		self.assertEqual(4, result['last_synced_height'])
		self.assertEqual(
			bytes(b'repaired'),
			bytes(result['last_synced_block_hash'])
		)

	def test_checkpoint_sync_state_publishes_batch_and_clears_dirty_marker(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state(
			last_synced_height=1,
			last_synced_block_hash=b'old-checkpoint',
			dirty_state_from_height=2))

		# Act:
		database.checkpoint_sync_state(_create_sync_state(
			chain_height=4,
			last_synced_height=3,
			last_synced_block_hash=b'new-checkpoint',
			dirty_state_from_height=None))

		# Assert:
		result = database.get_sync_state()
		self.assertEqual(4, result['chain_height'])
		self.assertEqual(3, result['last_synced_height'])
		self.assertEqual(bytes(b'new-checkpoint'), bytes(result['last_synced_block_hash']))
		self.assertIsNone(result['dirty_state_from_height'])

	def test_checkpoint_sync_state_prunes_observations_at_or_below_finalized_height(self):
		# Arrange:
		database = self._create_database()
		database.record_sync_observation(99, 99, 104, 95)
		database.record_sync_observation(100, 100, 105, 95)
		database.record_sync_observation(101, 101, 106, 95)
		sync_state = _create_sync_state(chain_height=107, finalized_height=105, last_synced_height=106)

		# Act:
		database.checkpoint_sync_state(sync_state)

		# Assert:
		self.assertEqual([(101, 101, 106, 95)], fetch_sync_observations(database))

	def test_checkpoint_sync_state_preserves_observations_when_finalized_height_is_none(self):
		# Arrange:
		database = self._create_database()
		database.record_sync_observation(99, 99, 104, 0)
		database.record_sync_observation(100, 100, 106, 0)
		sync_state = _create_sync_state(
			chain_height=106,
			finalized_height=None,
			finalized_hash=None,
			finalized_epoch=None,
			finalized_point=None,
			last_synced_height=105)

		# Act:
		database.checkpoint_sync_state(sync_state)

		# Assert:
		self.assertEqual([(99, 99, 104, 0), (100, 100, 106, 0)], fetch_sync_observations(database))

	def test_checkpoint_sync_state_rolls_back_watermark_marker_and_observations_when_commit_fails(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state(
			chain_height=4,
			finalized_height=1,
			last_synced_height=1,
			last_synced_block_hash=b'old-checkpoint',
			dirty_state_from_height=2))
		database.record_sync_observation(1, 1, 2, 1)
		database.record_sync_observation(2, 2, 3, 1)
		database.record_sync_observation(3, 3, 4, 1)
		previous_sync_state = fetch_normalized_sync_state(database)
		checkpoint_state = _create_sync_state(
			chain_height=4,
			finalized_height=3,
			finalized_hash=b'finalized-checkpoint',
			last_synced_height=3,
			last_synced_block_hash=b'new-checkpoint',
			dirty_state_from_height=None)
		original_connection = database.connection
		database.connection = FailingCommitConnection(original_connection)

		# Act:
		try:
			with self.assertRaisesRegex(RuntimeError, '^commit failed$'):
				database.checkpoint_sync_state(checkpoint_state)
		finally:
			database.connection = original_connection

		# Assert:
		# Read through the restored connection so uncommitted writes would be visible if rollback did not run.
		self.assertEqual(previous_sync_state, fetch_normalized_sync_state(database))
		self.assertEqual([(1, 1, 2, 1), (2, 2, 3, 1), (3, 3, 4, 1)], fetch_sync_observations(database))

		# Act:
		database.checkpoint_sync_state(checkpoint_state)

		# Assert:
		self.assertEqual(checkpoint_state, fetch_normalized_sync_state(database))
		self.assertEqual([(3, 3, 4, 1)], fetch_sync_observations(database))

	def test_upsert_sync_state_rolls_back_invalid_status_and_keeps_connection_usable(self):
		# Arrange:
		database = self._create_database()
		database.upsert_sync_state(_create_sync_state())
		before_sync_state = database.get_sync_state()

		# Act:
		with self.assertRaises(PsycopgError):
			database.upsert_sync_state(_create_sync_state(status='invalid'))

		# Assert: the same connection can read the committed row without a manual rollback.
		self.assertEqual(before_sync_state, database.get_sync_state())

	def test_rejects_non_singleton_sync_state_row(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			cursor.execute(
				'INSERT INTO symbol_sync_state (id, status) '
				'VALUES (2, \'initialized\')'
			)

	def test_mark_account_refresh_failed_preserves_successful_run(self):
		# Arrange: seed prior success, then let the public refresh workflow own the next run.
		database = self._create_database()
		seed_account_refresh_state(database, {
			'status': 'healthy', 'last_successful_run_id': 'successful-run', 'last_completed_height': 100
		})

		# Act: start a failing refresh and record its failure through the owner-checked API.
		database.begin_account_refresh('failed-run', datetime.datetime(2026, 1, 1))
		database.mark_account_refresh_failed('failed-run', 'failed')

		# Assert:
		result = database.get_account_refresh_state()

		self.assertEqual('successful-run', result['last_successful_run_id'])
		self.assertEqual('unhealthy', result['status'])
		self.assertEqual('failed', result['last_error'])

	def test_can_upsert_account_current_state_and_replace_mosaics(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		updated_account_row, updated_mosaic_rows = _create_account_row(
			observed_height=20,
			mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': '30000000000'}],
			importance='200')

		# Act:
		database.upsert_account_current_state(account_row, mosaic_rows)
		database.upsert_account_current_state(updated_account_row, updated_mosaic_rows)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT importance, first_seen_height, last_seen_height
			FROM symbol_accounts
			WHERE address = %s
			''',
			(bytes.fromhex(ADDRESS1),))
		account_result = cursor.fetchone()
		cursor.execute(
			'''
			SELECT mosaic_id, amount, updated_at_height
			FROM symbol_account_mosaics
			WHERE address = %s
			''',
			(bytes.fromhex(ADDRESS1),))
		mosaic_results = cursor.fetchall()

		self.assertEqual((200, 10, 20), account_result)
		self.assertEqual([(NATIVE_MOSAIC_ID, 30000000000, 20)], mosaic_results)

	def test_upsert_account_current_state_rolls_back_when_account_row_is_invalid(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row(ADDRESS1)
		account_row['account_type'] = 'invalid'

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_account_current_state(account_row, mosaic_rows)

		cursor = database.connection.cursor()
		cursor.execute('SELECT COUNT(*) FROM symbol_accounts')
		self.assertEqual((0,), cursor.fetchone())

	def test_upsert_account_current_state_clears_existing_mosaics_when_replaced_with_empty_list(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		updated_account_row, updated_mosaic_rows = _create_account_row(
			observed_height=20,
			mosaics=[])

		# Act:
		database.upsert_account_current_state(account_row, mosaic_rows)
		database.upsert_account_current_state(updated_account_row, updated_mosaic_rows)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT COUNT(*) FROM symbol_account_mosaics WHERE address = %s',
			(bytes.fromhex(ADDRESS1),))

		self.assertEqual((0,), cursor.fetchone())

	def test_upsert_account_current_state_never_overwrites_importance_percentage(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		account_row['importance_percentage'] = Decimal('0.75')
		updated_account_row, updated_mosaic_rows = _create_account_row(importance='200')

		# Act:
		database.upsert_account_current_state(account_row, mosaic_rows)
		database.upsert_account_current_state(updated_account_row, updated_mosaic_rows)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT importance, importance_percentage FROM symbol_accounts WHERE address = %s', (bytes.fromhex(ADDRESS1),))

		self.assertEqual((200, Decimal('0.75')), cursor.fetchone())

	def test_upsert_account_current_state_preserves_harvesting_active_when_not_overwriting(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		account_row['is_harvesting_active'] = False
		updated_account_row, updated_mosaic_rows = _create_account_row()
		updated_account_row['is_harvesting_active'] = True

		# Act:
		database.upsert_account_current_state(account_row, mosaic_rows)
		database.upsert_account_current_state(
			updated_account_row,
			updated_mosaic_rows,
			overwrite_is_harvesting_active=False)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT is_harvesting_active FROM symbol_accounts WHERE address = %s', (bytes.fromhex(ADDRESS1),))

		self.assertEqual((False,), cursor.fetchone())

	def test_can_upsert_account_current_state_and_overwrite_harvesting_active_by_default(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		account_row['is_harvesting_active'] = False
		updated_account_row, updated_mosaic_rows = _create_account_row(importance='200')
		updated_account_row['is_harvesting_active'] = True

		# Act:
		database.upsert_account_current_state(account_row, mosaic_rows)
		database.upsert_account_current_state(updated_account_row, updated_mosaic_rows)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT importance, is_harvesting_active FROM symbol_accounts WHERE address = %s',
			(bytes.fromhex(ADDRESS1),))

		self.assertEqual((200, True), cursor.fetchone())

	def test_get_recently_harvesting_addresses_returns_distinct_addresses_at_or_after_cutoff(self):
		# Arrange:
		database = self._create_database()
		cutoff = datetime.datetime(2026, 1, 1, 0, 2, tzinfo=datetime.timezone.utc)
		database.upsert_blocks([
			_create_block(1, beneficiary_address=b'straddle', timestamp=cutoff - datetime.timedelta(microseconds=2)),
			_create_block(2, beneficiary_address=b'before-only', timestamp=cutoff - datetime.timedelta(microseconds=1)),
			_create_block(3, beneficiary_address=b'at-cutoff-only', timestamp=cutoff),
			_create_block(4, beneficiary_address=b'straddle', timestamp=cutoff + datetime.timedelta(seconds=1)),
			_create_block(5, beneficiary_address=b'after-only', timestamp=cutoff + datetime.timedelta(seconds=2))
		])

		# Act:
		result = database.get_recently_harvesting_addresses(cutoff)

		# Assert:
		self.assertEqual({b'at-cutoff-only', b'straddle', b'after-only'}, result)

	def test_can_upsert_multisig(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		database.upsert_account_current_state(account_row, mosaic_rows)
		multisig_row = {
			'address': bytes.fromhex(ADDRESS1),
			'min_approval': 2,
			'min_removal': 1,
			'cosignatory_addresses': [bytes.fromhex('AA' * 24)],
			'multisig_addresses': [bytes.fromhex('BB' * 24)],
			'updated_at_height': 50
		}

		# Act:
		database.upsert_multisig(bytes.fromhex(ADDRESS1), multisig_row)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT min_approval, min_removal, cosignatory_addresses, multisig_addresses, updated_at_height
			FROM symbol_multisig
			WHERE address = %s
			''',
			(bytes.fromhex(ADDRESS1),))
		result = cursor.fetchone()

		self.assertEqual((
			multisig_row['min_approval'],
			multisig_row['min_removal'],
			multisig_row['cosignatory_addresses'],
			multisig_row['multisig_addresses'],
			multisig_row['updated_at_height']
		), (
			result[0],
			result[1],
			[bytes(value) for value in result[2]],
			[bytes(value) for value in result[3]],
			result[4]
		))

	def test_upsert_multisig_deletes_when_none(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		database.upsert_account_current_state(account_row, mosaic_rows)
		multisig_row = {
			'address': bytes.fromhex(ADDRESS1),
			'min_approval': 2,
			'min_removal': 1,
			'cosignatory_addresses': [bytes.fromhex('AA' * 24)],
			'multisig_addresses': [bytes.fromhex('BB' * 24)],
			'updated_at_height': 50
		}
		database.upsert_multisig(bytes.fromhex(ADDRESS1), multisig_row)

		# Act:
		database.upsert_multisig(bytes.fromhex(ADDRESS1), None)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT COUNT(*) FROM symbol_multisig WHERE address = %s', (bytes.fromhex(ADDRESS1),))

		self.assertEqual((0,), cursor.fetchone())

	def test_can_update_existing_multisig(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		database.upsert_account_current_state(account_row, mosaic_rows)
		first_multisig_row = {
			'address': bytes.fromhex(ADDRESS1),
			'min_approval': 2,
			'min_removal': 1,
			'cosignatory_addresses': [bytes.fromhex('AA' * 24)],
			'multisig_addresses': [bytes.fromhex('BB' * 24)],
			'updated_at_height': 50
		}
		second_multisig_row = {
			'address': bytes.fromhex(ADDRESS1),
			'min_approval': 3,
			'min_removal': 2,
			'cosignatory_addresses': [bytes.fromhex('CC' * 24)],
			'multisig_addresses': [bytes.fromhex('DD' * 24)],
			'updated_at_height': 60
		}

		# Act:
		database.upsert_multisig(bytes.fromhex(ADDRESS1), first_multisig_row)
		database.upsert_multisig(bytes.fromhex(ADDRESS1), second_multisig_row)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT min_approval, min_removal, cosignatory_addresses, multisig_addresses, updated_at_height
			FROM symbol_multisig
			WHERE address = %s
			''',
			(bytes.fromhex(ADDRESS1),))
		result = cursor.fetchone()

		self.assertEqual(3, result[0])
		self.assertEqual(2, result[1])
		self.assertEqual([bytes.fromhex('CC' * 24)], [bytes(value) for value in result[2]])
		self.assertEqual([bytes.fromhex('DD' * 24)], [bytes(value) for value in result[3]])
		self.assertEqual(60, result[4])

	def test_snapshot_page_replaces_address_height_when_same_account_is_saved_again(self):
		# Arrange: the node height differs from both the observed and snapshot heights.
		database = self._create_database()
		row, mosaics = _create_account_row(observed_height=80, addressHeight='17')
		entry = {
			'refresh_run_id': 'run-1', 'account_search_order': 0, 'account_row': row,
			'mosaic_rows': mosaics, 'snapshot_height': 90, 'snapshot_at': datetime.datetime(2026, 1, 1)
		}
		_insert_account_refresh_snapshot_rows(database, entry)
		cursor = database.connection.cursor()
		cursor.execute('SELECT address_height, snapshot_height FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s', ('run-1',))
		self.assertEqual((17, 90), cursor.fetchone())
		row['address_height'] = 19

		# Act: the same account is saved again in the same generation.
		_insert_account_refresh_snapshot_rows(database, entry)

		# Assert:
		cursor.execute('SELECT address_height, snapshot_height FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s', ('run-1',))
		self.assertEqual((19, 90), cursor.fetchone())

	def test_snapshot_address_height_is_independent_of_later_current_state_changes(self):
		# Arrange: persist a snapshot and a different current value for the same account.
		database = self._create_database()
		row, mosaics = _create_account_row(observed_height=80, addressHeight='17')
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 0, 'account_row': row,
			'mosaic_rows': mosaics, 'snapshot_height': 90, 'snapshot_at': datetime.datetime(2026, 1, 1)
		})
		row['address_height'] = 42

		# Act:
		database.upsert_account_current_state(row, mosaics)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT address_height, snapshot_height FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s', ('run-1',))
		self.assertEqual((17, 90), cursor.fetchone())
		cursor.execute('SELECT address_height FROM symbol_accounts WHERE address = %s', (bytes.fromhex(ADDRESS1),))
		self.assertEqual((42,), cursor.fetchone())

	def test_finalize_account_refresh_publishes_height_and_validity_with_new_generation(self):
		# Arrange:
		database = self._create_database()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'old', 'valid_run_id': 'old', 'height_ready_run_id': 'old',
			'last_completed_at': datetime.datetime(2025, 1, 1)
		})
		row, mosaics = _create_account_row(observed_height=80, addressHeight='17')
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 0, 'account_row': row,
			'mosaic_rows': mosaics, 'snapshot_height': 90, 'snapshot_at': datetime.datetime(2026, 1, 1)
		})
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))

		# Act:
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 90, datetime.datetime(2026, 1, 2))

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual(('run-1', 'old', None, 'run-1', 'run-1', datetime.datetime(2026, 1, 2)), (
			state['last_successful_run_id'], state['previous_successful_run_id'], state['running_run_id'],
			state['valid_run_id'], state['height_ready_run_id'], state['last_completed_at']))

	def test_finalize_account_refresh_rejects_missing_snapshot_height_and_preserves_publication(self):
		# Arrange: deliberately omit the address height required before publishing a new generation.
		database = self._create_database()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'old', 'valid_run_id': 'old', 'height_ready_run_id': 'old'
		})
		cursor = database.connection.cursor()
		cursor.execute("""
			INSERT INTO symbol_account_refresh_accounts
			(refresh_run_id, address, address_text, account_search_order, importance, snapshot_height, snapshot_at)
			VALUES ('new', %s, 'account', 0, 1, 10, CURRENT_TIMESTAMP)
		""", (bytes.fromhex(ADDRESS1),))
		database.connection.commit()
		database.begin_account_refresh('new', datetime.datetime(2026, 1, 1))
		before = database.get_account_refresh_state()

		# Act + Assert: no incomplete snapshot is promoted.
		with self.assertRaisesRegex(RuntimeError, '^Symbol account refresh has missing address heights$'):
			database.finalize_account_refresh('new', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 2))

		self.assertEqual(before, database.get_account_refresh_state())

	def test_can_insert_snapshot_rows_and_update_importance_percentages(self):
		# Arrange:
		database = self._create_database()
		account_row1, mosaic_rows1 = _create_account_row(ADDRESS1, importance='100')
		account_row2, mosaic_rows2 = _create_account_row(ADDRESS2, importance='300')
		for account_row, mosaic_rows in ((account_row1, mosaic_rows1), (account_row2, mosaic_rows2)):
			database.upsert_account_current_state(account_row, mosaic_rows)
		snapshot_at = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)

		# Act:
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 0,
			'account_row': account_row1, 'mosaic_rows': mosaic_rows1, 'snapshot_height': 10, 'snapshot_at': snapshot_at
		})
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 1,
			'account_row': account_row2, 'mosaic_rows': mosaic_rows2, 'snapshot_height': 10, 'snapshot_at': snapshot_at
		})
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, snapshot_at)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT address, importance_percentage
			FROM symbol_account_refresh_accounts
			WHERE refresh_run_id = 'run-1'
			ORDER BY address
			'''
		)
		snapshot_results = [(bytes(row[0]), row[1]) for row in cursor.fetchall()]
		cursor.execute('SELECT address, importance_percentage FROM symbol_accounts ORDER BY address')
		current_results = [(bytes(row[0]), row[1]) for row in cursor.fetchall()]

		self.assertEqual([
			(bytes.fromhex(ADDRESS1), Decimal('0.25')),
			(bytes.fromhex(ADDRESS2), Decimal('0.75'))
		], snapshot_results)
		self.assertEqual(snapshot_results, current_results)
		state = database.get_account_refresh_state()
		self.assertEqual('healthy', state['status'])
		self.assertEqual('run-1', state['last_successful_run_id'])
		self.assertEqual(('run-1', 'run-1'), (state['valid_run_id'], state['height_ready_run_id']))
		self.assertEqual(10, state['last_completed_height'])
		self.assertEqual(snapshot_at.replace(tzinfo=None), state['last_completed_at'])
		self.assertIsNone(state['last_error'])

	def test_finalize_account_refresh_sets_zero_percentage_when_total_importance_is_zero(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row(importance='0')
		database.upsert_account_current_state(account_row, mosaic_rows)
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 0,
			'account_row': account_row, 'mosaic_rows': mosaic_rows, 'snapshot_height': 10,
			'snapshot_at': datetime.datetime(2026, 1, 1)
		})
		# Act:
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 1))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT importance_percentage FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s', ('run-1',))

		self.assertEqual((Decimal('0'),), cursor.fetchone())

	@staticmethod
	def _begin_account_refresh_with_page(database, run_id, snapshot_at, importances, provisional_total_importance=None):
		database.begin_account_refresh(run_id, snapshot_at)
		database.upsert_account_refresh_page(
			_create_account_refresh_entries(run_id, snapshot_at, importances), 1, provisional_total_importance)

	@staticmethod
	def _fetch_snapshot_importance_rows(database, run_id):
		cursor = database.connection.cursor()
		cursor.execute('''
			SELECT address, importance_percentage, xmin::text
			FROM symbol_account_refresh_accounts
			WHERE refresh_run_id = %s
			ORDER BY address
		''', (run_id,))
		return cursor.fetchall()

	@staticmethod
	def _fetch_current_importance_rows(database):
		cursor = database.connection.cursor()
		cursor.execute('SELECT address, importance_percentage, xmin::text FROM symbol_accounts ORDER BY address')
		return cursor.fetchall()

	def _assert_importance_percentages(self, expected, rows):
		self.assertEqual(expected, {bytes(address).hex().upper(): percentage for address, percentage, _ in rows})

	def test_get_last_successful_refresh_total_importance_sums_last_successful_run(self):
		# Arrange:
		database = self._create_database()
		first_started_at = datetime.datetime(2026, 1, 1)
		self._begin_account_refresh_with_page(database, 'run-1', first_started_at, {ADDRESS1: 100, ADDRESS2: 300})
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, first_started_at)
		second_started_at = datetime.datetime(2026, 1, 2)
		self._begin_account_refresh_with_page(database, 'run-2', second_started_at, {ADDRESS1: 200, ADDRESS2: 600})
		database.finalize_account_refresh('run-2', NATIVE_MOSAIC_ID, 10, second_started_at)

		# Act:
		total_importance = database.get_last_successful_refresh_total_importance()

		# Assert:
		self.assertEqual(Decimal(800), total_importance)
		self.assertIsInstance(total_importance, Decimal)

	def test_get_last_successful_refresh_total_importance_returns_none_without_successful_run(self):
		# Arrange:
		database = self._create_database()
		self._begin_account_refresh_with_page(database, 'running', datetime.datetime(2026, 1, 1), {ADDRESS1: 100})

		# Act:
		total_importance = database.get_last_successful_refresh_total_importance()

		# Assert:
		self.assertIsNone(total_importance)

	def test_upsert_account_refresh_page_stores_provisional_importance_percentage(self):
		# Arrange: the page replaces one existing snapshot row and inserts another.
		database = self._create_database()
		snapshot_at = datetime.datetime(2026, 1, 1)
		self._begin_account_refresh_with_page(database, 'run-1', snapshot_at, {ADDRESS1: 50})
		entries = _create_account_refresh_entries('run-1', snapshot_at, {ADDRESS1: 100, ADDRESS2: 300})

		# Act:
		database.upsert_account_refresh_page(entries, 1, provisional_total_importance=Decimal(400))

		# Assert:
		self._assert_importance_percentages(
			{ADDRESS1: Decimal('0.25'), ADDRESS2: Decimal('0.75')}, self._fetch_snapshot_importance_rows(database, 'run-1'))

	def test_finalize_account_refresh_keeps_snapshot_rows_when_provisional_total_matches(self):
		# Arrange:
		database = self._create_database()
		snapshot_at = datetime.datetime(2026, 1, 1)
		self._begin_account_refresh_with_page(database, 'run-1', snapshot_at, {ADDRESS1: 100, ADDRESS2: 300}, Decimal(400))
		before = self._fetch_snapshot_importance_rows(database, 'run-1')

		# Act:
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, snapshot_at)

		# Assert:
		after = self._fetch_snapshot_importance_rows(database, 'run-1')
		self.assertEqual(before, after)
		self._assert_importance_percentages({ADDRESS1: Decimal('0.25'), ADDRESS2: Decimal('0.75')}, after)

	def test_finalize_account_refresh_updates_snapshot_rows_when_provisional_total_differs(self):
		# Arrange:
		database = self._create_database()
		snapshot_at = datetime.datetime(2026, 1, 1)
		self._begin_account_refresh_with_page(database, 'run-1', snapshot_at, {ADDRESS1: 100, ADDRESS2: 300}, Decimal(0))
		before = self._fetch_snapshot_importance_rows(database, 'run-1')

		# Act:
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, snapshot_at)

		# Assert:
		after = self._fetch_snapshot_importance_rows(database, 'run-1')
		self._assert_importance_percentages({ADDRESS1: Decimal(0), ADDRESS2: Decimal(0)}, before)
		self._assert_importance_percentages({ADDRESS1: Decimal('0.25'), ADDRESS2: Decimal('0.75')}, after)
		for before_row, after_row in zip(before, after):
			self.assertNotEqual(before_row[2], after_row[2])

	def _arrange_current_account_importance_refresh(self, database, second_started_at, second_importances):
		first_started_at = datetime.datetime(2026, 1, 1)
		self._begin_account_refresh_with_page(database, 'run-1', first_started_at, {ADDRESS1: 100, ADDRESS2: 300})
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, first_started_at)
		self._begin_account_refresh_with_page(database, 'run-2', second_started_at, second_importances, Decimal(400))

	def test_finalize_account_refresh_keeps_current_account_rows_when_percentage_matches(self):
		# Arrange:
		database = self._create_database()
		snapshot_at = datetime.datetime(2026, 1, 2)
		self._arrange_current_account_importance_refresh(database, snapshot_at, {ADDRESS1: 100, ADDRESS2: 300})
		before = self._fetch_current_importance_rows(database)

		# Act:
		database.finalize_account_refresh('run-2', NATIVE_MOSAIC_ID, 10, snapshot_at)

		# Assert:
		after = self._fetch_current_importance_rows(database)
		self.assertEqual(before, after)
		self._assert_importance_percentages({ADDRESS1: Decimal('0.25'), ADDRESS2: Decimal('0.75')}, after)

	def test_finalize_account_refresh_updates_current_account_rows_when_percentage_differs(self):
		# Arrange:
		database = self._create_database()
		snapshot_at = datetime.datetime(2026, 1, 2)
		self._arrange_current_account_importance_refresh(database, snapshot_at, {ADDRESS1: 300, ADDRESS2: 300})
		before = self._fetch_current_importance_rows(database)

		# Act:
		database.finalize_account_refresh('run-2', NATIVE_MOSAIC_ID, 10, snapshot_at)

		# Assert:
		after = self._fetch_current_importance_rows(database)
		self._assert_importance_percentages({ADDRESS1: Decimal('0.25'), ADDRESS2: Decimal('0.75')}, before)
		self._assert_importance_percentages({ADDRESS1: Decimal('0.5'), ADDRESS2: Decimal('0.5')}, after)
		for before_row, after_row in zip(before, after):
			self.assertNotEqual(before_row[2], after_row[2])

	@staticmethod
	def _seed_account_refresh_snapshot_for_ranks(database):
		account_row1, mosaic_rows1 = _create_account_row(
			ADDRESS1, importance='200', mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': '300'}])
		account_row2, mosaic_rows2 = _create_account_row(
			ADDRESS2, importance='100', mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': '100'}])
		account_row3, mosaic_rows3 = _create_account_row(
			ADDRESS3, importance='300', mosaics=[{'id': NATIVE_MOSAIC_ID, 'amount': '200'}])
		for account_row, mosaic_rows in ((account_row1, mosaic_rows1), (account_row2, mosaic_rows2), (account_row3, mosaic_rows3)):
			database.upsert_account_current_state(account_row, mosaic_rows)
		snapshot_at = datetime.datetime(2026, 1, 1)
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 2,
			'account_row': account_row1, 'mosaic_rows': mosaic_rows1, 'snapshot_height': 10, 'snapshot_at': snapshot_at
		})
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 0,
			'account_row': account_row2, 'mosaic_rows': mosaic_rows2, 'snapshot_height': 10, 'snapshot_at': snapshot_at
		})
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 1,
			'account_row': account_row3, 'mosaic_rows': mosaic_rows3, 'snapshot_height': 10, 'snapshot_at': snapshot_at
		})

	@staticmethod
	def _fetch_rank_addresses(database, rank_scope):
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT rank, address
			FROM symbol_account_list_ranks
			WHERE refresh_run_id = 'run-1' AND rank_scope = %s
			ORDER BY rank
			''',
			(rank_scope,))

		return [(rank, bytes(address)) for rank, address in cursor.fetchall()]

	def test_finalize_account_refresh_orders_id_scope_by_account_search_order(self):
		# Arrange:
		database = self._create_database()
		self._seed_account_refresh_snapshot_for_ranks(database)

		# Act:
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 1))

		# Assert:
		self.assertEqual([
			(0, bytes.fromhex(ADDRESS2)),
			(1, bytes.fromhex(ADDRESS3)),
			(2, bytes.fromhex(ADDRESS1))
		], self._fetch_rank_addresses(database, 'ID'))

	def test_finalize_account_refresh_orders_importance_scope_by_importance_percentage(self):
		# Arrange:
		database = self._create_database()
		self._seed_account_refresh_snapshot_for_ranks(database)

		# Act:
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 1))

		# Assert:
		self.assertEqual([
			(0, bytes.fromhex(ADDRESS3)),
			(1, bytes.fromhex(ADDRESS1)),
			(2, bytes.fromhex(ADDRESS2))
		], self._fetch_rank_addresses(database, 'IMPORTANCE'))

	def test_finalize_account_refresh_orders_native_balance_scope_by_amount(self):
		# Arrange:
		database = self._create_database()
		self._seed_account_refresh_snapshot_for_ranks(database)

		# Act:
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 1))

		# Assert:
		self.assertEqual([
			(0, bytes.fromhex(ADDRESS1)),
			(1, bytes.fromhex(ADDRESS3)),
			(2, bytes.fromhex(ADDRESS2))
		], self._fetch_rank_addresses(database, f'BALANCE:{NATIVE_MOSAIC_ID}'))

	def test_finalize_account_refresh_rolls_back_all_changes_when_completed_height_is_invalid(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row(importance='100')
		# 0.123 and 0.456 are rollback sentinels: a successful finalize would recompute
		# importance / total_importance, which is 100 / 100 = 1 in this fixture.
		account_row['importance_percentage'] = Decimal('0.456')
		database.upsert_account_current_state(account_row, mosaic_rows)
		account_row['importance_percentage'] = Decimal('0.123')
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 0,
			'account_row': account_row, 'mosaic_rows': mosaic_rows, 'snapshot_height': 10,
			'snapshot_at': datetime.datetime(2026, 1, 1)
		})
		account_row['importance_percentage'] = Decimal('0.456')
		database.upsert_account_current_state(account_row, mosaic_rows)
		seed_account_refresh_state(database, {
			'status': 'healthy',
			'last_successful_run_id': 'previous-run',
			'valid_run_id': 'previous-run', 'height_ready_run_id': 'previous-run',
			'last_completed_at': datetime.datetime(2025, 12, 31), 'last_completed_height': 9
		})
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			INSERT INTO symbol_account_list_ranks (
				refresh_run_id, rank_scope, rank, address, sort_value_numeric, mosaic_id
			) VALUES ('run-1', 'ID', 0, %s, NULL, NULL)
			''',
			(bytes.fromhex(ADDRESS1),))
		database.connection.commit()

		# Act:
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		with self.assertRaises(PsycopgError):
			database.finalize_account_refresh(
				'run-1', NATIVE_MOSAIC_ID, 'invalid-height', datetime.datetime(2026, 1, 1))

		# Assert:
		cursor.execute(
			'SELECT importance_percentage FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s',
			('run-1',))
		self.assertEqual((Decimal('0.123'),), cursor.fetchone())
		cursor.execute(
			'SELECT rank_scope, rank, address FROM symbol_account_list_ranks WHERE refresh_run_id = %s',
			('run-1',))
		self.assertEqual([('ID', 0, bytes.fromhex(ADDRESS1))], [
			(rank_scope, rank, bytes(address))
			for rank_scope, rank, address in cursor.fetchall()])
		cursor.execute('SELECT importance_percentage FROM symbol_accounts WHERE address = %s', (bytes.fromhex(ADDRESS1),))
		self.assertEqual((Decimal('0.456'),), cursor.fetchone())
		state = database.get_account_refresh_state()
		self.assertEqual('refreshing', state['status'])
		self.assertEqual('previous-run', state['last_successful_run_id'])
		self.assertEqual(('previous-run', 'previous-run'), (state['valid_run_id'], state['height_ready_run_id']))
		self.assertEqual(datetime.datetime(2025, 12, 31), state['last_completed_at'])
		self.assertEqual(9, state['last_completed_height'])
		self.assertIsNone(state['previous_successful_run_id'])
		self.assertEqual('run-1', state['running_run_id'])
		self.assertFalse(state['is_retention_ready'])

	def test_refresh_failure_preserves_valid_publication_and_completion_time(self):
		# Arrange: the two stages must retain the same published generation and completion time.
		database = self._create_database()
		completed_at = datetime.datetime(2026, 1, 1)
		started_at = datetime.datetime(2026, 1, 2)
		publication = {
			'last_successful_run_id': 'published', 'valid_run_id': 'published',
			'height_ready_run_id': 'published', 'last_completed_at': completed_at,
			'previous_successful_run_id': 'previous', 'is_retention_ready': True, 'last_completed_height': 10
		}
		seed_account_refresh_state(database, {**publication, 'last_scanned_page': 4})

		# Act: start the refresh.
		database.begin_account_refresh('failed', started_at)

		# Assert: starting does not modify the publication.
		expected = _expected_account_refresh_state(
			**publication, running_run_id='failed', status='refreshing', last_started_at=started_at)
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

		# Act: fail the refresh.
		database.mark_account_refresh_failed('failed', 'failure')

		# Assert: failure does not extend or invalidate the publication.
		expected = _expected_account_refresh_state(
			**publication, status='unhealthy', last_started_at=started_at, last_error='failure')
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

	def test_rollback_invalidation_survives_failure_and_abandoned_refresh_recovery(self):
		# Arrange: verify every transition so a later operation cannot conceal a transient restoration.
		database = self._create_database()
		completed_at = datetime.datetime(2026, 1, 1)
		failed_started_at = datetime.datetime(2026, 1, 2)
		abandoned_started_at = datetime.datetime(2026, 1, 3)
		publication = {
			'last_successful_run_id': 'published', 'previous_successful_run_id': 'previous', 'is_retention_ready': True,
			'height_ready_run_id': 'published', 'last_completed_at': completed_at, 'last_completed_height': 10
		}
		seed_account_refresh_state(database, {**publication, 'valid_run_id': 'published', 'last_scanned_page': 4})

		# Act: invalidate the published generation.
		database.delete_blocks_from_height(10)

		# Assert: the publication is retained but invalid.
		expected = _expected_account_refresh_state(**publication, status='stale', last_scanned_page=4)
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

		# Act: start a refresh.
		database.begin_account_refresh('failed', failed_started_at)

		# Assert: starting does not restore validity.
		expected = _expected_account_refresh_state(
			**publication, running_run_id='failed', status='refreshing', last_started_at=failed_started_at)
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

		# Act: fail that refresh.
		database.mark_account_refresh_failed('failed', 'failure')

		# Assert: failure does not restore validity.
		expected = _expected_account_refresh_state(
			**publication, status='unhealthy', last_started_at=failed_started_at, last_error='failure')
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

		# Act: start another refresh that will be abandoned.
		database.begin_account_refresh('abandoned', abandoned_started_at)

		# Assert: the second start also retains invalidity.
		expected = _expected_account_refresh_state(
			**publication, running_run_id='abandoned', status='refreshing', last_started_at=abandoned_started_at)
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

		# Act: recover the abandoned refresh.
		database.recover_abandoned_account_refresh()

		# Assert: recovery clears the owner without restoring validity.
		expected = _expected_account_refresh_state(
			**publication, status='unhealthy', last_started_at=abandoned_started_at, last_error='Account refresh was interrupted')
		state = database.get_account_refresh_state()
		self.assertEqual(expected, state)

	def test_rollback_invalidates_publication_even_if_status_is_already_stale(self):
		# Arrange:
		database = self._create_database()
		seed_account_refresh_state(database, {
			'last_successful_run_id': 'published', 'valid_run_id': 'published',
			'last_completed_height': 10, 'status': 'stale'
		})

		# Act:
		database.delete_blocks_from_height(10)

		# Assert:
		self.assertIsNone(database.get_account_refresh_state()['valid_run_id'])

	def test_repair_rollback_marks_account_refresh_state_stale_when_completed_height_is_rollbacked(self):
		# Arrange:
		database = self._create_database()
		seed_account_refresh_state(database, {
			'status': 'healthy',
			'last_successful_run_id': 'run-1',
			'valid_run_id': 'run-1', 'height_ready_run_id': 'run-1',
			'last_completed_height': 10
		})

		# Act:
		database.repair_rollback_from_height(
			10, _create_sync_state(status='repairing', last_synced_height=9), RollbackRefreshEntries())

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual(('stale', None, 'run-1'), (state['status'], state['valid_run_id'], state['height_ready_run_id']))

	def test_repair_rollback_invalidates_publication_when_fork_is_before_completed_height(self):
		# Arrange: the fork intersects the published snapshot below its completion height.
		database = self._create_database()
		completed_at = datetime.datetime(2026, 1, 1)
		seed_account_refresh_state(database, {
			'status': 'healthy', 'last_successful_run_id': 'run-1', 'last_completed_height': 10,
			'valid_run_id': 'run-1', 'height_ready_run_id': 'run-1', 'last_completed_at': completed_at
		})

		# Act:
		database.repair_rollback_from_height(
			9, _create_sync_state(status='repairing', last_synced_height=8), RollbackRefreshEntries())

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual(('stale', 'run-1', None, 'run-1', completed_at), (
			state['status'], state['last_successful_run_id'], state['valid_run_id'],
			state['height_ready_run_id'], state['last_completed_at']))

	def test_repair_rollback_leaves_account_refresh_state_when_completed_height_is_before_rollback(self):
		# Arrange: the fork starts above the published snapshot.
		database = self._create_database()
		completed_at = datetime.datetime(2026, 1, 1)
		seed_account_refresh_state(database, {
			'status': 'healthy', 'last_successful_run_id': 'run-1', 'last_completed_height': 9,
			'valid_run_id': 'run-1', 'height_ready_run_id': 'run-1', 'last_completed_at': completed_at
		})

		# Act:
		database.repair_rollback_from_height(
			10, _create_sync_state(status='repairing', last_synced_height=9), RollbackRefreshEntries())

		# Assert:
		state = database.get_account_refresh_state()
		self.assertEqual(('healthy', 'run-1', 'run-1', 'run-1', completed_at), (
			state['status'], state['last_successful_run_id'], state['valid_run_id'],
			state['height_ready_run_id'], state['last_completed_at']))

	def test_repair_rollback_from_height_rolls_back_when_sync_state_table_is_missing(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(9), _create_block(10)])
		seed_account_refresh_state(database, {
			'status': 'healthy',
			'last_successful_run_id': 'run-1',
			'last_completed_height': 10
		})
		updated_row = _create_namespace_row(
			alias_mosaic_id='mosaic-original',
			raw_payload={'namespace': {'state': 'original'}},
			observed_height=10)
		deleted_row = _create_namespace_row(
			'B95F1F8A96159516',
			'gone',
			10,
			alias_mosaic_id='mosaic-gone',
			raw_payload={'namespace': {'state': 'gone'}})
		database.upsert_namespace(updated_row, _create_alias_name_rows(updated_row))
		database.upsert_namespace(deleted_row, _create_alias_name_rows(deleted_row))
		database.upsert_mosaic(create_expected_mosaic_row(
			create_mosaic_item(mosaic_id='mosaic-original'),
			10))
		database.upsert_mosaic(create_expected_mosaic_row(
			create_mosaic_item(mosaic_id='mosaic-gone'),
			10))
		original_namespace_state = fetch_namespace_state(database.connection)
		original_mosaic_state = fetch_mosaic_state(database)
		original_block_state = fetch_full_block_state(database)
		original_refresh_state = database.get_account_refresh_state()
		refreshed_row = _create_namespace_row(
			alias_mosaic_id='mosaic-refreshed',
			raw_payload={'namespace': {'state': 'new'}},
			observed_height=9)
		refreshed_mosaic_row = create_expected_mosaic_row(
			create_mosaic_item(mosaic_id='mosaic-original', supply='99'),
			9)
		cursor = database.connection.cursor()
		cursor.execute('DROP TABLE symbol_sync_state')
		database.connection.commit()

		# Act:
		with self.assertRaises(PsycopgError):
			database.repair_rollback_from_height(10, _create_sync_state(status='repairing', last_synced_height=9), RollbackRefreshEntries([
				{'row': refreshed_row, 'alias_rows': _create_alias_name_rows(refreshed_row)},
				{'namespace_id': deleted_row['namespace_id']}
			], [
				{'row': refreshed_mosaic_row},
				{'mosaic_id': 'mosaic-gone'}
			], []))

		# Assert:
		self.assertEqual(original_block_state, fetch_full_block_state(database))
		self.assertEqual(original_refresh_state, database.get_account_refresh_state())
		self.assertEqual(original_namespace_state, fetch_namespace_state(database.connection))
		self.assertEqual(original_mosaic_state, fetch_mosaic_state(database))

	def test_repair_rollback_preserves_current_state_and_account_refresh_rows_without_refresh_entries(self):
		# Arrange:
		database = self._create_database()
		account_row, mosaic_rows = _create_account_row()
		database.upsert_account_current_state(account_row, mosaic_rows)
		database.upsert_multisig(bytes.fromhex(ADDRESS1), {
			'address': bytes.fromhex(ADDRESS1),
			'min_approval': 1,
			'min_removal': 1,
			'cosignatory_addresses': [],
			'multisig_addresses': [],
			'updated_at_height': 10
		})
		_insert_account_refresh_snapshot_rows(database, {
			'refresh_run_id': 'run-1', 'account_search_order': 0,
			'account_row': account_row, 'mosaic_rows': mosaic_rows, 'snapshot_height': 10,
			'snapshot_at': datetime.datetime(2026, 1, 1)
		})
		database.begin_account_refresh('run-1', datetime.datetime(2026, 1, 1))
		database.finalize_account_refresh('run-1', NATIVE_MOSAIC_ID, 10, datetime.datetime(2026, 1, 1))

		# Act:
		database.repair_rollback_from_height(
			10, _create_sync_state(status='repairing', last_synced_height=9), RollbackRefreshEntries())

		# Assert:
		expected_address = bytes.fromhex(ADDRESS1)
		expected_mosaic_row = mosaic_rows[0]
		cursor = database.connection.cursor()
		cursor.execute('SELECT address FROM symbol_accounts')
		account_results = cursor.fetchall()
		cursor.execute('SELECT address, mosaic_id, amount FROM symbol_account_mosaics')
		mosaic_results = cursor.fetchall()
		cursor.execute('SELECT address, min_approval, min_removal FROM symbol_multisig')
		multisig_results = cursor.fetchall()
		cursor.execute('SELECT refresh_run_id, address, account_search_order FROM symbol_account_refresh_accounts')
		refresh_account_results = cursor.fetchall()
		cursor.execute('SELECT refresh_run_id, address, mosaic_id, amount FROM symbol_account_refresh_mosaics')
		refresh_mosaic_results = cursor.fetchall()

		# Rollback preserves account-family rows until node-backed refresh entries replace affected addresses.
		self.assertEqual([(expected_address,)], [(bytes(address),) for address, in account_results])
		self.assertEqual([
			(expected_address, expected_mosaic_row['mosaic_id'], expected_mosaic_row['amount'])
		], [(bytes(address), mosaic_id, amount) for address, mosaic_id, amount in mosaic_results])
		self.assertEqual([(expected_address, 1, 1)], [
			(bytes(address), min_approval, min_removal)
			for address, min_approval, min_removal in multisig_results])
		self.assertEqual(
			[('run-1', expected_address, 0)],
			[(run_id, bytes(address), account_search_order)
				for run_id, address, account_search_order in refresh_account_results])
		self.assertEqual(
			[('run-1', expected_address, expected_mosaic_row['mosaic_id'], expected_mosaic_row['amount'])],
			[(run_id, bytes(address), mosaic_id, amount) for run_id, address, mosaic_id, amount in refresh_mosaic_results])
		self.assertEqual([(0, expected_address)], self._fetch_rank_addresses(database, 'ID'))
		self.assertEqual([(0, expected_address)], self._fetch_rank_addresses(database, 'IMPORTANCE'))
		self.assertEqual([(0, expected_address)], self._fetch_rank_addresses(database, f'BALANCE:{NATIVE_MOSAIC_ID}'))

	def test_rejects_invalid_block_type(self):
		# Arrange:
		database = self._create_database()

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_blocks([_create_block(1, block_type='invalid')])

	def test_can_get_block_hash(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])

		# Act:
		block_hash = database.get_block_hash(2)

		# Assert:
		self.assertEqual(b'hash 2', bytes(block_hash))

	def test_can_get_block_hashes(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([
			_create_block(1),
			_create_block(2),
			_create_block(3)
		])

		# Act:
		block_hashes = database.get_block_hashes(1, 2)

		# Assert:
		self.assertEqual([
			(1, b'hash 1'),
			(2, b'hash 2')
		], [
			(height, bytes(hash_value))
			for height, hash_value in block_hashes
		])

	def test_can_upsert_importance_block_fields(self):
		# Arrange:
		database = self._create_database()

		# Act:
		database.upsert_blocks([_create_block(
			7,
			voting_eligible_accounts_count=4,
			harvesting_eligible_accounts_count=17,
			total_voting_balance=19000235663367,
			previous_importance_block_hash=bytes.fromhex('86' * 32)
		)])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT
				voting_eligible_accounts_count,
				harvesting_eligible_accounts_count,
				total_voting_balance,
				previous_importance_block_hash,
				block_type
			FROM symbol_blocks
			WHERE height = 7
			'''
		)
		result = cursor.fetchone()

		self.assertEqual(4, result[0])
		self.assertEqual(17, result[1])
		self.assertEqual(19000235663367, result[2])
		self.assertEqual(bytes.fromhex('86' * 32), bytes(result[3]))
		self.assertEqual('nemesis', result[4])

	def test_can_upsert_block_when_total_fee_exceeds_int4(self):
		# Arrange:
		database = self._create_database()
		large_total_fee = 13199992608

		# Act:
		database.upsert_blocks([_create_block(
			6224,
			timestamp=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
			total_fee=large_total_fee
		)])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT total_fee
			FROM symbol_blocks
			WHERE height = 6224
			'''
		)
		result = cursor.fetchone()

		self.assertEqual((large_total_fee,), result)

	def test_can_update_existing_block(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])

		# Act:
		database.upsert_blocks([_create_block(1, block_hash=b'updated hash')])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT COUNT(*), encode(hash, 'escape'), total_fee, raw_payload
			FROM symbol_blocks
			WHERE height = 1
			GROUP BY hash, total_fee, raw_payload
			'''
		)
		result = cursor.fetchone()

		self.assertEqual(1, result[0])
		self.assertEqual('updated hash', result[1])
		self.assertEqual(100, result[2])
		self.assertEqual({'height': 1}, result[3])

	@staticmethod
	def _fetch_block_reward_and_version(database, height):
		with database.connection.cursor() as cursor:
			cursor.execute('SELECT block_reward, xmin::text FROM symbol_blocks WHERE height = %s', (height,))
			return cursor.fetchone()

	def _assert_upsert_blocks_stores_block_reward(self, block, expected_reward):
		# Arrange:
		database = self._create_database()

		# Act:
		database.upsert_blocks([block])

		# Assert:
		block_reward, _ = self._fetch_block_reward_and_version(database, block['height'])
		self.assertEqual(expected_reward, block_reward)

	def test_upsert_blocks_stores_supplied_block_reward(self):
		self._assert_upsert_blocks_stores_block_reward(_create_block(1, block_reward=75), 75)

	def test_upsert_blocks_stores_null_block_reward_when_not_supplied(self):
		self._assert_upsert_blocks_stores_block_reward(_create_block(1), None)

	def test_upsert_blocks_replaces_block_reward_on_conflict(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1, block_reward=75)])

		# Act:
		database.upsert_blocks([_create_block(1, block_reward=50)])

		# Assert:
		block_reward, _ = self._fetch_block_reward_and_version(database, 1)
		self.assertEqual(50, block_reward)

	def test_rejects_duplicate_block_hash_for_different_heights(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1, block_hash=b'same hash')])

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_blocks([_create_block(2, block_hash=b'same hash')])

	def test_upsert_blocks_rolls_back_constraint_failure_and_keeps_connection_usable(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		invalid_block = {**_create_block(3), 'hash': None}

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_blocks([_create_block(2), invalid_block])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT height FROM symbol_blocks ORDER BY height')
		self.assertEqual([(1,)], cursor.fetchall())

		# Act:
		database.upsert_blocks([_create_block(2)])

		# Assert:
		cursor.execute('SELECT height FROM symbol_blocks ORDER BY height')
		self.assertEqual([(1,), (2,)], cursor.fetchall())

	def test_rejects_receipt_without_existing_block(self):
		# Arrange:
		database = self._create_database()

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_receipts_for_height(7, [_create_receipt(7)], 100)

	def test_rejects_invalid_receipt_type(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_receipts_for_height(1, [_create_receipt(1, receipt_type='invalid')], 100)

	def test_rejects_invalid_receipt_group(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_receipts_for_height(1, [_create_receipt(1, receipt_group='invalid')], 100)

	def test_upsert_receipts_for_height_rolls_back_constraint_failure_and_keeps_connection_usable(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		database.upsert_receipts_for_height(1, [_create_receipt(1, amount=50)], 50)

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_receipts_for_height(
				1,
				[_create_receipt(1, amount=75), _create_receipt(1, receipt_group='invalid')],
				75)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT amount FROM symbol_receipts')
		self.assertEqual([(50,)], cursor.fetchall())
		cursor.execute('SELECT block_reward FROM symbol_blocks WHERE height = 1')
		self.assertEqual((50,), cursor.fetchone())

		# Act:
		database.upsert_receipts_for_height(1, [_create_receipt(1, amount=75)], 75)

		# Assert:
		cursor.execute('SELECT amount FROM symbol_receipts')
		self.assertEqual([(75,)], cursor.fetchall())
		cursor.execute('SELECT block_reward FROM symbol_blocks WHERE height = 1')
		self.assertEqual((75,), cursor.fetchone())

	def test_upsert_receipts_for_height_replaces_rows_and_updates_block_reward(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_receipts_for_height(1, [
			_create_receipt(1, amount=50),
			_create_receipt(1, receipt_type='mosaicExpired', receipt_group='artifactExpiry', mosaic_id=None, amount=0)
		], 50)

		# Act:
		database.upsert_receipts_for_height(1, [
			_create_receipt(1, amount=75, raw_payload={'type': ReceiptType.INFLATION.value, 'amount': '75'})
		], 75)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT height, receipt_type, receipt_group, source_primary_id, source_secondary_id, mosaic_id, amount, raw_payload
			FROM symbol_receipts
			ORDER BY id
			'''
		)
		receipts = cursor.fetchall()
		cursor.execute('SELECT block_reward FROM symbol_blocks WHERE height = 1')
		block_reward = cursor.fetchone()[0]

		self.assertEqual([
			(1, 'inflation', 'inflation', 0, 0, '72C0212E67A08BCE', 75, {'type': ReceiptType.INFLATION.value, 'amount': '75'})
		], receipts)
		self.assertEqual(75, block_reward)

	def test_upsert_receipts_for_height_stores_empty_height_with_zero_reward(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])

		# Act:
		database.upsert_receipts_for_height(1, [], 0)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT COUNT(*) FROM symbol_receipts')
		receipt_count = cursor.fetchone()[0]
		cursor.execute('SELECT block_reward FROM symbol_blocks WHERE height = 1')
		block_reward = cursor.fetchone()[0]

		self.assertEqual(0, receipt_count)
		self.assertEqual(0, block_reward)

	def test_upsert_receipts_for_height_keeps_block_row_when_reward_matches(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1, block_reward=50)])
		_, original_version = self._fetch_block_reward_and_version(database, 1)

		# Act:
		database.upsert_receipts_for_height(1, [_create_receipt(1, amount=50)], 50)

		# Assert:
		self.assertEqual((50, original_version), self._fetch_block_reward_and_version(database, 1))

	def test_upsert_receipts_for_height_updates_block_row_when_reward_differs(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1, block_reward=50)])
		_, original_version = self._fetch_block_reward_and_version(database, 1)

		# Act:
		database.upsert_receipts_for_height(1, [_create_receipt(1, amount=75)], 75)

		# Assert:
		block_reward, row_version = self._fetch_block_reward_and_version(database, 1)
		self.assertEqual(75, block_reward)
		self.assertNotEqual(original_version, row_version)

	def test_can_delete_blocks_from_height(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([
			_create_block(1),
			_create_block(2),
			_create_block(3)
		])
		database.upsert_receipts_for_height(2, [_create_receipt(2)], 100)
		database.upsert_receipts_for_height(3, [_create_receipt(3)], 100)

		# Act:
		database.delete_blocks_from_height(2)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT height FROM symbol_blocks ORDER BY height')
		block_results = cursor.fetchall()
		cursor.execute('SELECT height FROM symbol_receipts ORDER BY height')
		receipt_results = cursor.fetchall()

		self.assertEqual([(1,)], block_results)
		self.assertEqual([], receipt_results)

	def test_upsert_transactions_for_height_computes_effective_fee(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		database.upsert_blocks([_create_block(2, fee_multiplier=2)])

		# Act:
		database.upsert_transactions_for_height(2, [
			create_transaction_entry(2, 'top-level', max_fee=100, size=3),
			create_transaction_entry(2, 'embedded', is_embedded=True)
		])

		# Assert:
		cursor.execute(
			'''
			SELECT encode(hash, 'escape'), effective_fee
			FROM symbol_transactions
			ORDER BY id
			'''
		)
		results = cursor.fetchall()

		self.assertEqual([
			('hash-top-level', 6),
			(None, None)
		], results)

	def test_upsert_transactions_for_height_stores_effective_fee_when_product_exceeds_integer_range(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(2, fee_multiplier=45221)])

		# These values reproduce the Symbol testnet transaction that exceeded PostgreSQL's 32-bit integer range.
		transaction = create_transaction_entry(2, 'overflow', max_fee=5000000000, size=110568)

		# Act:
		database.upsert_transactions_for_height(2, [transaction])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT hash, is_embedded, height, type, max_fee, size, effective_fee, body
			FROM symbol_transactions
			WHERE height = 2
			''')
		result = cursor.fetchone()
		result = (bytes(result[0]), *result[1:])
		self.assertEqual([(
			b'hash-overflow',
			False,
			2,
			TransactionType.TRANSFER.value,
			5000000000,
			110568,
			4999995528,
			{'height': 2, 'key': 'overflow'}
		)], [result])

	def test_upsert_transactions_for_height_uses_max_fee_when_product_is_higher(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(2, fee_multiplier=45221)])

		# The product exceeds PostgreSQL's 32-bit integer range, while max_fee is the expected cap.
		transaction = create_transaction_entry(2, 'capped', max_fee=4000000000, size=110568)

		# Act:
		database.upsert_transactions_for_height(2, [transaction])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT max_fee, size, effective_fee
			FROM symbol_transactions
			WHERE height = 2
			''')
		self.assertEqual([(4000000000, 110568, 4000000000)], cursor.fetchall())

	def test_upsert_transactions_for_height_replaces_parent_and_child_rows(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1,
			'old',
			mosaic_rows=[{
				'mosaic_id': '1111111111111111',
				'amount': 10,
				'role': 'transfer',
				'position': 0
			}],
			address_rows=[{
				'address': b'old address',
				'role': 'signer'
			}]
		)])

		# Act:
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1,
			'new',
			mosaic_rows=[{
				'mosaic_id': '2222222222222222',
				'amount': 20,
				'role': 'definition',
				'position': 0
			}],
			address_rows=[{
				'address': b'new address',
				'role': 'recipient'
			}]
		)])

		# Assert:
		cursor.execute('SELECT encode(hash, \'escape\') FROM symbol_transactions')
		transaction_results = cursor.fetchall()
		cursor.execute('SELECT mosaic_id, amount, role FROM symbol_transaction_mosaics ORDER BY mosaic_id')
		mosaic_results = cursor.fetchall()
		cursor.execute('SELECT encode(address, \'escape\'), role FROM symbol_transaction_addresses ORDER BY role')
		address_results = cursor.fetchall()

		self.assertEqual([('hash-new',)], transaction_results)
		self.assertEqual([('2222222222222222', 20, 'definition')], mosaic_results)
		self.assertEqual([('new address', 'recipient')], address_results)

	def test_upsert_transactions_for_height_clears_existing_rows_when_replaced_with_empty_list(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		database.upsert_blocks([_create_block(1)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1,
			'stale',
			mosaic_rows=[{'mosaic_id': '1111111111111111', 'amount': 10, 'role': 'transfer', 'position': 0}],
			address_rows=[{'address': b'stale address', 'role': 'signer'}]
		)])

		# Act:
		database.upsert_transactions_for_height(1, [])

		# Assert:
		cursor.execute('SELECT COUNT(*) FROM symbol_transactions')
		transaction_count = cursor.fetchone()[0]
		cursor.execute('SELECT COUNT(*) FROM symbol_transaction_mosaics')
		mosaic_count = cursor.fetchone()[0]
		cursor.execute('SELECT COUNT(*) FROM symbol_transaction_addresses')
		address_count = cursor.fetchone()[0]

		self.assertEqual(0, transaction_count)
		self.assertEqual(0, mosaic_count)
		self.assertEqual(0, address_count)

	def test_upsert_transactions_for_height_assigns_list_sequence_to_top_level_rows(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		database.upsert_blocks([_create_block(1), _create_block(2)])

		# Act:
		database.upsert_transactions_for_height(1, [
			create_transaction_entry(1, 'first'),
			create_transaction_entry(1, 'embedded', is_embedded=True),
			create_transaction_entry(1, 'second')
		])
		database.upsert_transactions_for_height(2, [
			create_transaction_entry(2, 'third')
		])

		# Assert:
		cursor.execute(
			'''
			SELECT encode(COALESCE(hash, aggregate_hash), 'escape'), list_sequence
			FROM symbol_transactions
			ORDER BY id
			'''
		)
		results = cursor.fetchall()

		self.assertEqual('hash-first', results[0][0])
		self.assertEqual('aggregate-hash-embedded', results[1][0])
		self.assertEqual('hash-second', results[2][0])
		self.assertEqual('hash-third', results[3][0])
		self.assertIsNone(results[1][1])
		self.assertLess(results[0][1], results[2][1])
		self.assertLess(results[2][1], results[3][1])

	def test_upsert_transactions_for_height_rejects_missing_block_height(self):
		# Arrange:
		database = self._create_database()

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_transactions_for_height(7, [create_transaction_entry(7)])

	def test_upsert_transactions_for_height_rejects_duplicate_hash(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_transactions_for_height(1, [
				create_transaction_entry(1, 'duplicate'),
				create_transaction_entry(1, 'duplicate')
			])

	def test_upsert_transactions_for_height_rolls_back_constraint_failure_and_keeps_connection_usable(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(1, 'original')])

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_transactions_for_height(1, [
				create_transaction_entry(1, 'replacement'),
				create_transaction_entry(1, 'replacement')
			])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT encode(hash, \'escape\') FROM symbol_transactions')
		self.assertEqual([('hash-original',)], cursor.fetchall())

		# Act:
		database.upsert_transactions_for_height(1, [create_transaction_entry(1, 'replacement')])

		# Assert:
		cursor.execute('SELECT encode(hash, \'escape\') FROM symbol_transactions')
		self.assertEqual([('hash-replacement',)], cursor.fetchall())

	def test_upsert_transactions_for_height_rejects_duplicate_embedded_position(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])

		# Act + Assert:
		with self.assertRaises(PsycopgError):
			database.upsert_transactions_for_height(1, [
				create_transaction_entry(1, 'duplicate', is_embedded=True),
				create_transaction_entry(1, 'duplicate', is_embedded=True)
			])

	def test_upsert_transactions_for_height_persists_body_and_raw_payload(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		database.upsert_blocks([_create_block(1)])

		# Act:
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1,
			body={'field': 'value'},
			raw_payload={'meta': {'height': '1'}}
		)])

		# Assert:
		cursor.execute('SELECT body, raw_payload FROM symbol_transactions')
		result = cursor.fetchone()

		self.assertEqual({'field': 'value'}, result[0])
		self.assertEqual({'meta': {'height': '1'}}, result[1])

	def test_delete_blocks_from_height_deletes_transaction_family_rows(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		database.upsert_blocks([_create_block(1), _create_block(2), _create_block(3)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(1, 'kept')])
		database.upsert_transactions_for_height(2, [create_transaction_entry(
			2,
			'deleted',
			mosaic_rows=[{'mosaic_id': '1111111111111111', 'amount': 10, 'role': 'transfer', 'position': 0}],
			address_rows=[{'address': b'deleted address', 'role': 'signer'}]
		)])

		# Act:
		database.delete_blocks_from_height(2)

		# Assert:
		cursor.execute('SELECT encode(hash, \'escape\') FROM symbol_transactions')
		transaction_results = cursor.fetchall()
		cursor.execute('SELECT COUNT(*) FROM symbol_transaction_mosaics')
		mosaic_count = cursor.fetchone()[0]
		cursor.execute('SELECT COUNT(*) FROM symbol_transaction_addresses')
		address_count = cursor.fetchone()[0]
		cursor.execute('SELECT height FROM symbol_blocks ORDER BY height')
		block_results = cursor.fetchall()

		self.assertEqual([('hash-kept',)], transaction_results)
		self.assertEqual(0, mosaic_count)
		self.assertEqual(0, address_count)
		self.assertEqual([(1,)], block_results)

	def test_delete_blocks_from_height_deletes_account_family_rows(self):
		# Arrange:
		database = self._create_database()
		cursor = database.connection.cursor()
		database.upsert_blocks([_create_block(1), _create_block(2), _create_block(3)])
		kept_account_row, kept_mosaic_rows = _create_account_row(ADDRESS1, observed_height=1)
		rollbacked_account_row, rollbacked_mosaic_rows = _create_account_row(RECIPIENT_ADDRESS, observed_height=2)
		after_fork_account_row, after_fork_mosaic_rows = _create_account_row(ADDRESS4, observed_height=3)
		database.upsert_account_current_state(kept_account_row, kept_mosaic_rows)
		database.upsert_account_current_state(rollbacked_account_row, rollbacked_mosaic_rows)
		database.upsert_account_current_state(after_fork_account_row, after_fork_mosaic_rows)
		kept_multisig_row = _create_multisig_row(ADDRESS1, 1)
		rollbacked_multisig_row = _create_multisig_row(RECIPIENT_ADDRESS, 2)
		after_fork_multisig_row = _create_multisig_row(ADDRESS4, 3)
		database.upsert_multisig(kept_multisig_row['address'], kept_multisig_row)
		database.upsert_multisig(rollbacked_multisig_row['address'], rollbacked_multisig_row)
		database.upsert_multisig(after_fork_multisig_row['address'], after_fork_multisig_row)

		# Act:
		database.delete_blocks_from_height(2)

		# Assert:
		cursor.execute('SELECT encode(address, \'hex\'), last_seen_height FROM symbol_accounts ORDER BY address')
		account_results = cursor.fetchall()
		cursor.execute(
			'SELECT encode(address, \'hex\'), mosaic_id, updated_at_height FROM symbol_account_mosaics ORDER BY address, mosaic_id')
		mosaic_results = cursor.fetchall()
		cursor.execute('SELECT encode(address, \'hex\'), updated_at_height FROM symbol_multisig ORDER BY address')
		multisig_results = cursor.fetchall()

		self.assertEqual(sorted([
			(ADDRESS1.lower(), 1), (RECIPIENT_ADDRESS.lower(), 2), (ADDRESS4.lower(), 3)
		]), account_results)
		self.assertEqual(sorted([
			(ADDRESS1.lower(), NATIVE_MOSAIC_ID, 1),
			(RECIPIENT_ADDRESS.lower(), NATIVE_MOSAIC_ID, 2),
			(ADDRESS4.lower(), NATIVE_MOSAIC_ID, 3)
		]), mosaic_results)
		self.assertEqual(sorted([
			(ADDRESS1.lower(), 1), (RECIPIENT_ADDRESS.lower(), 2), (ADDRESS4.lower(), 3)
		]), multisig_results)

	def test_can_repair_rollback_from_height_in_one_transaction(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([
			_create_block(1),
			_create_block(2),
			_create_block(3)
		])
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1,
			'kept',
			mosaic_rows=[{'mosaic_id': '2222222222222222', 'amount': 20, 'role': 'transfer', 'position': 0}],
			address_rows=[{'address': b'kept address', 'role': 'signer'}]
		)])
		database.upsert_transactions_for_height(2, [create_transaction_entry(
			2,
			'rollbacked',
			mosaic_rows=[{'mosaic_id': '1111111111111111', 'amount': 10, 'role': 'transfer', 'position': 0}],
			address_rows=[{'address': b'rollbacked address', 'role': 'signer'}]
		)])
		database.upsert_receipts_for_height(1, [_create_receipt(1)], 100)
		database.upsert_receipts_for_height(2, [_create_receipt(2)], 100)
		database.upsert_receipts_for_height(3, [_create_receipt(3)], 100)
		database.upsert_account_current_state(*_create_account_row(ADDRESS1, observed_height=1))
		database.upsert_account_current_state(*_create_account_row(RECIPIENT_ADDRESS, observed_height=2))
		database.upsert_multisig(bytes.fromhex(ADDRESS1), _create_multisig_row(ADDRESS1, 1))
		database.upsert_multisig(bytes.fromhex(RECIPIENT_ADDRESS), _create_multisig_row(RECIPIENT_ADDRESS, 2))

		# Act:
		database.repair_rollback_from_height(2, _create_sync_state(
			status='repairing',
			last_synced_height=1,
			last_synced_block_hash=b'hash 1'
		), RollbackRefreshEntries())

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT height FROM symbol_blocks ORDER BY height')
		block_results = cursor.fetchall()
		cursor.execute('SELECT height, encode(hash, \'escape\') FROM symbol_transactions ORDER BY height')
		transaction_results = cursor.fetchall()
		cursor.execute('SELECT height, mosaic_id, amount, role FROM symbol_transaction_mosaics ORDER BY height')
		mosaic_results = cursor.fetchall()
		cursor.execute('SELECT height, encode(address, \'escape\'), role FROM symbol_transaction_addresses ORDER BY height')
		address_results = cursor.fetchall()
		cursor.execute('SELECT height FROM symbol_receipts ORDER BY height')
		receipt_results = cursor.fetchall()
		cursor.execute('SELECT height, block_reward FROM symbol_blocks ORDER BY height')
		block_reward_results = cursor.fetchall()
		cursor.execute('SELECT encode(address, \'hex\'), last_seen_height FROM symbol_accounts ORDER BY address')
		account_results = cursor.fetchall()
		cursor.execute(
			'SELECT encode(address, \'hex\'), mosaic_id, updated_at_height FROM symbol_account_mosaics ORDER BY address, mosaic_id')
		account_mosaic_results = cursor.fetchall()
		cursor.execute('SELECT encode(address, \'hex\'), updated_at_height FROM symbol_multisig ORDER BY address')
		multisig_results = cursor.fetchall()
		sync_state = database.get_sync_state()

		self.assertEqual([(1,)], block_results)
		self.assertEqual([(1, 'hash-kept')], transaction_results)
		self.assertEqual([(1, '2222222222222222', 20, 'transfer')], mosaic_results)
		self.assertEqual([(1, 'kept address', 'signer')], address_results)
		self.assertEqual([(1,)], receipt_results)
		self.assertEqual([(1, 100)], block_reward_results)
		self.assertEqual(sorted([
			(ADDRESS1.lower(), 1), (RECIPIENT_ADDRESS.lower(), 2)
		]), account_results)
		self.assertEqual(sorted([
			(ADDRESS1.lower(), NATIVE_MOSAIC_ID, 1),
			(RECIPIENT_ADDRESS.lower(), NATIVE_MOSAIC_ID, 2)
		]), account_mosaic_results)
		self.assertEqual(sorted([
			(ADDRESS1.lower(), 1), (RECIPIENT_ADDRESS.lower(), 2)
		]), multisig_results)
		self.assertEqual('repairing', sync_state['status'])
		self.assertEqual(1, sync_state['last_synced_height'])
		self.assertEqual(
			bytes(b'hash 1'),
			bytes(sync_state['last_synced_block_hash'])
		)

	def test_repair_rollback_from_height_one_is_atomic(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(1, 'kept')])
		database.upsert_sync_state(_create_sync_state(
			status='unhealthy',
			chain_height=1,
			finalized_height=1,
			last_synced_height=1,
			last_synced_block_hash=b'hash 1',
			dirty_state_from_height=1))
		before_blocks = fetch_full_block_state(database)
		before_sync_state = fetch_normalized_sync_state(database)

		mosaic_entry_without_raw_payload = {'row': {}}

		# The height-scoped DELETE runs before _execute_upsert_mosaic() reads the required raw_payload field,
		# so this injected KeyError occurs after the deletion and exercises transaction-wide rollback.
		# Act / Assert:
		with self.assertRaisesRegex(KeyError, 'raw_payload'):
			database.repair_rollback_from_height(
				1,
				_create_sync_state(
					status='repairing',
					chain_height=1,
					finalized_height=1,
					last_synced_height=None,
					last_synced_block_hash=None,
					dirty_state_from_height=1),
				RollbackRefreshEntries(mosaic_entries=[mosaic_entry_without_raw_payload]))

		# Assert:
		self.assertEqual(before_blocks, fetch_full_block_state(database))
		self.assertEqual(before_sync_state, fetch_normalized_sync_state(database))

	def test_repair_rollback_from_height_one_deletes_chain_rows_and_applies_current_state_refresh(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(1, 'orphan')])
		database.upsert_receipts_for_height(1, [_create_receipt(1)], 100)
		orphan_namespace = _create_namespace_row(observed_height=1)
		database.upsert_namespace(orphan_namespace, _create_alias_name_rows(orphan_namespace))
		orphan_mosaic = create_expected_mosaic_row(
			create_mosaic_item(mosaic_id='0000000000000001', supply='10'), 1)
		database.upsert_mosaic(orphan_mosaic)
		metadata_item = create_metadata_item(metadata_type=1, target_id='0000000000000001')
		orphan_metadata = create_expected_metadata_row(
			metadata_item,
			1,
			composite_hash=bytes.fromhex('11' * 32),
			metadata_type='mosaic',
			target_id='0000000000000001',
			value_utf8='orphan')
		database.upsert_metadata(orphan_metadata)
		database.upsert_sync_state(_create_sync_state(dirty_state_from_height=1))
		replacement_namespace = _create_namespace_row(
			full_name='replacement',
			observed_height=0,
			alias_type='none',
			alias_mosaic_id=None)
		replacement_mosaic = create_expected_mosaic_row(
			create_mosaic_item(mosaic_id='0000000000000001', supply='20'), 0)
		replacement_metadata_item = create_metadata_item(
			metadata_type=1,
			target_id='0000000000000001',
			value='776F726C64')
		replacement_metadata = create_expected_metadata_row(
			replacement_metadata_item,
			0,
			composite_hash=bytes.fromhex('11' * 32),
			metadata_type='mosaic',
			target_id='0000000000000001',
			value_utf8='world',
			value_hex='776F726C64')
		expected_sync_state = _create_sync_state(
			status='repairing',
			last_synced_height=None,
			last_synced_block_hash=None,
			dirty_state_from_height=1)

		# Rollback repair deletes height-scoped rows, then applies node-refetched namespace, mosaic, and metadata
		# current state in the same transaction. It can therefore temporarily contain no block but confirmed
		# current-state replacements; the replacement rows' updated_at_height=0 comes from the node response.
		# The facade test test_sync_block_headers_repairs_height_one_dirty_tail_before_forward_sync verifies the
		# subsequent forward sync and terminal healthy state.
		# Act:
		database.repair_rollback_from_height(1, expected_sync_state, RollbackRefreshEntries(
			namespace_entries=[{
				'row': replacement_namespace,
				'alias_rows': _create_alias_name_rows(replacement_namespace)
			}],
			mosaic_entries=[{'row': replacement_mosaic}],
			metadata_entries=[{'row': replacement_metadata}]))

		# Assert:
		cursor = database.connection.cursor()
		for table in ('symbol_blocks', 'symbol_transactions', 'symbol_receipts'):
			cursor.execute(f'SELECT COUNT(*) FROM {table}')
			self.assertEqual(0, cursor.fetchone()[0])
		cursor.execute('SELECT namespace_id, full_name, updated_at_height FROM symbol_namespaces')
		self.assertEqual(
			[(replacement_namespace['namespace_id'], 'replacement', 0)],
			cursor.fetchall())
		self.assertEqual([create_persisted_mosaic_state(replacement_mosaic, [])], fetch_mosaic_state(database))
		self.assertEqual([replacement_metadata], fetch_metadata_rows(database))
		sync_state = database.get_sync_state()
		self.assertEqual('repairing', sync_state['status'])
		self.assertIsNone(sync_state['last_synced_height'])
		self.assertIsNone(sync_state['last_synced_block_hash'])
		self.assertEqual(1, sync_state['dirty_state_from_height'])

	def test_create_tables_creates_exact_hash_lock_columns_types_and_nullability(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, column_name, udt_name, is_nullable, character_maximum_length
			FROM information_schema.columns
			WHERE table_name = 'symbol_hash_locks'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('symbol_hash_locks', 'hash', 'bytea', 'NO', None),
			('symbol_hash_locks', 'owner_address', 'bytea', 'NO', None),
			('symbol_hash_locks', 'mosaic_id', 'varchar', 'NO', 16),
			('symbol_hash_locks', 'amount', 'int8', 'NO', None),
			('symbol_hash_locks', 'end_height', 'int8', 'NO', None),
			('symbol_hash_locks', 'status', 'symbol_lock_status', 'NO', None),
			('symbol_hash_locks', 'raw_payload', 'jsonb', 'NO', None),
			('symbol_hash_locks', 'updated_at_height', 'int8', 'NO', None)
		], cursor.fetchall())

	def test_create_tables_creates_exact_hash_lock_primary_key_constraint(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_constraints.constraint_type, key_column_usage.column_name
			FROM information_schema.table_constraints AS table_constraints
			JOIN information_schema.key_column_usage AS key_column_usage
				USING (constraint_catalog, constraint_schema, constraint_name)
			WHERE table_constraints.table_name = 'symbol_hash_locks'
				AND table_constraints.constraint_type = 'PRIMARY KEY'
			ORDER BY key_column_usage.ordinal_position
			''')
		self.assertEqual([('PRIMARY KEY', 'hash')], cursor.fetchall())

	def test_create_tables_creates_exact_hash_lock_index_set(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE tablename = 'symbol_hash_locks'
			ORDER BY indexname
			''')
		self.assertEqual([
			('idx_symbol_hash_locks_end_height',
				'CREATE INDEX idx_symbol_hash_locks_end_height ON public.symbol_hash_locks '
				'USING btree (end_height DESC, hash DESC)'),
			('idx_symbol_hash_locks_mosaic_end_height',
				'CREATE INDEX idx_symbol_hash_locks_mosaic_end_height ON public.symbol_hash_locks '
				'USING btree (mosaic_id, end_height DESC, hash DESC)'),
			('idx_symbol_hash_locks_owner_end_height',
				'CREATE INDEX idx_symbol_hash_locks_owner_end_height ON public.symbol_hash_locks '
				'USING btree (owner_address, end_height DESC, hash DESC)'),
			('idx_symbol_hash_locks_status_end_height',
				'CREATE INDEX idx_symbol_hash_locks_status_end_height ON public.symbol_hash_locks '
				'USING btree (status, end_height DESC, hash DESC)'),
			('idx_symbol_hash_locks_updated_at_height',
				'CREATE INDEX idx_symbol_hash_locks_updated_at_height ON public.symbol_hash_locks '
				'USING btree (updated_at_height)'),
			('symbol_hash_locks_pkey',
				'CREATE UNIQUE INDEX symbol_hash_locks_pkey ON public.symbol_hash_locks USING btree (hash)')
		], cursor.fetchall())

	def test_create_tables_creates_exact_secret_lock_columns_types_and_nullability(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, column_name, udt_name, is_nullable, character_maximum_length
			FROM information_schema.columns
			WHERE table_name = 'symbol_secret_locks'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('symbol_secret_locks', 'composite_hash', 'bytea', 'NO', None),
			('symbol_secret_locks', 'owner_address', 'bytea', 'NO', None),
			('symbol_secret_locks', 'recipient_address', 'bytea', 'NO', None),
			('symbol_secret_locks', 'secret', 'bytea', 'NO', None),
			('symbol_secret_locks', 'hash_algorithm', 'symbol_lock_hash_algorithm', 'NO', None),
			('symbol_secret_locks', 'mosaic_id', 'varchar', 'NO', 16),
			('symbol_secret_locks', 'amount', 'int8', 'NO', None),
			('symbol_secret_locks', 'end_height', 'int8', 'NO', None),
			('symbol_secret_locks', 'status', 'symbol_lock_status', 'NO', None),
			('symbol_secret_locks', 'raw_payload', 'jsonb', 'NO', None),
			('symbol_secret_locks', 'updated_at_height', 'int8', 'NO', None)
		], cursor.fetchall())

	def test_create_tables_creates_exact_secret_lock_primary_key_constraint(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_constraints.constraint_type, key_column_usage.column_name
			FROM information_schema.table_constraints AS table_constraints
			JOIN information_schema.key_column_usage AS key_column_usage
				USING (constraint_catalog, constraint_schema, constraint_name)
			WHERE table_constraints.table_name = 'symbol_secret_locks'
				AND table_constraints.constraint_type = 'PRIMARY KEY'
			ORDER BY key_column_usage.ordinal_position
			''')
		self.assertEqual([('PRIMARY KEY', 'composite_hash')], cursor.fetchall())

	def test_create_tables_creates_exact_secret_lock_index_set(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT indexname, indexdef
			FROM pg_indexes
			WHERE tablename = 'symbol_secret_locks'
			ORDER BY indexname
			''')
		self.assertEqual([
			('idx_symbol_secret_locks_end_height',
				'CREATE INDEX idx_symbol_secret_locks_end_height ON public.symbol_secret_locks '
				'USING btree (end_height DESC, composite_hash DESC)'),
			('idx_symbol_secret_locks_hash_algorithm_end_height',
				'CREATE INDEX idx_symbol_secret_locks_hash_algorithm_end_height ON public.symbol_secret_locks '
				'USING btree (hash_algorithm, end_height DESC, composite_hash DESC)'),
			('idx_symbol_secret_locks_mosaic_end_height',
				'CREATE INDEX idx_symbol_secret_locks_mosaic_end_height ON public.symbol_secret_locks '
				'USING btree (mosaic_id, end_height DESC, composite_hash DESC)'),
			('idx_symbol_secret_locks_owner_end_height',
				'CREATE INDEX idx_symbol_secret_locks_owner_end_height ON public.symbol_secret_locks '
				'USING btree (owner_address, end_height DESC, composite_hash DESC)'),
			('idx_symbol_secret_locks_recipient_end_height',
				'CREATE INDEX idx_symbol_secret_locks_recipient_end_height ON public.symbol_secret_locks '
				'USING btree (recipient_address, end_height DESC, composite_hash DESC)'),
			('idx_symbol_secret_locks_search',
				'CREATE INDEX idx_symbol_secret_locks_search ON public.symbol_secret_locks '
				'USING btree (secret, recipient_address, hash_algorithm, owner_address)'),
			('idx_symbol_secret_locks_status_end_height',
				'CREATE INDEX idx_symbol_secret_locks_status_end_height ON public.symbol_secret_locks '
				'USING btree (status, end_height DESC, composite_hash DESC)'),
			('idx_symbol_secret_locks_updated_at_height',
				'CREATE INDEX idx_symbol_secret_locks_updated_at_height ON public.symbol_secret_locks '
				'USING btree (updated_at_height)'),
			('symbol_secret_locks_pkey',
				'CREATE UNIQUE INDEX symbol_secret_locks_pkey ON public.symbol_secret_locks USING btree (composite_hash)')
		], cursor.fetchall())

	def test_create_tables_creates_exact_lock_enum_labels(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT pg_type.typname, enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname IN ('symbol_lock_status', 'symbol_lock_hash_algorithm')
			ORDER BY pg_type.typname, enumsortorder
			''')
		self.assertEqual([
			('symbol_lock_hash_algorithm', 'sha3_256'),
			('symbol_lock_hash_algorithm', 'hash160'),
			('symbol_lock_hash_algorithm', 'hash256'),
			('symbol_lock_status', 'unused'),
			('symbol_lock_status', 'used')
		], cursor.fetchall())

	def test_create_tables_uses_lock_enum_types_for_lock_columns(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, column_name, udt_name
			FROM information_schema.columns
			WHERE table_name IN ('symbol_hash_locks', 'symbol_secret_locks')
				AND column_name IN ('hash_algorithm', 'status')
			ORDER BY table_name, column_name
			''')
		self.assertEqual([
			('symbol_hash_locks', 'status', 'symbol_lock_status'),
			('symbol_secret_locks', 'hash_algorithm', 'symbol_lock_hash_algorithm'),
			('symbol_secret_locks', 'status', 'symbol_lock_status')
		], cursor.fetchall())

	def test_create_tables_does_not_add_lock_column_defaults(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, column_name, column_default
			FROM information_schema.columns
			WHERE table_name IN ('symbol_hash_locks', 'symbol_secret_locks')
				AND column_default IS NOT NULL
			ORDER BY table_name, ordinal_position
			''')
		self.assertEqual([], cursor.fetchall())

	def test_create_tables_does_not_add_lock_foreign_keys(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT table_name, constraint_name
			FROM information_schema.table_constraints
			WHERE table_name IN ('symbol_hash_locks', 'symbol_secret_locks')
				AND constraint_type = 'FOREIGN KEY'
			ORDER BY table_name, constraint_name
			''')
		self.assertEqual([], cursor.fetchall())

	def test_create_tables_does_not_add_lock_check_constraints(self):
		# Arrange:
		database = self._create_uninitialized_database()
		cursor = database.connection.cursor()

		# Act:
		database.create_tables()

		# Assert:
		cursor.execute(
			'''
			SELECT conrelid::regclass::text, pg_get_constraintdef(oid)
			FROM pg_constraint
			WHERE conrelid IN ('symbol_hash_locks'::regclass, 'symbol_secret_locks'::regclass)
				AND contype = 'c'
			ORDER BY conrelid::regclass::text, conname
			''')
		self.assertEqual([], cursor.fetchall())

	def test_hash_lock_upsert_and_update_persist_current_state(self):
		# Arrange:
		database = self._create_database()
		initial_row = _create_hash_lock_row()
		updated_row = _create_hash_lock_row(observed_height=2, end_height=200, status='used')

		# Act:
		database.upsert_hash_lock(initial_row)
		database.upsert_hash_lock(updated_row)
		cursor = database.connection.cursor()
		cursor.execute('SELECT hash, amount, end_height, status, updated_at_height FROM symbol_hash_locks')

		# Assert:
		self.assertEqual(
			[(LOCK_HASH, 1234, 200, 'used', 2)],
			[(bytes(lock_hash), amount, end_height, status, updated_at_height)
				for lock_hash, amount, end_height, status, updated_at_height in cursor.fetchall()])

	def test_delete_hash_lock_removes_current_state(self):
		# Arrange:
		database = self._create_database()
		database.upsert_hash_lock(_create_hash_lock_row())

		# Act:
		database.delete_hash_lock(create_hash_lock_key(LOCK_HASH))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT hash FROM symbol_hash_locks')
		self.assertEqual([], cursor.fetchall())

	def test_secret_lock_replace_empty_removes_logical_key_and_preserves_siblings(self):
		# Arrange:
		database = self._create_database()
		first_row = _create_secret_lock_row()
		sibling_row = _create_secret_lock_row(composite_hash=LOCK_COMPOSITE_HASH_2, owner_address=LOCK_OWNER_2)
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'),
			[first_row, sibling_row])

		# Act:
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'), [])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT composite_hash, owner_address FROM symbol_secret_locks ORDER BY composite_hash')
		self.assertEqual(
			[(LOCK_COMPOSITE_HASH_2, LOCK_OWNER_2)],
			[(bytes(composite_hash), bytes(owner_address)) for composite_hash, owner_address in cursor.fetchall()])

	def test_secret_lock_unknown_owner_replace_removes_all_owner_siblings(self):
		# Arrange:
		database = self._create_database()
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'),
			[_create_secret_lock_row()])
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER_2, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'),
			[_create_secret_lock_row(composite_hash=LOCK_COMPOSITE_HASH_2, owner_address=LOCK_OWNER_2)])

		# Act:
		database.replace_secret_locks(
			create_secret_lock_search_key(None, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'), [])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT composite_hash FROM symbol_secret_locks')
		self.assertEqual([], cursor.fetchall())

	def test_replace_secret_locks_rolls_back_delete_and_prior_insert_when_a_later_row_is_invalid(self):
		# Arrange:
		database = self._create_database()
		key = create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160')
		initial_row = _create_secret_lock_row()
		sibling_row = _create_secret_lock_row(composite_hash=LOCK_COMPOSITE_HASH_2, owner_address=LOCK_OWNER_2)
		database.replace_secret_locks(key, [initial_row])
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER_2, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'), [sibling_row])
		invalid_row = {**_create_secret_lock_row(composite_hash=b'\xFF' * 32), 'hash_algorithm': 'invalid'}

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.replace_secret_locks(key, [_create_secret_lock_row(status='used'), invalid_row])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT composite_hash, owner_address, status FROM symbol_secret_locks ORDER BY composite_hash')
		self.assertEqual([
			(LOCK_COMPOSITE_HASH, LOCK_OWNER, 'unused'),
			(LOCK_COMPOSITE_HASH_2, LOCK_OWNER_2, 'unused')
		], [
			(bytes(composite_hash), bytes(owner_address), status)
			for composite_hash, owner_address, status in cursor.fetchall()
		])

	def test_get_hash_lock_hashes_updated_from_height_rejects_an_out_of_band_invalid_hash_length(self):
		# Arrange:
		database = self._create_database()
		row = _create_hash_lock_row(lock_hash=b'bad')
		cursor = database.connection.cursor()
		cursor.execute(
			'''INSERT INTO symbol_hash_locks
				(hash, owner_address, mosaic_id, amount, end_height, status, raw_payload, updated_at_height)
				VALUES (%(hash)s, %(owner_address)s, %(mosaic_id)s, %(amount)s, %(end_height)s, %(status)s,
				%(raw_payload)s, %(updated_at_height)s)''',
			{**row, 'raw_payload': Json(row['raw_payload'])})
		database.connection.commit()

		# Act / Assert:
		with self.assertRaisesRegex(ValueError, '^Invalid Symbol Hash Lock key$'):
			database.get_hash_lock_hashes_updated_from_height(1)

	def test_get_secret_lock_search_keys_updated_from_height_rejects_an_out_of_band_invalid_owner_length(self):
		# Arrange:
		database = self._create_database()
		row = _create_secret_lock_row(owner_address=b'bad')
		cursor = database.connection.cursor()
		cursor.execute(
			'''INSERT INTO symbol_secret_locks
				(composite_hash, owner_address, recipient_address, secret, hash_algorithm, mosaic_id, amount, end_height,
				status, raw_payload, updated_at_height)
				VALUES (%(composite_hash)s, %(owner_address)s, %(recipient_address)s, %(secret)s, %(hash_algorithm)s,
				%(mosaic_id)s, %(amount)s, %(end_height)s, %(status)s, %(raw_payload)s, %(updated_at_height)s)''',
			{**row, 'raw_payload': Json(row['raw_payload'])})
		database.connection.commit()

		# Act / Assert:
		with self.assertRaisesRegex(ValueError, '^Invalid Symbol Secret Lock owner address$'):
			database.get_secret_lock_search_keys_updated_from_height(1)

	def test_get_hash_lock_hashes_updated_from_height_returns_ordered_boundary_rows(self):
		# Arrange:
		database = self._create_database()
		height_rows = (
			(9, b'\x50' * 32),
			(10, b'\x40' * 32),
			(10, b'\x30' * 32),
			(11, b'\x10' * 32),
			(12, b'\x20' * 32),
			(13, b'\x60' * 32)
		)
		for observed_height, lock_hash in height_rows:
			database.upsert_hash_lock(_create_hash_lock_row(observed_height, lock_hash, end_height=1))

		# Act:
		keys = database.get_hash_lock_hashes_updated_from_height(10)

		# Assert:
		self.assertEqual([
			b'\x30' * 32,
			b'\x40' * 32,
			b'\x10' * 32,
			b'\x20' * 32,
			b'\x60' * 32
		], [key.hash for key in keys])

	def test_get_hash_lock_hashes_reaching_finalized_height_returns_height_ordered_boundary_rows(self):
		# Arrange:
		database = self._create_database()
		height_rows = (
			(9, b'\x50' * 32),
			(10, b'\x40' * 32),
			(10, b'\x30' * 32),
			(11, b'\x10' * 32),
			(12, b'\x20' * 32),
			(13, b'\x60' * 32)
		)
		for end_height, lock_hash in height_rows:
			database.upsert_hash_lock(_create_hash_lock_row(observed_height=1, lock_hash=lock_hash, end_height=end_height))

		# Act:
		keys = database.get_hash_lock_hashes_reaching_finalized_height(12)

		# Assert:
		self.assertEqual([
			b'\x50' * 32,
			b'\x30' * 32,
			b'\x40' * 32,
			b'\x10' * 32,
			b'\x20' * 32
		], [key.hash for key in keys])

	def test_get_secret_lock_search_keys_updated_from_height_returns_ordered_boundary_rows(self):
		# Arrange:
		database = self._create_database()
		height_rows = (
			(9, b'\x50' * 32, b'\x59' * 32),
			(10, b'\x40' * 32, b'\x01' * 32),
			(10, b'\x30' * 32, b'\x99' * 32),
			(11, b'\x10' * 32, b'\x19' * 32),
			(12, b'\x20' * 32, b'\x29' * 32),
			(13, b'\x60' * 32, b'\x49' * 32)
		)
		for observed_height, composite_hash, secret in height_rows:
			row = _create_secret_lock_row(observed_height, composite_hash, secret=secret, end_height=1)
			database.replace_secret_locks(
				create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, secret, 'hash160'), [row])

		# Act:
		keys = database.get_secret_lock_search_keys_updated_from_height(10)

		# Assert:
		self.assertEqual([
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x99' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x01' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x19' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x29' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x49' * 32, 'hash160')
		], keys)

	def test_get_secret_lock_search_keys_reaching_finalized_height_returns_height_ordered_boundary_rows(self):
		# Arrange:
		database = self._create_database()
		height_rows = (
			(9, b'\x50' * 32, b'\x59' * 32),
			(10, b'\x40' * 32, b'\x01' * 32),
			(10, b'\x30' * 32, b'\x99' * 32),
			(11, b'\x10' * 32, b'\x19' * 32),
			(12, b'\x20' * 32, b'\x29' * 32),
			(13, b'\x60' * 32, b'\x49' * 32)
		)
		for end_height, composite_hash, secret in height_rows:
			row = _create_secret_lock_row(observed_height=1, composite_hash=composite_hash, secret=secret, end_height=end_height)
			database.replace_secret_locks(
				create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, secret, 'hash160'), [row])

		# Act:
		keys = database.get_secret_lock_search_keys_reaching_finalized_height(12)

		# Assert:
		self.assertEqual([
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x59' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x99' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x01' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x19' * 32, 'hash160'),
			(LOCK_OWNER, LOCK_RECIPIENT, b'\x29' * 32, 'hash160')
		], keys)

	def test_apply_finalization_lock_entries_rolls_back_hash_and_secret_writes_together(self):
		# Arrange:
		database = self._create_database()
		database.upsert_hash_lock(_create_hash_lock_row(status='unused'))
		secret_key = create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160')
		database.replace_secret_locks(secret_key, [_create_secret_lock_row(status='unused')])
		invalid_secret_row = {**_create_secret_lock_row(status='used'), 'hash_algorithm': 'invalid'}

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.apply_finalization_lock_entries(
				[{'row': _create_hash_lock_row(status='used')}],
				[{'key': secret_key, 'rows': [invalid_secret_row]}])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT status FROM symbol_hash_locks WHERE hash = %s', (LOCK_HASH,))
		self.assertEqual([('unused',)], cursor.fetchall())
		cursor.execute('SELECT status FROM symbol_secret_locks WHERE composite_hash = %s', (LOCK_COMPOSITE_HASH,))
		self.assertEqual([('unused',)], cursor.fetchall())

	def test_repair_rollback_deletes_lock_rows_at_fork_and_applies_replacements_atomically(self):
		# Arrange:
		database = self._create_database()
		kept_hash_row = _create_hash_lock_row(observed_height=1, lock_hash=LOCK_HASH)
		orphaned_hash_row = _create_hash_lock_row(observed_height=2, lock_hash=LOCK_HASH_2)
		kept_secret_row = _create_secret_lock_row(observed_height=1)
		orphaned_secret_row = _create_secret_lock_row(observed_height=2, composite_hash=LOCK_COMPOSITE_HASH_2)
		database.upsert_hash_lock(kept_hash_row)
		database.upsert_hash_lock(orphaned_hash_row)
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'), [kept_secret_row])
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER_2, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'), [orphaned_secret_row])
		refreshed_hash_row = _create_hash_lock_row(observed_height=1, lock_hash=LOCK_HASH_2, status='used')
		refreshed_secret_row = _create_secret_lock_row(
			observed_height=1, composite_hash=LOCK_COMPOSITE_HASH_2, owner_address=LOCK_OWNER_2, status='used')
		refresh_entries = RollbackRefreshEntries(
			hash_lock_entries=[{'row': refreshed_hash_row}],
			secret_lock_entries=[{
				'key': create_secret_lock_search_key(LOCK_OWNER_2, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'),
				'rows': [refreshed_secret_row]
			}])

		# Act:
		database.repair_rollback_from_height(
			2,
			_create_sync_state(status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'),
			refresh_entries)

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT hash, status, updated_at_height FROM symbol_hash_locks ORDER BY hash')
		self.assertEqual([
			(LOCK_HASH, 'unused', 1),
			(LOCK_HASH_2, 'used', 1)
		], [
			(bytes(lock_hash), status, updated_at_height)
			for lock_hash, status, updated_at_height in cursor.fetchall()])
		cursor.execute('SELECT composite_hash, status, updated_at_height FROM symbol_secret_locks ORDER BY composite_hash')
		self.assertEqual([
			(LOCK_COMPOSITE_HASH, 'unused', 1),
			(LOCK_COMPOSITE_HASH_2, 'used', 1)
		], [
			(bytes(composite_hash), status, updated_at_height)
			for composite_hash, status, updated_at_height in cursor.fetchall()])
		self.assertEqual('repairing', database.get_sync_state()['status'])
		self.assertEqual(1, database.get_sync_state()['last_synced_height'])

	def test_repair_rollback_applies_hash_lock_delete_entries(self):
		# Arrange:
		database = self._create_database()
		database.upsert_hash_lock(_create_hash_lock_row(observed_height=1))

		# Act:
		database.repair_rollback_from_height(
			2,
			_create_sync_state(status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'),
			RollbackRefreshEntries(hash_lock_entries=[{
				'hash': create_hash_lock_key(LOCK_HASH)
			}]))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT hash FROM symbol_hash_locks')
		self.assertEqual([], cursor.fetchall())

	def test_repair_rollback_applies_empty_secret_lock_replacement_and_preserves_siblings(self):
		# Arrange:
		database = self._create_database()
		target_key = create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160')
		sibling_key = create_secret_lock_search_key(LOCK_OWNER_2, LOCK_RECIPIENT, LOCK_SECRET, 'hash160')
		database.replace_secret_locks(target_key, [_create_secret_lock_row()])
		database.replace_secret_locks(
			sibling_key,
			[_create_secret_lock_row(composite_hash=LOCK_COMPOSITE_HASH_2, owner_address=LOCK_OWNER_2)])

		# Act:
		database.repair_rollback_from_height(
			2,
			_create_sync_state(status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'),
			RollbackRefreshEntries(secret_lock_entries=[{
				'key': target_key,
				'rows': []
			}]))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT composite_hash, owner_address FROM symbol_secret_locks ORDER BY composite_hash')
		self.assertEqual(
			[(LOCK_COMPOSITE_HASH_2, LOCK_OWNER_2)],
			[(bytes(composite_hash), bytes(owner_address)) for composite_hash, owner_address in cursor.fetchall()])
		self.assertEqual('repairing', database.get_sync_state()['status'])

	def test_repair_rollback_restores_chain_and_lock_state_when_later_secret_lock_write_fails(self):  # pylint: disable=too-many-locals
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_sync_state(_create_sync_state())
		original_namespace_row = _create_namespace_row(observed_height=2)
		database.upsert_namespace(original_namespace_row, _create_alias_name_rows(original_namespace_row))
		original_mosaic_row = create_expected_mosaic_row(create_mosaic_item(supply='1234'), 2)
		database.upsert_mosaic(original_mosaic_row)
		original_metadata_item = create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE')
		original_metadata_row = create_expected_metadata_row(
			original_metadata_item, 2, bytes.fromhex('11' * 32), 'mosaic', '72C0212E67A08BCE', 'hello')
		database.upsert_metadata(original_metadata_row)
		original_hash_row = _create_hash_lock_row(observed_height=2, status='unused')
		original_secret_row = _create_secret_lock_row(observed_height=2, status='unused')
		database.upsert_hash_lock(original_hash_row)
		database.replace_secret_locks(
			create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'), [original_secret_row])
		original_blocks = fetch_full_block_state(database)
		original_sync_state = fetch_normalized_sync_state(database)
		original_namespace_state = fetch_namespace_state(database.connection)
		original_mosaic_state = fetch_mosaic_state(database)
		original_metadata_state = fetch_metadata_rows(database)
		invalid_secret_row = {
			**_create_secret_lock_row(observed_height=1, status='used'),
			'hash_algorithm': 'invalid'
		}
		canonical_namespace_row = _create_namespace_row(full_name='canonical', observed_height=1)
		refresh_entries = RollbackRefreshEntries(
			namespace_entries=[{
				'row': canonical_namespace_row,
				'alias_rows': _create_alias_name_rows(canonical_namespace_row)
			}],
			mosaic_entries=[{
				'row': create_expected_mosaic_row(create_mosaic_item(supply='9999'), 1)
			}],
			metadata_entries=[{
				'row': create_expected_metadata_row(
					create_metadata_item(metadata_type=1, target_id='72C0212E67A08BCE', value='776F726C64'),
					1, bytes.fromhex('11' * 32), 'mosaic', '72C0212E67A08BCE', 'world', value_hex='776F726C64')
			}],
			hash_lock_entries=[{'row': _create_hash_lock_row(observed_height=1, status='used')}],
			secret_lock_entries=[{
				'key': create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160'),
				'rows': [invalid_secret_row]
			}])

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.repair_rollback_from_height(2, _create_sync_state(
				status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'), refresh_entries)

		# Assert:
		self.assertEqual(original_blocks, fetch_full_block_state(database))
		self.assertEqual(original_sync_state, fetch_normalized_sync_state(database))
		self.assertEqual(original_namespace_state, fetch_namespace_state(database.connection))
		self.assertEqual(original_mosaic_state, fetch_mosaic_state(database))
		self.assertEqual(original_metadata_state, fetch_metadata_rows(database))
		cursor = database.connection.cursor()
		cursor.execute('SELECT hash, status, updated_at_height FROM symbol_hash_locks')
		self.assertEqual([(LOCK_HASH, 'unused', 2)], [
			(bytes(lock_hash), status, updated_at_height)
			for lock_hash, status, updated_at_height in cursor.fetchall()
		])
		cursor.execute('SELECT composite_hash, status, updated_at_height FROM symbol_secret_locks')
		self.assertEqual([(LOCK_COMPOSITE_HASH, 'unused', 2)], [
			(bytes(composite_hash), status, updated_at_height)
			for composite_hash, status, updated_at_height in cursor.fetchall()
		])

	@staticmethod
	def _fetch_table_state(database, table_names):
		cursor = database.connection.cursor()
		state = {}
		for table_name in table_names:
			cursor.execute(
				f'SELECT to_jsonb(table_row) FROM {table_name} AS table_row ORDER BY to_jsonb(table_row)::text')
			state[table_name] = cursor.fetchall()
		return state

	def test_repair_rollback_restores_all_state_when_mosaic_restriction_write_fails(self):  # pylint: disable=too-many-locals
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_transactions_for_height(1, [create_transaction_entry(
			1,
			'kept',
			mosaic_rows=[{'mosaic_id': '1111111111111111', 'amount': 10, 'role': 'transfer', 'position': 0}],
			address_rows=[{'address': b'kept address', 'role': 'signer'}])])
		database.upsert_transactions_for_height(2, [create_transaction_entry(
			2,
			'rollbacked',
			mosaic_rows=[{'mosaic_id': '2222222222222222', 'amount': 20, 'role': 'transfer', 'position': 0}],
			address_rows=[{'address': b'rollbacked address', 'role': 'signer'}])])
		database.upsert_sync_state(_create_sync_state())

		original_namespace_row = _create_namespace_row(observed_height=2)
		database.upsert_namespace(original_namespace_row, _create_alias_name_rows(original_namespace_row))
		original_mosaic_row = create_expected_mosaic_row(
			create_mosaic_item(mosaic_id=RESTRICTION_MOSAIC_ID, supply='1234'), 2)
		database.upsert_mosaic(original_mosaic_row)
		original_metadata_item = create_metadata_item(
			metadata_type=1, composite_hash='11' * 32, target_id=RESTRICTION_MOSAIC_ID)
		original_metadata_row = create_expected_metadata_row(
			original_metadata_item,
			2,
			bytes.fromhex('11' * 32),
			'mosaic',
			RESTRICTION_MOSAIC_ID,
			'original')
		database.upsert_metadata(original_metadata_row)
		database.upsert_hash_lock(_create_hash_lock_row(observed_height=2, status='unused'))
		secret_key = create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160')
		database.replace_secret_locks(secret_key, [_create_secret_lock_row(observed_height=2, status='unused')])
		restriction_key = MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None)
		database.replace_mosaic_restrictions(restriction_key, [
			_create_mosaic_restriction_row(
				entry_type=MosaicRestrictionEntryType.GLOBAL,
				composite_hash=RESTRICTION_HASH,
				observed_height=2)])

		state_tables = (
			'symbol_blocks',
			'symbol_transactions',
			'symbol_transaction_mosaics',
			'symbol_transaction_addresses',
			'symbol_sync_state',
			'symbol_namespaces',
			'symbol_alias_names',
			'symbol_mosaics',
			'symbol_metadata',
			'symbol_hash_locks',
			'symbol_secret_locks',
			'symbol_mosaic_restrictions'
		)
		before_state = self._fetch_table_state(database, state_tables)
		self.assertEqual(1, len(before_state['symbol_mosaic_restrictions']))
		updated_namespace_row = _create_namespace_row(
			observed_height=1, raw_payload={'namespace': {'state': 'replacement'}})
		updated_mosaic_row = create_expected_mosaic_row(
			create_mosaic_item(mosaic_id=RESTRICTION_MOSAIC_ID, supply='9999'), 1)
		updated_metadata_item = create_metadata_item(
			metadata_type=1,
			composite_hash='11' * 32,
			target_id=RESTRICTION_MOSAIC_ID,
			value='776F726C64')
		updated_metadata_row = create_expected_metadata_row(
			updated_metadata_item,
			1,
			bytes.fromhex('11' * 32),
			'mosaic',
			RESTRICTION_MOSAIC_ID,
			'world',
			value_hex='776F726C64')
		updated_hash_row = _create_hash_lock_row(observed_height=1, status='used')
		updated_secret_row = _create_secret_lock_row(observed_height=1, status='used')
		invalid_restriction_row = {
			**_create_mosaic_restriction_row(
				entry_type=MosaicRestrictionEntryType.GLOBAL,
				composite_hash=RESTRICTION_HASH_2,
				observed_height=1),
			'target_address': LOCK_RECIPIENT
		}
		refresh_entries = RollbackRefreshEntries(
			namespace_entries=[{
				'row': updated_namespace_row,
				'alias_rows': _create_alias_name_rows(updated_namespace_row)
			}],
			mosaic_entries=[{'row': updated_mosaic_row}],
			metadata_entries=[{'row': updated_metadata_row}],
			hash_lock_entries=[{'row': updated_hash_row}],
			secret_lock_entries=[{'key': secret_key, 'rows': [updated_secret_row]}],
			# This valid-domain row violates the production target-address check at INSERT time.
			mosaic_restriction_entries=[{'key': restriction_key, 'rows': [invalid_restriction_row]}])

		# Act / Assert:
		with self.assertRaises(PsycopgError):
			database.repair_rollback_from_height(
				2,
				_create_sync_state(status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'),
				refresh_entries)

		# The height-2 row was deleted before the invalid INSERT and is restored by transaction rollback.
		# Assert:
		after_state = self._fetch_table_state(database, state_tables)
		self.assertEqual(before_state, after_state)

	def test_create_tables_creates_mosaic_restriction_enum_labels(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT enumlabel
			FROM pg_enum
			JOIN pg_type ON pg_type.oid = pg_enum.enumtypid
			WHERE pg_type.typname = 'symbol_mosaic_restriction_entry_type'
			ORDER BY enumsortorder
			''')
		self.assertEqual([('address',), ('global',)], cursor.fetchall())

	def test_create_tables_creates_mosaic_restriction_columns_and_nullability(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'''
			SELECT column_name, is_nullable, data_type
			FROM information_schema.columns
			WHERE table_name = 'symbol_mosaic_restrictions'
			ORDER BY ordinal_position
			''')
		self.assertEqual([
			('composite_hash', 'NO', 'bytea'),
			('entry_type', 'NO', 'USER-DEFINED'),
			('mosaic_id', 'NO', 'character varying'),
			('target_address', 'YES', 'bytea'),
			('restrictions', 'NO', 'jsonb'),
			('raw_payload', 'NO', 'jsonb'),
			('updated_at_height', 'NO', 'bigint')
		], cursor.fetchall())

	def test_create_tables_uses_mosaic_restriction_enum_for_entry_type(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT udt_name FROM information_schema.columns '
			'WHERE table_name = %s AND column_name = %s',
			('symbol_mosaic_restrictions', 'entry_type'))
		self.assertEqual([('symbol_mosaic_restriction_entry_type',)], cursor.fetchall())

	def test_create_tables_enforces_mosaic_restriction_target_address_consistency(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s',
			('symbol_mosaic_restrictions_target_address_consistency',))
		self.assertEqual([
			"CHECK ((((entry_type = 'address'::symbol_mosaic_restriction_entry_type) AND (target_address IS NOT NULL)) OR "
			"((entry_type = 'global'::symbol_mosaic_restriction_entry_type) AND (target_address IS NULL))))"
		], [row[0] for row in cursor.fetchall()])

	def test_create_tables_defines_mosaic_restriction_logical_uniqueness_with_nulls_not_distinct(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s',
			('symbol_mosaic_restrictions_logical_key_unique',))
		self.assertEqual(
			['UNIQUE NULLS NOT DISTINCT (mosaic_id, entry_type, target_address)'],
			[row[0] for row in cursor.fetchall()])

	def test_create_tables_creates_mosaic_restriction_indexes(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			"SELECT indexname FROM pg_indexes WHERE tablename = 'symbol_mosaic_restrictions' ORDER BY indexname")
		self.assertEqual([
			'idx_symbol_mosaic_restrictions_entry_type',
			'idx_symbol_mosaic_restrictions_target_address',
			'idx_symbol_mosaic_restrictions_updated_height',
			'symbol_mosaic_restrictions_logical_key_unique',
			'symbol_mosaic_restrictions_pkey'
		], [row[0] for row in cursor.fetchall()])

	def test_replace_mosaic_restrictions_inserts_one_logical_key(self):
		# Arrange:
		database = self._create_database()
		key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_RECIPIENT)
		initial_row = _create_mosaic_restriction_row()

		# Act:
		database.replace_mosaic_restrictions(key, [initial_row])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute(
			'SELECT composite_hash, restrictions, updated_at_height FROM symbol_mosaic_restrictions')
		self.assertEqual([(RESTRICTION_HASH, [{'key': '1', 'value': '2'}], 1)], [
			(bytes(composite_hash), restrictions, updated_at_height)
			for composite_hash, restrictions, updated_at_height in cursor.fetchall()
		])

	def test_replace_mosaic_restrictions_updates_one_logical_key(self):
		# Arrange:
		database = self._create_database()
		key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_RECIPIENT)
		database.replace_mosaic_restrictions(key, [_create_mosaic_restriction_row()])
		updated_row = _create_mosaic_restriction_row(
			composite_hash=RESTRICTION_HASH_2,
			observed_height=2,
			restrictions=[{'key': '9', 'value': '10'}])

		# Act:
		database.replace_mosaic_restrictions(key, [updated_row])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT composite_hash, restrictions, updated_at_height FROM symbol_mosaic_restrictions')
		self.assertEqual([(RESTRICTION_HASH_2, [{'key': '9', 'value': '10'}], 2)], [
			(bytes(composite_hash), restrictions, updated_at_height)
			for composite_hash, restrictions, updated_at_height in cursor.fetchall()
		])

	def test_replace_mosaic_restrictions_empty_rows_deletes_matching_key(self):
		# Arrange:
		database = self._create_database()
		global_key = MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None)
		database.replace_mosaic_restrictions(global_key, [_create_mosaic_restriction_row(
			entry_type=MosaicRestrictionEntryType.GLOBAL, target_address=None, composite_hash=RESTRICTION_HASH_2)])

		# Act:
		database.replace_mosaic_restrictions(global_key, [])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT COUNT(*) FROM symbol_mosaic_restrictions')
		self.assertEqual(0, cursor.fetchone()[0])

	def test_replace_mosaic_restrictions_keeps_different_target_sibling(self):
		# Arrange:
		database = self._create_database()
		first_key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_RECIPIENT)
		second_key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_OWNER)
		database.replace_mosaic_restrictions(first_key, [_create_mosaic_restriction_row()])
		database.replace_mosaic_restrictions(second_key, [_create_mosaic_restriction_row(
			target_address=LOCK_OWNER, composite_hash=RESTRICTION_HASH_2)])

		# Act:
		database.replace_mosaic_restrictions(first_key, [])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT target_address FROM symbol_mosaic_restrictions')
		self.assertEqual([(LOCK_OWNER,)], [(bytes(row[0]),) for row in cursor.fetchall()])

	def test_replace_mosaic_restrictions_keeps_different_entry_type_sibling(self):
		# Arrange:
		database = self._create_database()
		address_key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_RECIPIENT)
		global_key = MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None)
		database.replace_mosaic_restrictions(address_key, [_create_mosaic_restriction_row()])
		database.replace_mosaic_restrictions(global_key, [_create_mosaic_restriction_row(
			entry_type=MosaicRestrictionEntryType.GLOBAL, target_address=None, composite_hash=RESTRICTION_HASH_2)])

		# Act:
		database.replace_mosaic_restrictions(address_key, [])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT entry_type FROM symbol_mosaic_restrictions')
		self.assertEqual([('global',)], cursor.fetchall())

	def test_replace_mosaic_restrictions_replaces_global_null_target_key(self):
		# Arrange:
		database = self._create_database()
		key = MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None)
		database.replace_mosaic_restrictions(key, [_create_mosaic_restriction_row(
			entry_type=MosaicRestrictionEntryType.GLOBAL, target_address=None, composite_hash=RESTRICTION_HASH)])

		# Act:
		database.replace_mosaic_restrictions(key, [_create_mosaic_restriction_row(
			entry_type=MosaicRestrictionEntryType.GLOBAL, target_address=None, composite_hash=RESTRICTION_HASH_2)])

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT composite_hash, target_address FROM symbol_mosaic_restrictions')
		self.assertEqual([(RESTRICTION_HASH_2, None)], [
			(bytes(composite_hash), target_address) for composite_hash, target_address in cursor.fetchall()
		])

	def test_replace_mosaic_restrictions_rejects_invalid_logical_key(self):
		# Arrange:
		database = self._create_database()

		# Act + Assert:
		with self.assertRaises(ValueError):
			database.replace_mosaic_restrictions('global', [])

	def test_mosaic_restriction_current_keys_are_height_and_hash_ordered(self):
		# Arrange:
		database = self._create_database()
		outside_key = MosaicRestrictionKey(
			MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, bytes.fromhex(ADDRESS2))
		first_key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_RECIPIENT)
		second_key = MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None)
		third_key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_OWNER)
		fourth_key = MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, bytes.fromhex(ADDRESS4))
		database.replace_mosaic_restrictions(outside_key, [_create_mosaic_restriction_row(
			target_address=bytes.fromhex(ADDRESS2),
			composite_hash=bytes.fromhex('00' * 32),
			observed_height=1)])
		database.replace_mosaic_restrictions(first_key, [_create_mosaic_restriction_row(
			composite_hash=RESTRICTION_HASH, observed_height=2)])
		database.replace_mosaic_restrictions(second_key, [_create_mosaic_restriction_row(
			entry_type=MosaicRestrictionEntryType.GLOBAL,
			target_address=None,
			composite_hash=RESTRICTION_HASH_2,
			observed_height=2)])
		database.replace_mosaic_restrictions(third_key, [_create_mosaic_restriction_row(
			target_address=LOCK_OWNER,
			composite_hash=bytes.fromhex('F3' * 32),
			observed_height=2)])
		database.replace_mosaic_restrictions(fourth_key, [_create_mosaic_restriction_row(
			target_address=bytes.fromhex(ADDRESS4),
			composite_hash=bytes.fromhex('01' * 32),
			observed_height=3)])

		# Act:
		keys = database.get_mosaic_restriction_keys_updated_from_height(2)

		# Assert:
		self.assertEqual([first_key, second_key, third_key, fourth_key], keys)

	def test_confirmed_mosaic_restriction_keys_use_primary_restriction_mosaic_relation_and_height_id_order(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(4), _create_block(5), _create_block(6)])
		database.upsert_transactions_for_height(4, [create_transaction_entry(
			4,
			key='outside',
			type=TransactionType.MOSAIC_GLOBAL_RESTRICTION.value,
			target_address=None,
			mosaic_rows=[{
				'mosaic_id': RESTRICTION_MOSAIC_ID,
				'amount': 0,
				'role': 'restriction',
				'position': 0
			}])])
		database.upsert_transactions_for_height(6, [create_transaction_entry(
			6,
			key='height-six',
			type=TransactionType.MOSAIC_GLOBAL_RESTRICTION.value,
			target_address=None,
			mosaic_rows=[{
				'mosaic_id': '3333333333333333',
				'amount': 0,
				'role': 'restriction',
				'position': 0
			}])])
		database.upsert_transactions_for_height(5, [create_transaction_entry(
			5,
			key='global',
			type=TransactionType.MOSAIC_GLOBAL_RESTRICTION.value,
			target_address=None,
			mosaic_rows=[{
				'mosaic_id': RESTRICTION_MOSAIC_ID,
				'amount': 0,
				'role': 'restriction',
				'position': 0
			}, {
				'mosaic_id': '1111111111111111',
				'amount': 0,
				'role': 'restriction',
				'position': 1
			}]), create_transaction_entry(
			5,
			key='address',
			type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value,
			target_address=LOCK_RECIPIENT,
			mosaic_rows=[{
				'mosaic_id': RESTRICTION_MOSAIC_ID,
				'amount': 0,
				'role': 'restriction',
				'position': 0
			}])])

		# Act:
		keys = database.get_confirmed_mosaic_restriction_keys_since(5)

		# Assert:
		self.assertEqual([
			MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None),
			MosaicRestrictionKey(MosaicRestrictionEntryType.ADDRESS, RESTRICTION_MOSAIC_ID, LOCK_RECIPIENT),
			MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, '3333333333333333', None)
		], keys)

	def test_confirmed_mosaic_restriction_key_rejects_unknown_transaction_type(self):
		# Arrange:
		rows = [(
			5, 'transaction-1', 999, None, RESTRICTION_MOSAIC_ID, 0)]

		# Act / Assert:
		with self.assertRaises(ValueError):
			SymbolDatabase._mosaic_restriction_key_from_confirmed_transaction_rows(  # pylint: disable=protected-access
				rows)

	def test_get_confirmed_mosaic_restriction_keys_since_rejects_persisted_global_transaction_without_primary_mosaic_relation(self):
		# Arrange: the persisted transaction is the rollback key source. A restriction transaction
		# requires a primary mosaic relation, so its absence is corrupt persisted data and must be
		# rejected.
		database = self._create_database()
		database.upsert_blocks([_create_block(5)])
		database.upsert_transactions_for_height(5, [create_transaction_entry(
			5,
			type=TransactionType.MOSAIC_GLOBAL_RESTRICTION.value,
			target_address=None,
			mosaic_rows=[])])
		cursor = database.connection.cursor()
		cursor.execute('SELECT id FROM symbol_transactions WHERE height = %s', (5,))
		transaction_id = cursor.fetchone()[0]

		# Act / Assert:
		with self.assertRaisesRegex(
			ValueError,
			f'Invalid confirmed Symbol global Mosaic Restriction transaction at height 5, id {transaction_id}'):
			database.get_confirmed_mosaic_restriction_keys_since(5)

	def test_get_confirmed_mosaic_restriction_keys_since_rejects_persisted_address_transaction_without_target_address(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(5)])
		database.upsert_transactions_for_height(5, [create_transaction_entry(
			5,
			type=TransactionType.MOSAIC_ADDRESS_RESTRICTION.value,
			target_address=None,
			mosaic_rows=[{
				'mosaic_id': RESTRICTION_MOSAIC_ID,
				'amount': 0,
				'role': 'restriction',
				'position': 0
			}])])
		cursor = database.connection.cursor()
		cursor.execute('SELECT id FROM symbol_transactions WHERE height = %s', (5,))
		transaction_id = cursor.fetchone()[0]

		# Act / Assert:
		with self.assertRaisesRegex(
			ValueError,
			f'Invalid confirmed Symbol address Mosaic Restriction target at height 5, id {transaction_id}'):
			database.get_confirmed_mosaic_restriction_keys_since(5)

	def test_get_confirmed_mosaic_restriction_keys_since_rejects_global_transaction_with_multiple_primary_mosaic_relations(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(5)])
		database.upsert_transactions_for_height(5, [create_transaction_entry(
			5,
			type=TransactionType.MOSAIC_GLOBAL_RESTRICTION.value,
			target_address=None,
			mosaic_rows=[
				{'mosaic_id': RESTRICTION_MOSAIC_ID, 'amount': 0, 'role': 'restriction', 'position': 0},
				{'mosaic_id': '1111111111111111', 'amount': 0, 'role': 'restriction', 'position': 0}
			])])

		# Act + Assert:
		with self.assertRaises(ValueError):
			database.get_confirmed_mosaic_restriction_keys_since(5)

	def test_repair_rollback_applies_mosaic_restriction_replacement(self):
		# Arrange:
		database = self._create_database()
		key = MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None)
		row = _create_mosaic_restriction_row(entry_type=MosaicRestrictionEntryType.GLOBAL, target_address=None)

		# Act:
		database.repair_rollback_from_height(
			2,
			_create_sync_state(status='repairing', last_synced_height=1, last_synced_block_hash=b'hash 1'),
			RollbackRefreshEntries(mosaic_restriction_entries=[{'key': key, 'rows': [row]}]))

		# Assert:
		cursor = database.connection.cursor()
		cursor.execute('SELECT composite_hash, updated_at_height FROM symbol_mosaic_restrictions')
		self.assertEqual([(RESTRICTION_HASH, 1)], [
			(bytes(composite_hash), updated_at_height)
			for composite_hash, updated_at_height in cursor.fetchall()
		])

	def test_rollback_refresh_entries_supports_zero_argument_defaults(self):
		# Arrange / Act:
		entries = RollbackRefreshEntries()

		# Assert:
		self.assertEqual((
			'namespace_entries',
			'mosaic_entries',
			'metadata_entries',
			'hash_lock_entries',
			'secret_lock_entries',
			'mosaic_restriction_entries',
			'account_entries',
			'account_restriction_entries'), entries._fields)
		self.assertEqual(((), (), (), (), (), (), (), ()), entries)

	def test_rollback_refresh_entries_keeps_existing_positional_fields(self):
		# Arrange:
		previous_entries = (
			('namespace',), ('mosaic',), ('metadata',), ('hash lock',), ('secret lock',), ('mosaic restriction',), ('account',)
		)

		# Act:
		entries = RollbackRefreshEntries(*previous_entries)

		# Assert:
		self.assertEqual((*previous_entries, ()), entries)
		self.assertEqual(('account',), entries.account_entries)
		self.assertEqual((), entries.account_restriction_entries)

	@staticmethod
	def _read_account_restriction_columns(database):
		with database.connection.cursor() as cursor:
			cursor.execute(
				'''
				SELECT column_name, data_type, is_nullable
				FROM information_schema.columns
				WHERE table_schema = 'public' AND table_name = 'symbol_account_restrictions'
				ORDER BY ordinal_position
				''')
			return cursor.fetchall()

	def test_create_tables_defines_account_restriction_columns(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		columns = self._read_account_restriction_columns(database)
		self.assertEqual(
			['address', 'restrictions', 'raw_payload', 'updated_at_height'],
			[name for name, _, _ in columns])

	def test_create_tables_defines_account_restriction_column_types(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		columns = self._read_account_restriction_columns(database)
		self.assertEqual(
			[('address', 'bytea'), ('restrictions', 'jsonb'), ('raw_payload', 'jsonb'), ('updated_at_height', 'bigint')],
			[(name, data_type) for name, data_type, _ in columns])

	def test_create_tables_defines_account_restriction_columns_as_not_nullable(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		columns = self._read_account_restriction_columns(database)
		self.assertEqual(
			[('address', 'NO'), ('restrictions', 'NO'), ('raw_payload', 'NO'), ('updated_at_height', 'NO')],
			[(name, is_nullable) for name, _, is_nullable in columns])

	def test_create_tables_defines_account_restriction_primary_key_on_address(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		with database.connection.cursor() as cursor:
			cursor.execute(
				'''
				SELECT pg_get_constraintdef(oid) FROM pg_constraint
				WHERE conrelid = 'public.symbol_account_restrictions'::regclass AND contype = 'p'
				''')
			self.assertEqual([('PRIMARY KEY (address)',)], cursor.fetchall())

	def test_create_tables_defines_account_restriction_updated_at_height_index(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		with database.connection.cursor() as cursor:
			cursor.execute(
				'''
				SELECT indexdef FROM pg_indexes
				WHERE schemaname = 'public' AND tablename = 'symbol_account_restrictions' AND indexname = %s
				''',
				('idx_symbol_account_restrictions_updated_height',))
			self.assertEqual([(
				'CREATE INDEX idx_symbol_account_restrictions_updated_height ON public.symbol_account_restrictions '
				'USING btree (updated_at_height)',)], cursor.fetchall())

	@staticmethod
	def _read_account_restriction_relation_ids(database):
		with database.connection.cursor() as cursor:
			cursor.execute(
				'''
				SELECT
					'public.symbol_account_restrictions'::regclass::oid,
					'public.idx_symbol_account_restrictions_updated_height'::regclass::oid
				''')
			return cursor.fetchone()

	@staticmethod
	def _seed_account_restriction(database, address, observed_height=1, restrictions=None):
		item = create_account_restriction_item(address, restrictions)
		row = create_expected_restriction_row(address, item, observed_height)
		database.replace_account_restriction(address, row)
		return row

	def test_create_tables_twice_preserves_account_restriction_table_and_index(self):
		# Arrange: the fixture calls create_tables for the first time.
		database = self._create_database()
		expected_row = self._seed_account_restriction(database, LOCK_OWNER)
		relation_ids = self._read_account_restriction_relation_ids(database)

		# Act:
		database.create_tables()

		# Assert:
		self.assertEqual(relation_ids, self._read_account_restriction_relation_ids(database))
		self.assertEqual([expected_row], fetch_account_restriction_rows(database))

	def test_replace_account_restriction_inserts_row_and_keeps_other_address(self):
		# Arrange:
		database = self._create_database()
		sibling_row = self._seed_account_restriction(database, LOCK_OWNER_2, observed_height=4)
		item = create_account_restriction_item(LOCK_OWNER)
		row = create_expected_restriction_row(LOCK_OWNER, item, 5)
		expected_rows = copy.deepcopy([row, sibling_row])

		# Act:
		database.replace_account_restriction(LOCK_OWNER, row)

		# Assert:
		self.assertEqual(expected_rows, fetch_account_restriction_rows(database))

	def test_replace_account_restriction_replaces_row_and_keeps_other_address(self):
		# Arrange:
		database = self._create_database()
		self._seed_account_restriction(database, LOCK_OWNER)
		sibling_row = self._seed_account_restriction(database, LOCK_OWNER_2, observed_height=4)
		item = create_account_restriction_item(LOCK_OWNER, [{
			'restrictionFlags': AccountRestrictionFlags.TRANSACTION_TYPE.value | AccountRestrictionFlags.OUTGOING.value,
			'values': [TransactionType.TRANSFER.value]
		}])
		replacement_row = create_expected_restriction_row(LOCK_OWNER, item, 5)
		expected_rows = copy.deepcopy([replacement_row, sibling_row])

		# Act:
		database.replace_account_restriction(LOCK_OWNER, replacement_row)

		# Assert:
		self.assertEqual(expected_rows, fetch_account_restriction_rows(database))

	def test_replace_account_restriction_deletes_row_and_keeps_other_address_when_row_is_none(self):
		# Arrange:
		database = self._create_database()
		self._seed_account_restriction(database, LOCK_OWNER, observed_height=5)
		sibling_row = self._seed_account_restriction(database, LOCK_OWNER_2, observed_height=4)

		# Act:
		database.replace_account_restriction(LOCK_OWNER, None)

		# Assert:
		self.assertEqual([sibling_row], fetch_account_restriction_rows(database))

	def test_replace_account_restriction_rolls_back_delete_when_insert_fails(self):
		# Arrange:
		database = self._create_database()
		original_row = self._seed_account_restriction(database, LOCK_OWNER)
		invalid_row = {**original_row, 'updated_at_height': None}

		# Act:
		with self.assertRaises(errors.lookup(errorcodes.NOT_NULL_VIOLATION)) as error:
			database.replace_account_restriction(LOCK_OWNER, invalid_row)

		# Assert:
		self.assertEqual('updated_at_height', error.exception.diag.column_name)
		self.assertEqual([original_row], fetch_account_restriction_rows(database))

	def test_account_restriction_addresses_use_inclusive_height_and_address_tie_breaker(self):
		# Arrange:
		database = self._create_database()
		self._seed_account_restriction(database, LOCK_RECIPIENT, observed_height=4)
		self._seed_account_restriction(database, LOCK_OWNER_2, observed_height=3)
		self._seed_account_restriction(database, LOCK_OWNER, observed_height=5)
		self._seed_account_restriction(database, bytes.fromhex(ADDRESS4), observed_height=4)

		# Act:
		addresses = database.get_account_restriction_addresses_updated_from_height(4)

		# Assert:
		self.assertEqual([bytes.fromhex(ADDRESS4), LOCK_RECIPIENT, LOCK_OWNER], addresses)
		self.assertTrue(all(isinstance(address, bytes) for address in addresses))

	def test_confirmed_account_restriction_addresses_use_distinct_signers_including_embedded(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(4), _create_block(5), _create_block(6)])
		address_type = TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value
		mosaic_type = TransactionType.ACCOUNT_MOSAIC_RESTRICTION.value
		operation_type = TransactionType.ACCOUNT_OPERATION_RESTRICTION.value
		aggregate_type = TransactionType.AGGREGATE_COMPLETE.value
		outside_signer = bytes.fromhex(ADDRESS4)
		database.upsert_transactions_for_height(4, [create_transaction_entry(
			4, 'below-boundary', type=address_type, type_name=TRANSACTION_TYPE_LABELS[address_type], signer_address=outside_signer)])
		aggregate_entry = create_transaction_entry(
			5, 'aggregate', type=aggregate_type, type_name=TRANSACTION_TYPE_LABELS[aggregate_type],
			signer_address=bytes.fromhex('98' + '66' * 23))
		database.upsert_transactions_for_height(5, [
			create_transaction_entry(
				5, 'at-boundary', type=address_type, type_name=TRANSACTION_TYPE_LABELS[address_type],
				signer_address=LOCK_RECIPIENT, target_address=outside_signer),
			aggregate_entry,
			create_transaction_entry(
				5, 'embedded', is_embedded=True, aggregate_hash=aggregate_entry['hash'],
				type=mosaic_type, type_name=TRANSACTION_TYPE_LABELS[mosaic_type], signer_address=LOCK_OWNER)
		])
		database.upsert_transactions_for_height(6, [
			create_transaction_entry(
				6, 'above-boundary', type=operation_type, type_name=TRANSACTION_TYPE_LABELS[operation_type], signer_address=LOCK_OWNER_2),
			create_transaction_entry(
				6, 'repeat-signer', type=operation_type, type_name=TRANSACTION_TYPE_LABELS[operation_type], signer_address=LOCK_RECIPIENT)
		])

		# Act:
		addresses = database.get_confirmed_account_restriction_addresses_since(5)

		# Assert:
		self.assertEqual([LOCK_OWNER, LOCK_OWNER_2, LOCK_RECIPIENT], addresses)
		self.assertTrue(all(isinstance(address, bytes) for address in addresses))

	def test_repair_rollback_deletes_account_restrictions_at_or_above_fork_height(self):
		# Arrange:
		database = self._create_database()
		kept_row = self._seed_account_restriction(database, LOCK_OWNER, observed_height=1)
		self._seed_account_restriction(database, LOCK_OWNER_2, observed_height=2)
		self._seed_account_restriction(database, LOCK_RECIPIENT, observed_height=3)

		# Act:
		database.repair_rollback_from_height(
			2, _create_sync_state(status='repairing', last_synced_height=1), RollbackRefreshEntries())

		# Assert:
		self.assertEqual([kept_row], fetch_account_restriction_rows(database))

	def test_repair_rollback_applies_account_restriction_deletion_before_fork_height(self):
		# Arrange: the row survives height-based deletion, so only the refresh entry can remove it.
		database = self._create_database()
		self._seed_account_restriction(database, LOCK_OWNER, observed_height=1)
		kept_row = self._seed_account_restriction(database, LOCK_OWNER_2, observed_height=1)
		entries = RollbackRefreshEntries(account_restriction_entries=[{'address': LOCK_OWNER, 'row': None}])

		# Act:
		database.repair_rollback_from_height(2, _create_sync_state(status='repairing', last_synced_height=1), entries)

		# Assert:
		self.assertEqual([kept_row], fetch_account_restriction_rows(database))

	def test_repair_rollback_restores_observations_and_current_state_when_commit_fails(self):
		# Arrange:
		database = self._create_database()
		database.upsert_blocks([_create_block(1), _create_block(2)])
		database.upsert_sync_state(_create_sync_state(chain_height=2, finalized_height=1, last_synced_height=2))
		database.record_sync_observation(1, 1, 5, 1)
		database.record_sync_observation(2, 2, 6, 1)
		shared_rules = [{'restrictionFlags': AccountRestrictionFlags.MOSAIC_ID.value, 'values': [RESTRICTION_MOSAIC_ID]}]
		self._seed_account_restriction(database, LOCK_OWNER_2, restrictions=shared_rules)
		self._seed_account_restriction(database, LOCK_OWNER, observed_height=2, restrictions=[{
			'restrictionFlags': AccountRestrictionFlags.MOSAIC_ID.value, 'values': ['133344558899AABB']
		}])
		database.upsert_hash_lock(_create_hash_lock_row(observed_height=2))
		secret_key = create_secret_lock_search_key(LOCK_OWNER, LOCK_RECIPIENT, LOCK_SECRET, 'hash160')
		database.replace_secret_locks(secret_key, [_create_secret_lock_row(observed_height=2)])
		mosaic_key = MosaicRestrictionKey(MosaicRestrictionEntryType.GLOBAL, RESTRICTION_MOSAIC_ID, None)
		database.replace_mosaic_restrictions(mosaic_key, [
			_create_mosaic_restriction_row(entry_type=MosaicRestrictionEntryType.GLOBAL, observed_height=2)])

		# Force an actual PostgreSQL commit failure after all repair writes, including the sync-state update.
		with database.connection, database.connection.cursor() as cursor:
			cursor.execute(
				'''
				ALTER TABLE symbol_account_restrictions ADD CONSTRAINT test_account_restrictions_deferred_unique
					UNIQUE (restrictions) DEFERRABLE INITIALLY DEFERRED
				''')

		state_tables = (
			'symbol_blocks', 'symbol_sync_state', 'symbol_sync_observations', 'symbol_account_restrictions', 'symbol_mosaic_restrictions',
			'symbol_hash_locks', 'symbol_secret_locks'
		)
		before_state = self._fetch_table_state(database, state_tables)
		duplicate_item = create_account_restriction_item(LOCK_OWNER, shared_rules)
		refresh_entries = RollbackRefreshEntries(
			hash_lock_entries=[{'row': _create_hash_lock_row(observed_height=1, status='used')}],
			secret_lock_entries=[{'key': secret_key, 'rows': [_create_secret_lock_row(observed_height=1, status='used')]}],
			mosaic_restriction_entries=[{'key': mosaic_key, 'rows': [_create_mosaic_restriction_row(
				entry_type=MosaicRestrictionEntryType.GLOBAL, composite_hash=RESTRICTION_HASH_2)]}],
			account_restriction_entries=[{'address': LOCK_OWNER, 'row': create_expected_restriction_row(
				LOCK_OWNER, duplicate_item, 1)}])

		# Act:
		with self.assertRaises(errors.lookup(errorcodes.UNIQUE_VIOLATION)) as error:
			database.repair_rollback_from_height(
				2, _create_sync_state(status='repairing', chain_height=2, finalized_height=1, last_synced_height=1),
				refresh_entries, observation=(1, 1, 7, 1))

		# Assert:
		self.assertEqual('test_account_restrictions_deferred_unique', error.exception.diag.constraint_name)
		self.assertEqual(before_state, self._fetch_table_state(database, state_tables))

	def test_create_tables_creates_symbol_node_columns_and_nullability(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		with database.connection.cursor() as cursor:
			cursor.execute('''
				SELECT column_name, data_type, is_nullable
				FROM information_schema.columns
				WHERE table_schema = 'public' AND table_name = 'symbol_nodes'
				ORDER BY ordinal_position
			''')
			self.assertEqual([
				('list_order', 'integer', 'NO'),
				('main_public_key', 'bytea', 'NO'),
				('node_public_key', 'bytea', 'YES'),
				('endpoint', 'character varying', 'NO'),
				('name', 'character varying', 'NO'),
				('version', 'character varying', 'NO'),
				('height', 'bigint', 'NO'),
				('finalized_height', 'bigint', 'NO'),
				('balance', 'numeric', 'NO'),
				('roles', 'smallint', 'NO'),
				('is_healthy', 'boolean', 'YES'),
				('is_ssl_enabled', 'boolean', 'YES'),
				('rest_version', 'character varying', 'YES'),
				('synced_at', 'timestamp without time zone', 'NO')
			], cursor.fetchall())

	def test_create_tables_creates_only_symbol_nodes_primary_key_index(self):
		# Arrange:
		database = self._create_uninitialized_database()

		# Act:
		database.create_tables()

		# Assert:
		with database.connection.cursor() as cursor:
			cursor.execute('''
				SELECT pg_get_indexdef(indexrelid), indisprimary
				FROM pg_index
				WHERE indrelid = 'public.symbol_nodes'::regclass
			''')
			self.assertEqual([
				('CREATE UNIQUE INDEX symbol_nodes_pkey ON public.symbol_nodes USING btree (list_order)', True)
			], cursor.fetchall())

	def test_replace_nodes_round_trips_all_columns_when_table_is_empty(self):
		# Arrange: both rows use the same main public key.
		database = self._create_database()
		node_rows = [
			_create_node_row(0),
			_create_node_row(
				1, name='api-node', endpoint='', roles=2, balance=Decimal('0'),
				node_public_key=None, is_healthy=None, is_ssl_enabled=None, rest_version=None)
		]
		expected_rows = copy.deepcopy(node_rows)

		# Act:
		database.replace_nodes(node_rows)

		# Assert:
		self.assertEqual(expected_rows, _fetch_node_rows(database))

	@staticmethod
	def _wait_for_node_writer_lock(reader, waiter_pid):
		deadline = time.monotonic() + 5
		with reader.connection.cursor() as cursor:
			while time.monotonic() < deadline:
				cursor.execute('''
					SELECT pg_blocking_pids(pid)
					FROM pg_locks
					WHERE pid = %s AND relation = 'symbol_nodes'::regclass
						AND mode = 'ExclusiveLock' AND NOT granted
				''', (waiter_pid,))
				result = cursor.fetchone()
				if result:
					return result[0]

				threading.Event().wait(0.01)

		raise AssertionError('node snapshot writer never waited for the table lock')

	def _assert_replace_nodes_serializes_writers(self, commit_error=None):
		# Arrange:
		reader = self._create_database()
		first_writer = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		second_writer = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		reader.replace_nodes([_create_node_row(0, name='previous')])
		final_rows = [_create_node_row(0, name='second replacement')]
		for database in (reader, first_writer, second_writer):
			with database.connection.cursor() as cursor:
				cursor.execute("SET statement_timeout = '15s'")

			database.connection.commit()

		first_pid = first_writer.connection.get_backend_pid()
		second_pid = second_writer.connection.get_backend_pid()
		commit_started = threading.Event()
		release_commit = threading.Event()
		if commit_error is not None:
			first_writer.connection = FailingCommitConnection(first_writer.connection)

		first_writer.connection = PausingCommitConnection(first_writer.connection, commit_started, release_commit)

		# Act: pause the first writer just before commit, then start another writer.
		with ThreadPoolExecutor(max_workers=2) as workers:
			first_write = workers.submit(first_writer.replace_nodes, [_create_node_row(0, name='first replacement')])
			try:
				self.assertTrue(commit_started.wait(5), 'first node snapshot writer did not reach commit')
				second_write = workers.submit(second_writer.replace_nodes, copy.deepcopy(final_rows))

				# Assert: PostgreSQL reports the second writer blocked while the reader still sees the previous snapshot.
				self.assertEqual([first_pid], self._wait_for_node_writer_lock(reader, second_pid))
				self.assertEqual([_create_node_row(0, name='previous')], _fetch_node_rows(reader))
			finally:
				release_commit.set()

			with commit_error or nullcontext():
				first_write.result(timeout=5)

			second_write.result(timeout=5)

		self.assertEqual(final_rows, _fetch_node_rows(reader))

	def test_replace_nodes_releases_waiting_writer_after_commit(self):
		self._assert_replace_nodes_serializes_writers()

	def test_replace_nodes_releases_waiting_writer_after_rollback(self):
		self._assert_replace_nodes_serializes_writers(self.assertRaisesRegex(RuntimeError, '^commit failed$'))

	def test_replace_nodes_removes_previous_rows_when_replacing_with_fewer_rows(self):
		# Arrange:
		database = self._create_database()
		database.replace_nodes([_create_node_row(0), _create_node_row(1), _create_node_row(2)])
		replacement_rows = [_create_node_row(0, name='new peer'), _create_node_row(1, name='new API')]
		expected_rows = copy.deepcopy(replacement_rows)

		# Act:
		database.replace_nodes(replacement_rows)

		# Assert:
		self.assertEqual(expected_rows, _fetch_node_rows(database))

	def test_replace_nodes_removes_previous_rows_when_replacement_is_empty(self):
		# Arrange:
		database = self._create_database()
		database.replace_nodes([_create_node_row(0)])

		# Act:
		database.replace_nodes([])

		# Assert:
		self.assertEqual([], _fetch_node_rows(database))

	def test_replace_nodes_preserves_previous_snapshot_when_later_bulk_insert_fails(self):
		# Arrange: the duplicate list order follows the first 100-row bulk insert page.
		database = self._create_database()
		previous_rows = [_create_node_row(0), _create_node_row(1)]
		expected_rows = copy.deepcopy(previous_rows)
		database.replace_nodes(previous_rows)
		replacement_rows = [_create_node_row(list_order, name='replacement') for list_order in range(100)]
		replacement_rows.append(_create_node_row(0, name='duplicate order'))

		# Act / Assert:
		with self.assertRaises(errors.lookup(errorcodes.UNIQUE_VIOLATION)):
			database.replace_nodes(replacement_rows)

		# Assert:
		self.assertEqual(expected_rows, _fetch_node_rows(database))

	def test_replace_nodes_publishes_snapshot_while_another_connection_holds_workflow_lock(self):
		# Arrange:
		database = self._create_database()
		lock_owner = self.exit_stack.enter_context(SymbolDatabase(self.db_config))
		node_rows = [_create_node_row(0)]
		expected_rows = copy.deepcopy(node_rows)

		# Act:
		with lock_owner.workflow_lock():
			database.replace_nodes(node_rows)

		# Assert:
		self.assertEqual(expected_rows, _fetch_node_rows(database))
