# pylint: disable=too-many-lines  # Namespace REST data access remains owned by this database facade.
import re
from collections import namedtuple
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from enum import Enum

from common.symbol.NativeMosaic import normalize_mosaic_id
from symbolchain.sc import AccountRestrictionFlags
from symbolchain.symbol.IdGenerator import is_mosaic_alias
from symbolchain.symbol.Network import Address
from zenlog import log

from rest.model.common import TRANSACTION_STATISTICS_CHECKPOINT_INTERVAL
from rest.model.symbol.Block import BLOCK_STATISTICS_WINDOW, SymbolBlockView
from rest.model.symbol.format import MOSAIC_ID_PATTERN
from rest.model.symbol.Mosaic import SymbolMosaicView
from rest.model.symbol.MosaicRestriction import MosaicRestrictionEntryType
from rest.model.symbol.Namespace import SymbolNamespaceView
from rest.model.symbol.TransactionView import (
	AGGREGATE_TYPES,
	TransactionMosaicRecord,
	create_confirmed_record,
	create_unconfirmed_record,
	resolve_transaction_mosaics
)
from rest.model.symbol.validation import SymbolDataInvalid

from .DatabaseConnection import DatabaseConnectionPool
from .SymbolDatabaseCommon import SymbolDataUnavailable, bytes_or_none, is_non_public_state, try_get_readable_height
from .SymbolTransactionDetail import SymbolTransactionDetailMixin

AGGREGATE_TYPE_IDS = tuple(transaction_type.value for transaction_type in AGGREGATE_TYPES)

BLOCK_COLUMNS = '''
	height,
	hash,
	previous_hash,
	timestamp,
	network_timestamp,
	total_fee,
	total_transactions_count,
	statements_count,
	difficulty,
	fee_multiplier,
	block_type,
	signer_address,
	beneficiary_address,
	signature,
	size,
	proof_gamma,
	proof_verification_hash,
	proof_scalar,
	state_hash,
	transactions_hash,
	receipts_hash,
	state_hash_sub_cache_roots,
	voting_eligible_accounts_count,
	harvesting_eligible_accounts_count,
	total_voting_balance,
	previous_importance_block_hash,
	block_reward,
	transactions_count
'''

MOSAIC_COLUMNS = '''
	mosaic_id,
	owner_address,
	start_height,
	expiration_height,
	duration,
	supply,
	divisibility,
	supply_mutable,
	transferable,
	restrictable,
	revokable,
	alias_names
'''

NODE_COLUMNS = (
	'list_order, main_public_key, node_public_key, endpoint, name, version, height, finalized_height, '
	'balance, roles, is_healthy, is_ssl_enabled, rest_version'
)

TRANSACTION_COLUMNS = ', '.join(f'transactions.{column}' for column in (
	'id',
	'hash',
	'is_embedded',
	'aggregate_hash',
	'embedded_index',
	'height',
	'type',
	'signer_address',
	'recipient_address',
	'effective_fee',
	'timestamp',
	'message_type',
	'message_payload',
	'deadline',
	'size',
	'body',
))

SYMBOL_ID_PATTERN = re.compile(r'[0-9A-Fa-f]{16}', re.ASCII)

SYNC_STATE_COLUMNS = [
	'status',
	'chain_height',
	'finalized_height',
	'finalized_hash',
	'finalized_epoch',
	'finalized_point',
	'last_synced_height',
	'last_synced_block_hash',
	'dirty_state_from_height',
	'updated_at'
]
TRANSACTION_STATISTICS_WINDOW = 240
TransactionStatisticsHead = namedtuple(
	'TransactionStatisticsHead', ['height', 'timestamp', 'block_hash', 'published_hash', 'updated_at', 'finalized_height'])
TransactionStatisticsCheckpoint = namedtuple('TransactionStatisticsCheckpoint', ['height', 'block_hash', 'timestamp'])
MetadataQuery = namedtuple('MetadataQuery', ['kind', 'target', 'metadata_type', 'limit', 'offset'])
METADATA_PARENT_QUERIES = {
	'account': ('symbol_accounts', 'address', 'last_seen_height'),
	'mosaic': ('symbol_mosaics', 'mosaic_id', 'updated_at_height, start_height'),
	'namespace': ('symbol_namespaces', 'namespace_id', 'updated_at_height, start_height')
}
ReceiptQuery = namedtuple(
	'ReceiptQuery',
	['limit', 'offset', 'height', 'receipt_group', 'receipt_type', 'included_receipt_types', 'target_address', 'sender_address'],
	defaults=(10, 0, None, None, None, (), None, None))
ReceiptRecord = namedtuple(
	'ReceiptRecord',
	['height', 'receipt_type', 'receipt_group', 'version', 'sender_address', 'recipient_address', 'target_address',
		'mosaic_id', 'amount', 'artifact_id', 'mosaic_divisibility'])


class SymbolMosaicAliasNotFound(RuntimeError):
	"""Raised when a requested current Mosaic alias cannot be resolved."""


class AccountSortField(str, Enum):
	"""Canonical ordering fields for the Symbol account list."""

	ID = 'ID'
	IMPORTANCE = 'IMPORTANCE'
	BALANCE = 'BALANCE'
	HEIGHT = 'HEIGHT'


class SortOrder(str, Enum):
	ASC = 'ASC'
	DESC = 'DESC'


AccountHarvestQuery = namedtuple('AccountHarvestQuery', ['address', 'limit', 'offset', 'sort', 'is_rewarded_only'])
AccountHarvestRecord = namedtuple('AccountHarvestRecord', ['height', 'timestamp', 'amount'])
TransactionQuery = namedtuple(
	'TransactionQuery',
	['limit', 'offset', 'height', 'transaction_types', 'address', 'signer_public_key', 'recipient_address',
		'transfer_mosaic_id', 'sender_address'],
	defaults=(10, 0, None, (), None, None, None, None, None))
TransactionStatisticsRecord = namedtuple(
	'TransactionStatisticsRecord', ['total', 'last30_day', 'last24_hours', 'average_per_block'])
TransactionRangeRecord = namedtuple('TransactionRangeRecord', ['period', 'total_transactions'])
NamespaceQuery = namedtuple(
	'NamespaceQuery',
	['limit', 'offset', 'sort', 'alias_type', 'registration_type', 'owner_address'],
	defaults=(10, 0, SortOrder.DESC, None, None, None))
MosaicRestrictionQuery = namedtuple(
	'MosaicRestrictionQuery', ['limit', 'offset', 'mosaic_id', 'target_address', 'entry_type', 'should_check_parent'],
	defaults=(10, 0, None, None, None, False))
MosaicRestrictionRecord = namedtuple(
	'MosaicRestrictionRecord', ['composite_hash', 'mosaic_id', 'entry_type', 'target_address', 'restrictions'])
NamespaceMosaicGroupRecord = namedtuple('NamespaceMosaicGroupRecord', ['namespace_id', 'namespace_name', 'data'])
NamespaceDetailRecord = namedtuple('NamespaceDetailRecord', ['namespace', 'sub_namespaces', 'namespace_mosaics'])
BlockStatisticsRecord = namedtuple('BlockStatisticsRecord', ['height', 'timestamp', 'total_fee', 'difficulty'])
NodeRecord = namedtuple('NodeRecord', NODE_COLUMNS)
AccountRecord = namedtuple(
	'AccountRecord',
	['address', 'public_key', 'account_type', 'address_height', 'importance_percentage', 'linked_public_key',
		'node_public_key', 'vrf_public_key', 'voting_public_keys', 'activity_buckets', 'finalized_epoch', 'alias_names',
		'mosaics', 'multisig', 'restriction'], defaults=(None, None))
AccountRestrictionRecord = namedtuple('AccountRestrictionRecord', ['rules', 'mosaic_alias_names'])
AccountListQuery = namedtuple(
	'AccountListQuery', ['sort_field', 'mosaic_id', 'limit', 'offset', 'is_harvesting'], defaults=(False,))
AccountListRecord = namedtuple(
	'AccountListRecord',
	['address', 'public_key', 'account_type', 'importance_percentage', 'balance_mosaic_id', 'namespaces', 'mosaics',
		'is_harvesting_active', 'multisig'], defaults=(False, None))
MosaicRecord = namedtuple(
	'MosaicRecord',
	['mosaic_id', 'amount', 'metadata_mosaic_id', 'divisibility', 'owner_address', 'alias_names'])
MultisigRecord = namedtuple(
	'MultisigRecord', ['min_approval', 'min_removal', 'cosignatory_addresses', 'multisig_addresses'])
AccountListPageContext = namedtuple(
	'AccountListPageContext', ['last_synced_height', 'now', 'harvesting_active_window_days'])
AccountListEnrichment = namedtuple(
	'AccountListEnrichment', ['display_relations', 'harvesting_by_address', 'multisig_rows'])
AccountStatisticsRecord = namedtuple(
	'AccountStatisticsRecord',
	['total', 'harvesting', 'eligible_for_harvesting', 'harvesting_eligible', 'total_importance', 'top_accounts'])
AccountSnapshotStatisticsRecord = namedtuple(
	'AccountSnapshotStatisticsRecord', ['total', 'eligible_for_harvesting', 'total_importance', 'top_accounts'])


def _address(value):
	return str(Address(bytes(value)))


def _restriction_mosaic_ids(rules):
	if not isinstance(rules, list):
		return set()

	mosaic_ids = set()
	for rule in rules:
		if not isinstance(rule, dict):
			continue

		flags = rule.get('restrictionFlags')
		if isinstance(flags, bool) or not isinstance(flags, int):
			continue

		if flags & ~AccountRestrictionFlags.BLOCK.value != AccountRestrictionFlags.MOSAIC_ID.value:
			continue

		values = rule.get('values')
		if not isinstance(values, list):
			continue

		for value in values:
			if isinstance(value, str):
				mosaic_id = value.upper()
				if MOSAIC_ID_PATTERN.fullmatch(mosaic_id):
					mosaic_ids.add(mosaic_id)

	return mosaic_ids


def _is_generic_page_range_unavailable(sync_state):
	"""Returns whether an unbounded page query can have an unsafe boundary."""

	dirty_state_from_height = sync_state['dirty_state_from_height']
	if dirty_state_from_height is None:
		return sync_state['status'] == 'repairing'

	return dirty_state_from_height <= sync_state['last_synced_height']


def _create_sync_state(columns, result):
	if not result:
		return None

	return dict(zip(columns, result))


def _create_node_record(row):
	list_order, main_public_key, node_public_key, *node_fields = row
	return NodeRecord(list_order, bytes(main_public_key), None if node_public_key is None else bytes(node_public_key), *node_fields)


# Symbol REST queries share this pool and its snapshot helpers.
class SymbolDatabase(SymbolTransactionDetailMixin, DatabaseConnectionPool):  # pylint: disable=too-many-public-methods
	"""Database access for Symbol Explorer data."""

	def __init__(self, db_config, native_mosaic_info=None, clock=None):
		"""Creates a Symbol database accessor with optional native mosaic information."""

		super().__init__(db_config)
		self.native_mosaic_info = native_mosaic_info
		self._clock = clock or (lambda: datetime.now(timezone.utc))
		self._is_closed = False

	def __enter__(self):
		"""Returns this database while its connection pool is managed by a context."""

		return self

	def __exit__(self, exception_type, _exception, _traceback):
		"""Closes the pool, preserving an active exception if ordinary cleanup fails."""

		try:
			self.close()
		except Exception as close_error:  # pylint: disable=broad-exception-caught
			if exception_type is None:
				raise

			log.error(f'Failed to close Symbol database after an operation failure: {close_error}')

	def close(self):
		"""Closes all connections owned by this Symbol database."""

		if self._is_closed:
			return

		self._pool.closeall()
		self._is_closed = True

	def check_connection(self):
		"""Checks whether the configured Symbol database is reachable and initialized."""

		return self.try_get_sync_state() is not None

	def try_get_sync_state(self):
		"""Gets the singleton Symbol sync state."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				return self._fetch_sync_state(cursor)

	def get_block(self, height):
		"""Gets a Symbol block by height."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				readable_height = try_get_readable_height(sync_state)
				if readable_height is None:
					raise SymbolDataUnavailable('Symbol block data is unavailable')
				if height > readable_height:
					# Clean state returns None outside the published range, so HTTP returns 404.
					# Dirty or repairing state raises because it cannot be safely served, so HTTP returns 503.
					if is_non_public_state(sync_state):
						raise SymbolDataUnavailable('Symbol block data is unavailable')
					return None

				finalized_height = sync_state['finalized_height']
				cursor.execute(f'SELECT {BLOCK_COLUMNS} FROM symbol_blocks WHERE height = %s', (height,))
				result = cursor.fetchone()

				return self._create_block_view(result, finalized_height) if result else None

	def get_receipts(self, query):
		"""Gets a validated receipt page from one repeatable-read database snapshot."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				readable_height = try_get_readable_height(sync_state)
				if readable_height is None:
					raise SymbolDataUnavailable('Symbol receipt data is unavailable: sync state is unreadable')

				if query.height is not None:
					if query.height > readable_height:
						if is_non_public_state(sync_state):
							raise SymbolDataUnavailable(
								'Symbol receipt data is unavailable: requested height is above the readable height '
								'in dirty or repairing state')
						return None
					cursor.execute(
						'SELECT 1 FROM symbol_blocks WHERE height = %s AND height <= %s',
						(query.height, readable_height))
					if not cursor.fetchone():
						return None

				where_clauses = ['receipts.height <= sync_state.last_synced_height']
				parameters = []
				filters = [
					(query.height, 'receipts.height = %s'),
					(query.receipt_group, 'receipts.receipt_group = %s::symbol_receipt_group'),
					(query.receipt_type, 'receipts.receipt_type = %s::symbol_receipt_type'),
					(query.target_address, 'receipts.target_address = %s'),
					(query.sender_address, 'receipts.sender_address = %s'),
				]
				for value, clause in filters:
					if value is not None:
						where_clauses.append(clause)
						parameters.append(value)

				if query.included_receipt_types:
					where_clauses.append('receipts.receipt_type = ANY(%s::symbol_receipt_type[])')
					parameters.append(list(query.included_receipt_types))

				# Never filter dirty rows before OFFSET; unsafe generic pages are rejected below.
				cursor.execute(
					f'''
					SELECT
						receipts.height,
						receipts.receipt_type,
						receipts.receipt_group,
						receipts.version,
						receipts.sender_address,
						receipts.recipient_address,
						receipts.target_address,
						receipts.mosaic_id,
						receipts.amount,
						receipts.artifact_id,
						mosaics.divisibility
					FROM symbol_receipts AS receipts
					JOIN symbol_sync_state AS sync_state ON sync_state.id = 1
					LEFT JOIN symbol_mosaics AS mosaics ON mosaics.mosaic_id = receipts.mosaic_id
					WHERE {' AND '.join(where_clauses)}
					ORDER BY receipts.height DESC, receipts.id DESC
					LIMIT %s OFFSET %s
					''',
					(*parameters, query.limit, query.offset))
				results = [ReceiptRecord(*result) for result in cursor.fetchall()]

				if any(receipt.height > readable_height for receipt in results):
					raise SymbolDataUnavailable(
						'Symbol receipt data is unavailable: returned receipt row is above the readable height')
				if query.height is None and _is_generic_page_range_unavailable(sync_state):
					raise SymbolDataUnavailable(
						'Symbol receipt data is unavailable: unbounded receipt query range is unsafe')
				if is_non_public_state(sync_state) and self._requires_current_receipt_metadata(results):
					raise SymbolDataUnavailable(
						'Symbol receipt data is unavailable: non-native mosaic metadata is unsafe '
						'in dirty or repairing state')

				return results

	def _requires_current_receipt_metadata(self, receipts):
		"""Returns whether a receipt page depends on current non-native metadata."""

		for receipt in receipts:
			if receipt.mosaic_id is None:
				continue
			if self.native_mosaic_info and normalize_mosaic_id(receipt.mosaic_id) == self.native_mosaic_info.id:
				continue
			return True

		return False

	def get_transactions(self, query):
		"""Gets a confirmed transaction page and its display relations from one database snapshot."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				readable_height = try_get_readable_height(sync_state)
				if readable_height is None:
					raise SymbolDataUnavailable('Symbol transaction data is unavailable: sync state is unreadable')

				query = self._resolve_transfer_mosaic_id(cursor, query, sync_state)
				transaction_rows = self._fetch_transaction_rows(cursor, query, sync_state, readable_height)
				if not transaction_rows:
					return []

				return self._create_transaction_view_records(cursor, transaction_rows, sync_state)

	def get_transaction_statistics(self, cache=None, checkpoint_cache=None, checkpoint_interval=TRANSACTION_STATISTICS_CHECKPOINT_INTERVAL):
		"""Gets statistics, validating publication before cache lookup in the aggregation snapshot."""

		with self._read_snapshot() as cursor:
			head = self._fetch_transaction_statistics_head(cursor)
			if cache is None:
				return self._fetch_transaction_statistics(cursor, head, checkpoint_cache, checkpoint_interval)

			# The key and loader share this snapshot: a concurrent publication cannot label old totals with a new head.
			return cache.get_or_load(head, lambda: self._fetch_transaction_statistics(cursor, head, checkpoint_cache, checkpoint_interval))

	def _fetch_transaction_statistics(self, cursor, head, checkpoint_cache, checkpoint_interval):
		"""Aggregates totals and the latest block average independently within the published bounds."""

		checkpoint = self._fetch_transaction_statistics_checkpoint(cursor, head, checkpoint_interval)
		prefix_height = 0
		prefix_total = 0
		if checkpoint is not None:
			prefix_height = checkpoint.height
			if checkpoint_cache is None:
				prefix_total = self._fetch_transaction_total_through(cursor, prefix_height)
			else:
				prefix_total = checkpoint_cache.get_or_load(
					('total', prefix_height, checkpoint.block_hash), lambda: self._fetch_transaction_total_through(cursor, prefix_height))

		# Block timestamps increase with height, so the first block by timestamp bounds each height range.
		# The timestamp predicates still define each window.
		cursor.execute(
			'''
			SELECT
				(SELECT COALESCE(SUM(total_transactions_count), 0)::bigint
					FROM symbol_blocks WHERE height > %(prefix_height)s AND height <= %(height)s) AS tail_total,
				(SELECT COALESCE(SUM(total_transactions_count), 0)::bigint
					FROM symbol_blocks
					WHERE height >= (
							SELECT height FROM symbol_blocks
							WHERE timestamp > %(timestamp)s::timestamp - %(days30)s
								AND height <= %(height)s
							ORDER BY timestamp LIMIT 1)
						AND height <= %(height)s
						AND timestamp > %(timestamp)s::timestamp - %(days30)s
						AND timestamp <= %(timestamp)s) AS last30_day,
				(SELECT COALESCE(SUM(total_transactions_count), 0)::bigint
					FROM symbol_blocks
					WHERE height >= (
							SELECT height FROM symbol_blocks
							WHERE timestamp > %(timestamp)s::timestamp - %(hours24)s
								AND height <= %(height)s
							ORDER BY timestamp LIMIT 1)
						AND height <= %(height)s
						AND timestamp > %(timestamp)s::timestamp - %(hours24)s
						AND timestamp <= %(timestamp)s) AS last24_hours,
				(SELECT COALESCE(AVG(transactions_count)::double precision, 0.0)
					FROM (SELECT transactions_count FROM symbol_blocks WHERE height <= %(height)s
						ORDER BY height DESC LIMIT %(window)s) AS latest_blocks) AS average_per_block
			''',
			{
				'prefix_height': prefix_height,
				'height': head.height,
				'timestamp': head.timestamp,
				'days30': timedelta(days=30),
				'hours24': timedelta(hours=24),
				'window': TRANSACTION_STATISTICS_WINDOW
			})
		tail_total, last30_day, last24_hours, average_per_block = cursor.fetchone()
		return TransactionStatisticsRecord(prefix_total + tail_total, last30_day, last24_hours, average_per_block)

	@staticmethod
	def _fetch_transaction_total_through(cursor, height):
		"""Sums transaction counts including embedded transactions through the given height."""

		cursor.execute('SELECT COALESCE(SUM(total_transactions_count), 0)::bigint FROM symbol_blocks WHERE height <= %s', (height,))
		return cursor.fetchone()[0]

	# Keep the snapshot, checkpoint and bucket boundaries explicit while loading both parts.
	def get_transaction_statistics_range(  # pylint: disable=too-many-locals
		self, start_date, end_date, period_type, cache=None, checkpoint_interval=TRANSACTION_STATISTICS_CHECKPOINT_INTERVAL):
		"""Aggregates existing blocks in the requested period and published snapshot."""

		if period_type not in ('DAY', 'MONTH'):
			raise ValueError('Invalid transaction statistics period')

		period_format = 'YYYY-MM-DD' if period_type == 'DAY' else 'YYYY-MM'
		with self._read_snapshot() as cursor:
			head = self._fetch_transaction_statistics_head(cursor)
			checkpoint = self._fetch_transaction_statistics_checkpoint(cursor, head, checkpoint_interval)
			range_start = datetime.combine(start_date, time.min)
			effective_end_date = min(end_date, head.timestamp.date())
			range_end = datetime.combine(effective_end_date + timedelta(days=1), time.min)
			if range_start >= range_end:
				return []

			cutoff = None
			if checkpoint is not None:
				bucket_date = checkpoint.timestamp.date()
				if period_type == 'MONTH':
					bucket_date = bucket_date.replace(day=1)

				cutoff = max(range_start, min(datetime.combine(bucket_date, time.min), range_end))

			closed_rows = []
			if cutoff is not None and cutoff > range_start:
				def load_closed_rows():
					return self._fetch_transaction_range_rows(
						cursor, period_type, period_format, range_start, cutoff, checkpoint.height, checkpoint.timestamp)

				if cache is None:
					closed_rows = load_closed_rows()
				else:
					closed_rows = cache.get_or_load(
						('range', period_type, range_start, cutoff, checkpoint.height, checkpoint.block_hash), load_closed_rows)

			open_rows = []
			open_start = cutoff or range_start
			if open_start < range_end:
				open_rows = self._fetch_transaction_range_rows(
					cursor, period_type, period_format, open_start, range_end, head.height, head.timestamp)

			return closed_rows + open_rows

	# The bucket format, requested range and publication bounds are separate inputs to the query.
	@staticmethod
	def _fetch_transaction_range_rows(  # pylint: disable=too-many-arguments,too-many-positional-arguments
		cursor, period_type, period_format, from_timestamp, to_timestamp, max_height, max_timestamp):
		"""Groups top-level transaction counts by UTC day or month within the published bounds."""

		cursor.execute(
			'''
			SELECT to_char(date_trunc(%(period_type)s, timestamp), %(period_format)s),
				SUM(transactions_count)::bigint
			FROM symbol_blocks
			WHERE height >= COALESCE((
					SELECT height FROM symbol_blocks
					WHERE timestamp >= %(from_timestamp)s
						AND height <= %(max_height)s
					ORDER BY timestamp LIMIT 1), %(max_height)s + 1)
				AND height <= %(max_height)s
				AND timestamp >= %(from_timestamp)s
				AND timestamp < %(to_timestamp)s
				AND timestamp <= %(max_timestamp)s
			GROUP BY 1
			ORDER BY 1
			''',
			{
				'period_type': period_type,
				'period_format': period_format,
				'from_timestamp': from_timestamp,
				'to_timestamp': to_timestamp,
				'max_height': max_height,
				'max_timestamp': max_timestamp
			})
		return [TransactionRangeRecord(*row) for row in cursor.fetchall()]

	@contextmanager
	def _read_snapshot(self):
		"""Provides one read-only repeatable-read cursor and resets failed connections."""

		with self.connection() as connection:
			try:
				with connection.cursor() as cursor:
					self._start_read_transaction(cursor)
					cursor.execute('SET TRANSACTION READ ONLY')
					yield cursor
			except Exception:
				connection.rollback()
				raise
			connection.commit()

	def get_nodes(self):
		"""Returns the complete node snapshot in Nodewatch list order."""

		with self._read_snapshot() as cursor:
			cursor.execute(f'SELECT {NODE_COLUMNS} FROM symbol_nodes ORDER BY list_order')
			return [_create_node_record(row) for row in cursor.fetchall()]

	def get_node_count(self):
		"""Counts every row in the node snapshot."""

		with self._read_snapshot() as cursor:
			cursor.execute('SELECT COUNT(*) FROM symbol_nodes')
			return cursor.fetchone()[0]

	def try_get_mosaic_restrictions(self, query):
		"""Returns a restriction page, or None when a required parent is missing.

		An empty list indicates that the search succeeded without matching rows.
		"""

		with self._read_snapshot() as cursor:
			sync_state = self._fetch_sync_state(cursor)
			self._assert_current_state_readable(sync_state)
			published_height = sync_state['last_synced_height']
			if query.should_check_parent:
				cursor.execute('SELECT start_height, updated_at_height FROM symbol_mosaics WHERE mosaic_id = %s', (query.mosaic_id,))
				parent = cursor.fetchone()
				if parent is None:
					return None

				if parent[0] > published_height or parent[1] > published_height:
					raise SymbolDataUnavailable('Symbol mosaic restriction data is unavailable')

			clauses = ['updated_at_height <= %s']
			parameters = [published_height]
			for value, clause in (
				(query.mosaic_id, 'mosaic_id = %s'),
				(query.target_address, 'target_address = %s'),
				(query.entry_type.value if query.entry_type is not None else None, 'entry_type = %s')
			):
				if value is not None:
					clauses.append(clause)
					parameters.append(value)

			parameters.extend((query.limit, query.offset))
			where_clause = ' AND '.join(clauses)
			statement = (
				'SELECT composite_hash, mosaic_id, entry_type, target_address, restrictions FROM symbol_mosaic_restrictions '
				f'WHERE {where_clause} ORDER BY mosaic_id ASC, entry_type ASC, target_address ASC LIMIT %s OFFSET %s')
			cursor.execute(statement, parameters)
			return [
				MosaicRestrictionRecord(row[0], row[1], MosaicRestrictionEntryType(row[2]), *row[3:])
				for row in cursor.fetchall()
			]

	def _fetch_transaction_statistics_head(self, cursor):
		"""Returns the validated published head and revision used to identify cached statistics."""

		sync_state = self._fetch_sync_state(cursor)
		if not sync_state:
			raise SymbolDataUnavailable('Symbol transaction statistics are unavailable')

		if sync_state['status'] != 'healthy' or sync_state['dirty_state_from_height'] is not None:
			raise SymbolDataUnavailable('Symbol transaction statistics are unavailable')

		last_synced_height = sync_state['last_synced_height']
		if isinstance(last_synced_height, bool) or not isinstance(last_synced_height, int) or last_synced_height < 1:
			raise SymbolDataUnavailable('Symbol transaction statistics are unavailable')

		cursor.execute('SELECT timestamp, hash FROM symbol_blocks WHERE height = %s', (last_synced_height,))
		result = cursor.fetchone()
		if not result or not isinstance(result[0], datetime):
			raise SymbolDataUnavailable('Symbol transaction statistics are unavailable')

		# Include both block identity and publication revision, so same-height replacement and republishing miss the cache.
		return TransactionStatisticsHead(
			last_synced_height, result[0], bytes(result[1]),
			bytes(sync_state['last_synced_block_hash']) if sync_state['last_synced_block_hash'] is not None else None,
			sync_state['updated_at'], sync_state['finalized_height'])

	@staticmethod
	def _fetch_transaction_statistics_checkpoint(cursor, head, interval):
		"""Returns the latest finalized checkpoint within the published head, or None before the first checkpoint."""

		if head.finalized_height is None:
			return None

		checkpoint_height = (min(head.finalized_height, head.height) // interval) * interval
		if checkpoint_height < 1:
			return None

		cursor.execute('SELECT hash, timestamp FROM symbol_blocks WHERE height = %s', (checkpoint_height,))
		row = cursor.fetchone()
		if row is None:
			raise SymbolDataUnavailable('Symbol transaction statistics are unavailable')

		block_hash, timestamp = row
		return TransactionStatisticsCheckpoint(checkpoint_height, bytes(block_hash), timestamp)

	def try_get_account(self, address=None, public_key=None):
		"""Gets one current-state Symbol account and its detail relations."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				self._assert_account_state_readable(sync_state)
				lookup_column, lookup_value = ('address', address) if address is not None else ('public_key', public_key)
				cursor.execute(
					f'''SELECT address, public_key, account_type, address_height, importance_percentage,
							linked_public_key, node_public_key, vrf_public_key, voting_public_keys, activity_buckets
						FROM symbol_accounts WHERE {lookup_column} = %s''',
					(lookup_value,))
				account_row = cursor.fetchone()
				if not account_row:
					return None

				return self._fetch_account_record(cursor, account_row, sync_state['finalized_epoch'])

	def get_account_harvests(self, query):
		"""Gets a page of per-block harvest rewards from one repeatable-read snapshot."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				if try_get_readable_height(sync_state) is None:
					raise SymbolDataUnavailable('Symbol account harvest data is unavailable: sync state is unreadable')

				# Reject unsafe pages before OFFSET can be applied to a truncated range.
				if _is_generic_page_range_unavailable(sync_state):
					raise SymbolDataUnavailable('Symbol account harvest data is unavailable: unbounded query range is unsafe')

				sort = query.sort.value
				reward_condition = 'HAVING SUM(receipts.amount) > 0' if query.is_rewarded_only else ''
				cursor.execute(
					f'''
					SELECT page.height, blocks.timestamp, page.amount
					FROM (
						SELECT receipts.height, SUM(receipts.amount)::bigint AS amount
						FROM symbol_receipts AS receipts
						WHERE receipts.target_address = %s
							AND receipts.receipt_type = 'harvestFee'::symbol_receipt_type
							AND receipts.height <= %s
						GROUP BY receipts.height
						{reward_condition}
						ORDER BY receipts.height {sort}
						LIMIT %s OFFSET %s
					) AS page
					JOIN symbol_blocks AS blocks ON blocks.height = page.height
					ORDER BY page.height {sort}
					''',
					(query.address, sync_state['last_synced_height'], query.limit, query.offset))
				return [AccountHarvestRecord(*row) for row in cursor.fetchall()]

	# Named snapshot and enrichment values keep transaction ownership explicit in one method.
	def get_account_list(  # pylint: disable=too-many-locals
		self, query, max_age_seconds, harvesting_active_window_days, verification_cache=None):
		"""Gets a snapshot-backed Symbol account list and current display relations."""

		if self.native_mosaic_info is None:
			raise SymbolDataUnavailable('Symbol account list native mosaic is unavailable')

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				cursor.execute('SET TRANSACTION READ ONLY')
				sync_state = self._fetch_sync_state(cursor)
				self._assert_current_state_readable(sync_state)
				refresh_state = self._fetch_account_refresh_state(cursor)
				now = self._clock()
				now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
				run_id = self._assert_account_refresh_readable(refresh_state, max_age_seconds, now)
				scope = self._account_list_scope(query)
				# Verify the whole required scope on a cache miss, even when the requested page is empty.
				if scope is not None:
					self._verify_once(verification_cache, (run_id, scope), lambda: self._assert_account_list_ranks(cursor, run_id, scope))

				if query.sort_field == AccountSortField.HEIGHT:
					self._verify_once(verification_cache, (run_id, 'HEIGHT'), lambda: self._assert_account_list_height_population(cursor, run_id))

				page_members = self._fetch_account_list_page(
					cursor, run_id, query, AccountListPageContext(
						sync_state['last_synced_height'], now, harvesting_active_window_days))
				if not page_members:
					return []

				page_addresses = [address for address, _ in page_members]
				# pylint: disable-next=unnecessary-comprehension  # Keep the harvesting flag name explicit.
				harvesting_by_address = {address: is_harvesting_active for address, is_harvesting_active in page_members}
				account_rows = self._fetch_account_list_accounts(cursor, run_id, page_addresses)
				mosaic_rows = self._fetch_account_list_mosaics(cursor, run_id, page_addresses)
				namespaces, mosaic_aliases = self._fetch_account_list_aliases(
					cursor, page_addresses, tuple({row[1] for row in mosaic_rows}))
				multisig_rows = self._fetch_account_list_multisig(cursor, page_addresses)
				return self._create_account_list_records(
					query.mosaic_id or self.native_mosaic_info.id, page_addresses, account_rows, mosaic_rows,
					AccountListEnrichment((namespaces, mosaic_aliases), harvesting_by_address, multisig_rows))

	def get_account_statistics(self, max_age_seconds, harvesting_active_window_days, harvesting_balance_range, cache=None):
		"""Gets account statistics from one successful refresh run and read snapshot."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				cursor.execute('SET TRANSACTION READ ONLY')
				sync_state = self._fetch_sync_state(cursor)
				self._assert_current_state_readable(sync_state)
				refresh_state = self._fetch_account_refresh_state(cursor)
				now = self._clock()
				now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
				run_id = self._assert_account_refresh_readable(refresh_state, max_age_seconds, now)
				cutoff = now - timedelta(days=harvesting_active_window_days)
				cutoff = cutoff.replace(tzinfo=None)

				if cache is None:
					snapshot = self._fetch_account_snapshot_statistics(cursor, run_id, harvesting_balance_range)
				else:
					# The run ID comes from this read snapshot. Published rows are immutable, so reuse the aggregate
					# while the run is current and readable.
					snapshot = cache.get_or_load(
						(run_id, harvesting_balance_range),
						lambda: self._fetch_account_snapshot_statistics(cursor, run_id, harvesting_balance_range))

				harvesting, harvesting_eligible = self._fetch_account_harvesting_counts(
					cursor, run_id, cutoff, sync_state['last_synced_height'], harvesting_balance_range)
				return AccountStatisticsRecord(
					snapshot.total, harvesting, snapshot.eligible_for_harvesting, harvesting_eligible, snapshot.total_importance,
					snapshot.top_accounts)

	def _fetch_account_snapshot_statistics(self, cursor, run_id, harvesting_balance_range):
		cursor.execute(
			'''
			WITH snapshot AS (
				SELECT address, address_text, importance_percentage
				FROM symbol_account_refresh_accounts
				WHERE refresh_run_id = %s
			), classified AS (
				SELECT snapshot.importance_percentage,
					COALESCE(harvesting_mosaics.amount, 0) >= %s
						AND COALESCE(harvesting_mosaics.amount, 0) <= %s AS is_eligible
				FROM snapshot
				LEFT JOIN symbol_account_refresh_mosaics AS harvesting_mosaics
					ON harvesting_mosaics.refresh_run_id = %s
					AND harvesting_mosaics.address = snapshot.address
					AND harvesting_mosaics.mosaic_id = %s
			), statistics AS (
				SELECT COUNT(*) AS total,
					COUNT(*) FILTER (WHERE is_eligible) AS eligible_for_harvesting,
					COALESCE(SUM(importance_percentage), 0) AS total_importance
				FROM classified
			)
			SELECT statistics.*, top_accounts.importance_percentage, top_accounts.address_text
			FROM statistics
			LEFT JOIN LATERAL (
				SELECT importance_percentage, address_text, address
				FROM snapshot
				ORDER BY importance_percentage DESC, address ASC
				LIMIT 10
			) AS top_accounts ON TRUE
			ORDER BY top_accounts.importance_percentage DESC, top_accounts.address ASC
			''',
			(run_id, harvesting_balance_range.minimum_balance, harvesting_balance_range.maximum_balance, run_id, self.native_mosaic_info.id))
		rows = cursor.fetchall()
		top_accounts = tuple((row[3], row[4]) for row in rows if row[4] is not None)
		return AccountSnapshotStatisticsRecord(*rows[0][:3], top_accounts)

	def _fetch_account_harvesting_counts(self, cursor, run_id, cutoff, last_synced_height, harvesting_balance_range):
		cursor.execute(
			'''
			WITH active_beneficiaries AS MATERIALIZED (
				SELECT DISTINCT beneficiary_address
				FROM symbol_blocks
				WHERE timestamp >= %s
					AND height <= %s
			)
			SELECT COUNT(*),
				COUNT(*) FILTER (WHERE COALESCE(harvesting_mosaics.amount, 0) >= %s
					AND COALESCE(harvesting_mosaics.amount, 0) <= %s)
			FROM active_beneficiaries AS active
			JOIN symbol_account_refresh_accounts AS accounts
				ON accounts.refresh_run_id = %s
				AND accounts.address = active.beneficiary_address
			LEFT JOIN symbol_account_refresh_mosaics AS harvesting_mosaics
				ON harvesting_mosaics.refresh_run_id = %s
				AND harvesting_mosaics.address = accounts.address
				AND harvesting_mosaics.mosaic_id = %s
			''',
			(cutoff, last_synced_height, harvesting_balance_range.minimum_balance, harvesting_balance_range.maximum_balance, run_id, run_id,
				self.native_mosaic_info.id))
		return tuple(cursor.fetchone())

	@staticmethod
	def _fetch_account_refresh_state(cursor):
		cursor.execute(
			'''SELECT status, last_successful_run_id, last_completed_at, valid_run_id, height_ready_run_id
			FROM symbol_account_refresh_state WHERE id = 1''')
		row = cursor.fetchone()
		return dict(zip(('status', 'last_successful_run_id', 'last_completed_at', 'valid_run_id', 'height_ready_run_id'), row)) if row else None

	@staticmethod
	def _assert_account_refresh_readable(refresh_state, max_age_seconds, now):
		if not refresh_state or refresh_state['status'] not in ('healthy', 'refreshing'):
			raise SymbolDataUnavailable('Symbol account refresh data is unavailable')

		run_id = refresh_state['last_successful_run_id']
		completed_at = refresh_state['last_completed_at']
		if not isinstance(run_id, str) or not run_id or completed_at is None:
			raise SymbolDataUnavailable('Symbol account refresh data is unavailable')

		if refresh_state['valid_run_id'] != run_id or refresh_state['height_ready_run_id'] != run_id:
			raise SymbolDataUnavailable('Symbol account refresh data is unavailable')

		completed_at = completed_at.replace(tzinfo=timezone.utc) if completed_at.tzinfo is None else completed_at
		if (now - completed_at).total_seconds() > max_age_seconds:
			raise SymbolDataUnavailable('Symbol account refresh data is unavailable')

		return run_id

	def _account_list_scope(self, query):
		if query.sort_field in (AccountSortField.ID, AccountSortField.IMPORTANCE):
			return query.sort_field.value

		if query.sort_field == AccountSortField.BALANCE and query.mosaic_id == self.native_mosaic_info.id:
			return f'BALANCE:{query.mosaic_id}'

		# Custom balances read the same-run snapshot directly; custom ranks are not required.
		return None

	@staticmethod
	def _verify_once(verification_cache, key, verify):
		"""Runs a published-run check, remembering only checks that passed."""

		# Published ranks and heights are immutable: Puller completes them before publishing the run in one transaction.
		if verification_cache is None:
			verify()
			return

		verification_cache.get_or_load(key, lambda: verify() or True)

	@staticmethod
	def _assert_account_list_height_population(cursor, run_id):
		cursor.execute(
			'''SELECT EXISTS (SELECT 1 FROM symbol_account_refresh_accounts
			WHERE refresh_run_id = %s AND address_height < 0)''',
			(run_id,))
		if cursor.fetchone()[0]:
			raise SymbolDataUnavailable('Symbol account height data is unavailable')

	@staticmethod
	def _assert_account_list_ranks(cursor, run_id, scope):
		if scope == 'ID':
			expected_source = '''SELECT address, NULL::numeric AS value, NULL::varchar AS mosaic_id,
				row_number() OVER (ORDER BY account_search_order ASC, address ASC)-1 AS rank
				FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s'''
			parameters = (run_id,)
		elif scope == 'IMPORTANCE':
			expected_source = '''SELECT address, importance_percentage AS value, NULL::varchar AS mosaic_id,
				row_number() OVER (ORDER BY importance_percentage DESC, address ASC)-1 AS rank
				FROM symbol_account_refresh_accounts WHERE refresh_run_id = %s'''
			parameters = (run_id,)
		else:
			mosaic_id = scope.split(':', 1)[1]
			expected_source = '''SELECT address, amount::numeric AS value, mosaic_id,
				row_number() OVER (ORDER BY amount DESC, address ASC)-1 AS rank
				FROM symbol_account_refresh_mosaics
				WHERE refresh_run_id = %s AND mosaic_id = %s'''
			parameters = (run_id, mosaic_id)

		cursor.execute(
			f'''WITH expected AS ({expected_source}), actual AS (
				SELECT rank, address, sort_value_numeric AS value, mosaic_id
				FROM symbol_account_list_ranks WHERE refresh_run_id = %s AND rank_scope = %s)
			SELECT NOT EXISTS (
				SELECT 1 FROM expected e FULL OUTER JOIN actual a USING (rank)
				WHERE e.address IS DISTINCT FROM a.address
				OR e.value IS DISTINCT FROM a.value
				OR e.mosaic_id IS DISTINCT FROM a.mosaic_id)''',
			parameters + (run_id, scope))
		if not cursor.fetchone()[0]:
			raise SymbolDataUnavailable('Symbol account list ranks are unavailable')

	def _fetch_account_list_page(self, cursor, run_id, query, page_context):
		cutoff = page_context.now - timedelta(days=page_context.harvesting_active_window_days)
		cutoff = cutoff.replace(tzinfo=None) if cutoff.tzinfo is not None else cutoff
		harvesting_parameters = (cutoff, page_context.last_synced_height)

		if query.sort_field == AccountSortField.BALANCE and query.mosaic_id and query.mosaic_id != self.native_mosaic_info.id:
			page_columns = 'mosaics.address, mosaics.amount'
			source = '''FROM symbol_account_refresh_mosaics AS mosaics
				JOIN symbol_account_refresh_accounts AS accounts
					ON accounts.refresh_run_id = mosaics.refresh_run_id AND accounts.address = mosaics.address'''
			predicate = 'mosaics.refresh_run_id = %s AND mosaics.mosaic_id = %s'
			order_by = 'mosaics.amount DESC, mosaics.address ASC'
			page_order_by = 'page.amount DESC, page.address ASC'
			parameters = (run_id, query.mosaic_id)
		elif query.sort_field == AccountSortField.HEIGHT:
			page_columns = 'accounts.address, accounts.address_height'
			source = 'FROM symbol_account_refresh_accounts AS accounts'
			predicate = 'accounts.refresh_run_id = %s'
			order_by = 'accounts.address_height DESC NULLS LAST, accounts.address ASC'
			page_order_by = 'page.address_height DESC NULLS LAST, page.address ASC'
			parameters = (run_id,)
		else:
			scope = query.sort_field.value if query.sort_field != AccountSortField.BALANCE else f'BALANCE:{query.mosaic_id}'
			page_columns = 'ranks.address, ranks.rank'
			source = '''FROM symbol_account_list_ranks AS ranks
				JOIN symbol_account_refresh_accounts AS accounts
					ON accounts.refresh_run_id = ranks.refresh_run_id AND accounts.address = ranks.address'''
			predicate = 'ranks.refresh_run_id = %s AND ranks.rank_scope = %s'
			order_by = 'ranks.rank'
			page_order_by = 'page.rank'
			parameters = (run_id, scope)

		if query.is_harvesting:
			cursor.execute(
				f'''SELECT accounts.address, TRUE AS is_harvesting_active
				{source}
				WHERE {predicate}
					AND EXISTS (
						SELECT 1 FROM symbol_blocks AS blocks
						WHERE blocks.beneficiary_address = accounts.address
							AND blocks.timestamp >= %s
							AND blocks.height <= %s
					)
				ORDER BY {order_by}
				LIMIT %s OFFSET %s''',
				(*parameters, *harvesting_parameters, query.limit, query.offset))
		else:
			cursor.execute(
				f'''SELECT page.address, harvest.is_active IS NOT NULL AS is_harvesting_active
				FROM (
					SELECT {page_columns}
					{source}
					WHERE {predicate}
					ORDER BY {order_by}
					LIMIT %s OFFSET %s
				) AS page
				LEFT JOIN LATERAL (
					SELECT TRUE AS is_active
					FROM symbol_blocks AS blocks
					WHERE blocks.beneficiary_address = page.address
						AND blocks.timestamp >= %s
						AND blocks.height <= %s
					LIMIT 1
				) AS harvest ON TRUE
				ORDER BY {page_order_by}''',
				(*parameters, query.limit, query.offset, *harvesting_parameters))

		return [(bytes(row[0]), bool(row[1])) for row in cursor.fetchall()]

	@staticmethod
	def _fetch_account_list_accounts(cursor, run_id, addresses):
		cursor.execute(
			'''SELECT address, public_key, account_type, importance_percentage
			FROM symbol_account_refresh_accounts
			WHERE refresh_run_id = %s AND address = ANY(%s::bytea[])''',
			(run_id, addresses))
		return {bytes(row[0]): (bytes(row[1]) if row[1] is not None else None, *row[2:]) for row in cursor.fetchall()}

	@staticmethod
	def _fetch_account_list_mosaics(cursor, run_id, addresses):
		cursor.execute(
			'''SELECT snapshot.address, snapshot.mosaic_id, snapshot.amount,
				mosaic.mosaic_id, mosaic.divisibility, mosaic.owner_address
			FROM symbol_account_refresh_mosaics AS snapshot
			LEFT JOIN symbol_mosaics AS mosaic ON mosaic.mosaic_id = snapshot.mosaic_id
			WHERE snapshot.refresh_run_id = %s AND snapshot.address = ANY(%s::bytea[])
			ORDER BY snapshot.address ASC, snapshot.mosaic_id ASC''',
			(run_id, addresses))
		return [(bytes(row[0]), *row[1:5], bytes(row[5]) if row[5] is not None else None) for row in cursor.fetchall()]

	@staticmethod
	def _fetch_account_list_multisig(cursor, addresses):
		cursor.execute(
			'''SELECT address, min_approval, min_removal, cosignatory_addresses, multisig_addresses
			FROM symbol_multisig WHERE address = ANY(%s::bytea[])''',
			(addresses,))
		return {
			bytes(row[0]): MultisigRecord(*row[1:])
			for row in cursor.fetchall()
		}

	def _fetch_account_list_aliases(self, cursor, addresses, mosaic_ids):
		for address in addresses:
			if len(address) != Address.SIZE:
				raise SymbolDataInvalid('accounts.address', 'invalid byte length')

		address_texts = [str(Address(address)) for address in addresses]
		return self._fetch_alias_names(cursor, address_texts, mosaic_ids)

	@staticmethod
	def _fetch_alias_names(cursor, account_ids, mosaic_ids):
		"""Reads account and Mosaic aliases together from the caller's database snapshot."""

		account_aliases = {account_id: [] for account_id in account_ids}
		mosaic_aliases = {mosaic_id: [] for mosaic_id in mosaic_ids}

		cursor.execute(
			'''SELECT artifact_type, artifact_id, name FROM symbol_alias_names
			WHERE (artifact_type = 'account' AND artifact_id = ANY(%s::varchar[]))
				OR (artifact_type = 'mosaic' AND artifact_id = ANY(%s::varchar[]))
			ORDER BY artifact_type ASC, artifact_id ASC, name ASC''',
			(list(account_ids), list(mosaic_ids)))
		for artifact_type, artifact_id, name in cursor.fetchall():
			aliases = account_aliases if artifact_type == 'account' else mosaic_aliases
			aliases[artifact_id].append(name)
		return account_aliases, mosaic_aliases

	@staticmethod
	def _create_account_list_records(balance_mosaic_id, addresses, account_rows, mosaic_rows, enrichment):
		namespaces, mosaic_aliases = enrichment.display_relations
		mosaics_by_address = {address: [] for address in addresses}
		for row in mosaic_rows:
			mosaics_by_address[row[0]].append(MosaicRecord(*row[1:], tuple(mosaic_aliases.get(row[1], ()))))

		return [AccountListRecord(
			address, *account_rows[address], balance_mosaic_id,
			tuple(namespaces.get(str(Address(address)), ())), tuple(mosaics_by_address[address]),
			enrichment.harvesting_by_address[address], enrichment.multisig_rows.get(address)) for address in addresses]

	@staticmethod
	def _assert_current_state_readable(sync_state):
		if not sync_state or sync_state.get('status') != 'healthy':
			raise SymbolDataUnavailable('Symbol account data is unavailable')

		last_synced_height = sync_state.get('last_synced_height')
		if isinstance(last_synced_height, bool) or not isinstance(last_synced_height, int) or last_synced_height < 1:
			raise SymbolDataUnavailable('Symbol account data is unavailable')

		if sync_state.get('dirty_state_from_height') is not None:
			raise SymbolDataUnavailable('Symbol account data is unavailable')

	@classmethod
	def _assert_account_state_readable(cls, sync_state):
		cls._assert_current_state_readable(sync_state)
		finalized_epoch = sync_state.get('finalized_epoch')
		if finalized_epoch is None:
			raise SymbolDataUnavailable('Symbol account data is unavailable')

		if isinstance(finalized_epoch, bool) or not isinstance(finalized_epoch, int) or finalized_epoch < 0 or finalized_epoch > 2147483647:
			raise SymbolDataInvalid('sync_state.finalized_epoch', 'invalid integer')

	@classmethod
	def _fetch_account_record(cls, cursor, account_row, finalized_epoch):
		address = bytes(account_row[0])
		if len(address) != Address.SIZE:
			raise SymbolDataInvalid('accounts.address', 'invalid byte length')

		address_text = str(Address(address))
		cursor.execute(
			'''SELECT min_approval, min_removal, cosignatory_addresses, multisig_addresses
			FROM symbol_multisig WHERE address = %s''',
			(address,))
		multisig_row = cursor.fetchone()
		multisig = MultisigRecord(*multisig_row) if multisig_row else None

		cursor.execute(
			'''SELECT account_mosaics.mosaic_id, account_mosaics.amount, mosaics.mosaic_id,
					mosaics.divisibility, mosaics.owner_address
			FROM symbol_account_mosaics AS account_mosaics
			LEFT JOIN symbol_mosaics AS mosaics ON mosaics.mosaic_id = account_mosaics.mosaic_id
			WHERE account_mosaics.address = %s
			ORDER BY account_mosaics.mosaic_id ASC''',
			(address,))
		mosaic_rows = cursor.fetchall()

		# In this snapshot, try_get_account rejects the dirty marker that the Puller sets before writing and clears at checkpoint.
		# The same guard rejects the repairing status that the Puller commits with rollback repairs.
		cursor.execute('SELECT restrictions FROM symbol_account_restrictions WHERE address = %s', (address,))
		restriction_row = cursor.fetchone()
		restriction_mosaic_ids = _restriction_mosaic_ids(restriction_row[0]) if restriction_row else set()
		account_aliases_by_id, alias_names_by_mosaic = cls._fetch_alias_names(
			cursor, (address_text,), tuple(restriction_mosaic_ids | {row[0] for row in mosaic_rows}))
		mosaics = tuple(MosaicRecord(
			row[0], row[1], row[2], row[3], row[4], tuple(alias_names_by_mosaic[row[0]])) for row in mosaic_rows)
		restriction = AccountRestrictionRecord(
			restriction_row[0], {mosaic_id: tuple(alias_names_by_mosaic[mosaic_id]) for mosaic_id in restriction_mosaic_ids}
		) if restriction_row else None

		return AccountRecord(
			address,
			account_row[1],
			account_row[2],
			account_row[3],
			account_row[4],
			account_row[5],
			account_row[6],
			account_row[7],
			account_row[8],
			account_row[9],
			finalized_epoch,
			tuple(account_aliases_by_id[address_text]),
			mosaics,
			multisig,
			restriction)

	@staticmethod
	def _resolve_transfer_mosaic_id(cursor, query, sync_state):
		"""Resolves a current Mosaic alias in the transaction read snapshot."""

		transfer_mosaic_id = query.transfer_mosaic_id
		if transfer_mosaic_id is None:
			return query

		resolved_mosaic_id = SymbolDatabase._resolve_mosaic_id(cursor, transfer_mosaic_id, sync_state)
		return query._replace(transfer_mosaic_id=resolved_mosaic_id)

	@staticmethod
	def _resolve_mosaic_id(cursor, mosaic_id, sync_state):
		"""Resolves a current Mosaic alias in the caller's read snapshot."""

		if not is_mosaic_alias(int(mosaic_id, 16)):
			return mosaic_id.upper()

		if is_non_public_state(sync_state):
			raise SymbolDataUnavailable(
				'Symbol data is unavailable: Mosaic alias state is unsafe in dirty or repairing state')

		cursor.execute(
			'''
			SELECT alias_type, alias_mosaic_id, start_height, end_height
			FROM symbol_namespaces
			WHERE namespace_id = %s AND alias_mosaic_id IS NOT NULL
			''',
			(mosaic_id.upper(),))
		result = cursor.fetchone()
		if not result or result[0] != 'mosaic':
			raise SymbolMosaicAliasNotFound('Requested Mosaic alias is not currently linked')

		resolved_mosaic_id, start_height, end_height = result[1:]

		latest_height = sync_state['last_synced_height']
		if start_height > latest_height or (end_height is not None and latest_height >= end_height):
			raise SymbolMosaicAliasNotFound('Requested Mosaic alias is not currently linked')

		return resolved_mosaic_id.upper()

	@staticmethod
	def _fetch_transaction_rows(cursor, query, sync_state, readable_height):
		if query.height is not None and query.height > readable_height:
			if is_non_public_state(sync_state):
				raise SymbolDataUnavailable(
					'Symbol transaction data is unavailable: requested height is above the readable height '
					'in dirty or repairing state')

			return []

		if query.height is None and _is_generic_page_range_unavailable(sync_state):
			raise SymbolDataUnavailable(
				'Symbol transaction data is unavailable: generic transaction page crosses an unsafe boundary')

		last_synced_height = sync_state['last_synced_height']
		relation_filter = SymbolDatabase._create_transaction_relation_filter(query)
		if relation_filter:
			relation_table, relation_clause, duplicate_clause, relation_values = relation_filter
			# Walk the relation's (key, height) index and keep one relation row per transaction.
			# NOT EXISTS keeps the index order; DISTINCT ON sorts every row of the key on PostgreSQL 15.
			# Relation rows store their transaction's height, so ordering by them keeps the list order.
			cursor.execute(
				f'''
				SELECT {TRANSACTION_COLUMNS}
				FROM {relation_table} AS relations
				JOIN symbol_transactions AS transactions ON transactions.id = relations.transaction_id
				WHERE {relation_clause} AND relations.height <= %s AND transactions.is_embedded = false
					AND NOT EXISTS (SELECT 1 FROM {relation_table} AS duplicates WHERE {duplicate_clause})
				ORDER BY relations.height DESC, relations.transaction_id DESC
				LIMIT %s OFFSET %s
				''',
				(*relation_values, last_synced_height, query.limit, query.offset))
		else:
			transaction_types = sorted(set(query.transaction_types))
			where_clauses, parameters = SymbolDatabase._create_transaction_filter(query, last_synced_height, transaction_types)
			ordered_transactions_query = f'''
				SELECT {TRANSACTION_COLUMNS}
				FROM symbol_transactions AS transactions
				WHERE {' AND '.join(where_clauses)}
				ORDER BY transactions.height DESC, transactions.id DESC
			'''
			if len(transaction_types) <= 1:
				cursor.execute(
					f'{ordered_transactions_query} LIMIT %s OFFSET %s',
					(*parameters, query.limit, query.offset))
			else:
				# Each branch walks one type's (type, height, id) index in list order.
				# With = ANY, PostgreSQL walks the height index instead.
				cursor.execute(
					f'''
					SELECT page.*
					FROM unnest(%s::integer[]) AS requested(type)
					CROSS JOIN LATERAL ({ordered_transactions_query} LIMIT %s) AS page
					ORDER BY page.height DESC, page.id DESC
					LIMIT %s OFFSET %s
					''',
					(transaction_types, *parameters, query.limit + query.offset, query.limit, query.offset))

		transaction_rows = cursor.fetchall()
		if any(not row[2] and row[9] is None for row in transaction_rows):
			raise SymbolDataUnavailable(
				'Symbol transaction data is unavailable: confirmed top-level effective fee is missing')

		return transaction_rows

	def _fetch_transaction_detail_view_record(self, cursor, transaction_id, sync_state):
		"""Builds the list-format record for the candidate already selected in this snapshot."""

		cursor.execute(
			f'''SELECT {TRANSACTION_COLUMNS}
			FROM symbol_transactions AS transactions
			WHERE transactions.id = %s''',
			(transaction_id,))
		return self._create_transaction_view_records(cursor, [cursor.fetchone()], sync_state)[0]

	def _create_transaction_view_records(self, cursor, transaction_rows, sync_state):
		"""Builds top-level TransactionViewRecords with nested embedded records."""

		aggregate_hashes = [bytes(row[1]) for row in transaction_rows if not row[2] and row[6] in AGGREGATE_TYPE_IDS]
		embedded_transaction_rows = self._fetch_embedded_transactions(cursor, aggregate_hashes)

		all_rows_by_id_map = {row[0]: row for row in (*transaction_rows, *embedded_transaction_rows)}
		mosaics_by_transaction_map = self._fetch_transaction_mosaics(
			cursor, list(all_rows_by_id_map), sync_state)
		records_by_id_map = {
			row[0]: create_confirmed_record(row, tuple(mosaics_by_transaction_map[row[0]]), self.native_mosaic_info)
			for row in all_rows_by_id_map.values()
		}

		embedded_transactions_by_hash_map = {}
		for row in embedded_transaction_rows:
			record = records_by_id_map[row[0]]
			embedded_transactions_by_hash_map.setdefault(record.aggregate_hash, []).append(record)

		transactions = []
		for row in transaction_rows:
			record = records_by_id_map[row[0]]
			embedded_records = embedded_transactions_by_hash_map.get(record.transaction_hash)
			transactions.append(record._replace(embedded_transactions=tuple(embedded_records)) if embedded_records else record)

		return transactions

	@staticmethod
	def _fetch_embedded_transactions(cursor, aggregate_hashes):
		"""Loads aggregate children after page selection, without page filters."""

		if not aggregate_hashes:
			return []

		cursor.execute(
			f'''SELECT {TRANSACTION_COLUMNS}
			FROM symbol_transactions AS transactions
			WHERE aggregate_hash = ANY(%s::bytea[]) AND transactions.is_embedded = true
			ORDER BY aggregate_hash, embedded_index''',
			(aggregate_hashes,))

		return cursor.fetchall()

	@staticmethod
	def _create_transaction_filter(query, last_synced_height, transaction_types):
		# Binding the height from the current snapshot makes the range visible to the planner.
		where_clauses = ['transactions.height <= %s', 'transactions.is_embedded = false']
		parameters = [last_synced_height]
		filters = [
			(query.height, 'transactions.height = %s'),
			(query.address, '''EXISTS (
				SELECT 1 FROM symbol_transaction_addresses AS addresses
				WHERE addresses.transaction_id = transactions.id AND addresses.address = %s)'''),
			(query.sender_address, 'transactions.signer_address = %s'),
			(query.signer_public_key, 'transactions.signer_public_key = %s'),
			(query.recipient_address, 'transactions.recipient_address = %s'),
			(query.transfer_mosaic_id, '''EXISTS (
				SELECT 1 FROM symbol_transaction_mosaics AS transfer_mosaics
				WHERE transfer_mosaics.transaction_id = transactions.id
					AND transfer_mosaics.mosaic_id = %s
					AND transfer_mosaics.role = 'transfer'::symbol_transaction_mosaic_role)'''),
		]
		for value, clause in filters:
			if value is not None:
				where_clauses.append(clause)
				parameters.append(value)

		# Match either the single bound type or one type from the current LATERAL branch.
		if 1 == len(transaction_types):
			where_clauses.append('transactions.type = %s')
			parameters.append(transaction_types[0])
		elif transaction_types:
			where_clauses.append('transactions.type = requested.type')

		return where_clauses, parameters

	@staticmethod
	def _create_transaction_relation_filter(query):
		"""Returns the relation table, key clause, duplicate clause and key values when only address and/or transfer Mosaic filters are set."""

		# With another filter, EXISTS lets PostgreSQL start from whichever index is more selective.
		other_filters = (query.height, query.sender_address, query.signer_public_key, query.recipient_address)
		if query.transaction_types or any(value is not None for value in other_filters):
			return None

		if query.address is not None:
			relation_clause = 'relations.address = %s'
			relation_values = [query.address]
			if query.transfer_mosaic_id is not None:
				# Walk the address relation in list order and check the transfer Mosaic of each row's transaction.
				relation_clause += ''' AND EXISTS (
					SELECT 1 FROM symbol_transaction_mosaics AS transfer_mosaics
					WHERE transfer_mosaics.transaction_id = relations.transaction_id
						AND transfer_mosaics.mosaic_id = %s
						AND transfer_mosaics.role = 'transfer'::symbol_transaction_mosaic_role)'''
				relation_values.append(query.transfer_mosaic_id)

			return (
				'symbol_transaction_addresses',
				relation_clause,
				'duplicates.transaction_id = relations.transaction_id AND duplicates.address = relations.address'
				' AND duplicates.role < relations.role',
				relation_values)

		if query.transfer_mosaic_id is not None:
			return (
				'symbol_transaction_mosaics',
				"relations.mosaic_id = %s AND relations.role = 'transfer'::symbol_transaction_mosaic_role",
				'duplicates.transaction_id = relations.transaction_id AND duplicates.mosaic_id = relations.mosaic_id'
				' AND duplicates.role = relations.role AND duplicates.position < relations.position',
				[query.transfer_mosaic_id])

		return None

	def _fetch_transaction_mosaics(self, cursor, transaction_ids, sync_state):
		"""Loads confirmed transfer amounts and display metadata in one snapshot query."""

		# Native-only reads during repair use configuration without depending on current mosaic state.
		is_metadata_unsafe = is_non_public_state(sync_state)
		divisibility_column = 'NULL' if is_metadata_unsafe else 'm.divisibility'
		alias_name_column = 'NULL' if is_metadata_unsafe else 'm.alias_names->>0'
		mosaic_join = '' if is_metadata_unsafe else 'LEFT JOIN symbol_mosaics AS m ON m.mosaic_id = tm.mosaic_id'
		cursor.execute(
			f'''
			SELECT
				tm.transaction_id,
				tm.mosaic_id,
				tm.amount,
				tm.role,
				tm.position,
				{divisibility_column},
				{alias_name_column}
			FROM symbol_transaction_mosaics AS tm
			{mosaic_join}
			WHERE tm.transaction_id = ANY(%s::bigint[])
				AND tm.role <> 'metadata_target'::symbol_transaction_mosaic_role
			ORDER BY tm.transaction_id, tm.position
			''',
			(transaction_ids,))
		transaction_mosaic_rows = cursor.fetchall()

		if is_metadata_unsafe and self._requires_current_transaction_metadata(transaction_mosaic_rows):
			raise SymbolDataUnavailable(
				'Symbol transaction data is unavailable: mosaic display depends on current state '
				'in dirty or repairing state')

		mosaics_by_transaction_map = {transaction_id: [] for transaction_id in transaction_ids}
		for row in transaction_mosaic_rows:
			if row[3] != 'transfer':
				continue

			normalized_id = normalize_mosaic_id(row[1])
			divisibility = (
				self.native_mosaic_info.divisibility
				if self.native_mosaic_info and normalized_id == self.native_mosaic_info.id else row[5])
			mosaics_by_transaction_map[row[0]].append(TransactionMosaicRecord(normalized_id, row[2], divisibility, row[6]))

		return mosaics_by_transaction_map

	def _requires_current_transaction_metadata(self, transaction_mosaic_rows):
		for row in transaction_mosaic_rows:
			if self.native_mosaic_info and normalize_mosaic_id(row[1]) == self.native_mosaic_info.id:
				continue

			return True

		return False

	def try_get_related_metadata(self, query):
		"""Reads sync state, exact parent and metadata from one snapshot."""

		table, column, heights = METADATA_PARENT_QUERIES[query.kind]
		with self._read_snapshot() as cursor:
			sync_state = self._fetch_sync_state(cursor)
			readable_height = self._validate_namespace_sync_state(cursor, sync_state)
			# Identifiers are selected solely from the fixed table above.
			cursor.execute(f'SELECT {heights} FROM {table} WHERE {column} = %s', (query.target,))
			parent = cursor.fetchone()
			if parent is None:
				return None

			if any(not isinstance(height, int) or height < 0 or height > readable_height for height in parent):
				raise SymbolDataUnavailable('Symbol metadata data is unavailable')

			where = ['updated_at_height <= %s']
			params = [readable_height]
			where.append('target_address = %s' if query.kind == 'account' else 'target_id = %s')
			params.append(query.target)
			if query.metadata_type is not None:
				where.append('metadata_type = %s::symbol_metadata_type')
				params.append(query.metadata_type)

			params.extend((query.limit, query.offset))
			cursor.execute(
				' SELECT scoped_metadata_key, target_id, metadata_type, source_address, target_address, value_utf8, value_hex'
				f' FROM symbol_metadata WHERE {" AND ".join(where)}'
				' ORDER BY updated_at_height DESC, composite_hash ASC LIMIT %s OFFSET %s', params)
			return cursor.fetchall()

	def get_mosaics(self, limit, offset, sort):
		"""Gets current mosaics ordered by registration height, then mosaic ID, in the requested direction."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				# Current-state rows cannot be reconstructed from the clean block prefix during repair.
				if try_get_readable_height(sync_state) is None or is_non_public_state(sync_state):
					raise SymbolDataUnavailable('Symbol mosaic data is unavailable')

				cursor.execute(
					f'''
					SELECT {MOSAIC_COLUMNS}, registration_block.timestamp
					FROM symbol_mosaics
					LEFT JOIN symbol_blocks AS registration_block
						ON registration_block.height = symbol_mosaics.start_height
					ORDER BY symbol_mosaics.start_height {sort.value}, symbol_mosaics.mosaic_id {sort.value}
					LIMIT %s OFFSET %s''',
					(limit, offset))
				return [self._create_mosaic_view(row) for row in cursor.fetchall()]

	def get_namespaces(self, query):
		"""Gets a namespace page and its persisted hierarchy in one snapshot."""

		if not isinstance(query.sort, SortOrder):
			raise ValueError('Sort must be either ASC or DESC')

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				readable_height = self._validate_namespace_sync_state(cursor, sync_state)

				where_clauses, parameters = self._create_namespace_filter(query)
				cursor.execute(
					f'''SELECT
						namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
						owner_address, start_height, end_height, alias_type, alias_mosaic_id,
						alias_address, updated_at_height
					FROM symbol_namespaces
					WHERE {' AND '.join(where_clauses)}
						AND updated_at_height <= %s
						AND start_height <= %s
					ORDER BY start_height {query.sort.value}, namespace_id ASC
					LIMIT %s OFFSET %s''',
					(*parameters, readable_height, readable_height, query.limit, query.offset))
				page_rows = [self._create_namespace_record(row) for row in cursor.fetchall()]

				if not page_rows:
					return []

				row_by_id = {row['namespace_id']: row for row in page_rows}
				self._fetch_namespace_ancestors(cursor, row_by_id)
				for row in row_by_id.values():
					self._assert_namespace_row_is_safe(row, readable_height)

				namespace_levels = {
					row['namespace_id']: self._create_namespace_levels(row, row_by_id) for row in page_rows}
				self._validate_namespace_families(cursor, page_rows, readable_height)

				descendant_counts = self._fetch_namespace_descendant_counts(
					cursor, [row['namespace_id'] for row in page_rows], row_by_id, readable_height)
				block_timestamps = self._fetch_namespace_block_timestamps(
					cursor, [row['start_height'] for row in page_rows])

				return [self._create_namespace_view(
					row,
					namespace_levels[row['namespace_id']],
					block_timestamps.get(row['start_height']),
					descendant_counts[row['namespace_id']])
					for row in page_rows]

	def get_unconfirmed_transactions(self, transactions, network):
		"""Builds pending transaction views and enriches transfer mosaics in one batch."""

		records = [create_unconfirmed_record(item_map, network) for item_map in transactions]
		embedded_by_hash_map = {}
		aggregate_hashes = set()
		mosaic_ids_map = {}
		for record in records:
			if record.aggregate_hash is not None:
				embedded_by_hash_map.setdefault(record.aggregate_hash, []).append(record)

			if record.transaction_type in AGGREGATE_TYPES:
				aggregate_hashes.add(record.transaction_hash)

			mosaic_ids_map.update({mosaic.mosaic_id: None for mosaic in record.mosaics})

		mosaic_divisibility_map = self.get_mosaic_divisibility(list(mosaic_ids_map), self.native_mosaic_info)

		transactions = []
		for record in records:
			if record.aggregate_hash in aggregate_hashes:
				continue

			record = record._replace(mosaics=resolve_transaction_mosaics(record.mosaics, mosaic_divisibility_map))
			embedded_records = ()
			if record.transaction_type in AGGREGATE_TYPES:
				embedded_records = tuple(
					embedded._replace(mosaics=resolve_transaction_mosaics(embedded.mosaics, mosaic_divisibility_map))
					for embedded in sorted(
						embedded_by_hash_map.get(record.transaction_hash, ()), key=lambda embedded: embedded.embedded_index))

			transactions.append(record._replace(embedded_transactions=embedded_records))

		return transactions

	def get_mosaic_divisibility(self, mosaic_ids, native_mosaic_info=None):
		"""Maps requested IDs to resolved IDs and divisibilities, querying only mosaics without configured metadata."""

		divisibility_map = {native_mosaic_info.id: native_mosaic_info.divisibility} if native_mosaic_info is not None else {}
		resolved_ids_map = {}
		mosaic_ids_to_resolve = []

		for mosaic_id in mosaic_ids:
			upper_id = mosaic_id.upper()
			if upper_id in divisibility_map:
				resolved_ids_map[mosaic_id] = upper_id
			else:
				mosaic_ids_to_resolve.append(mosaic_id)

		if mosaic_ids_to_resolve:
			with self.connection() as connection:
				with connection.cursor() as cursor:
					self._start_read_transaction(cursor)
					sync_state = self._fetch_sync_state(cursor)
					if try_get_readable_height(sync_state) is None or is_non_public_state(sync_state):
						raise SymbolDataUnavailable('Symbol mosaic data is unavailable')

					for mosaic_id in mosaic_ids_to_resolve:
						try:
							resolved_ids_map[mosaic_id] = self._resolve_mosaic_id(cursor, mosaic_id, sync_state)
						except SymbolMosaicAliasNotFound:
							continue

					resolved_ids = tuple(dict.fromkeys(
						resolved_id for resolved_id in resolved_ids_map.values() if resolved_id not in divisibility_map))
					if resolved_ids:
						cursor.execute(
							'SELECT mosaic_id, divisibility FROM symbol_mosaics WHERE mosaic_id IN %s',
							(resolved_ids,))
						divisibility_map.update(cursor.fetchall())

		return {
			requested_id: (resolved_id, divisibility_map[resolved_id])
			for requested_id, resolved_id in resolved_ids_map.items()
			if resolved_id in divisibility_map
		}

	def try_get_namespace(self, namespace_id):  # pylint: disable=too-many-locals
		"""Gets one persisted namespace and its saved descendants and Mosaic aliases."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				readable_height = self._validate_namespace_sync_state(cursor, sync_state)
				cursor.execute(
					'''SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
						owner_address, start_height, end_height, alias_type, alias_mosaic_id, alias_address,
						updated_at_height
					FROM symbol_namespaces WHERE namespace_id = %s''',
					(namespace_id,))
				result = cursor.fetchone()
				if not result:
					return None

				target = self._create_namespace_record(result)
				self._assert_namespace_row_is_safe(target, readable_height)
				row_by_id = {target['namespace_id']: target}
				self._fetch_namespace_ancestors(cursor, row_by_id)
				for row in row_by_id.values():
					self._assert_namespace_row_is_safe(row, readable_height)

				if target['namespace_id'] == target['root_id']:
					descendant_rows = self._fetch_namespace_root_descendants(
						cursor, target, row_by_id, readable_height)
				else:
					descendant_rows = self._fetch_namespace_descendants(
						cursor, target, row_by_id, readable_height)

				levels = self._create_namespace_levels(target, row_by_id)
				block_timestamps = self._fetch_namespace_block_timestamps(
					cursor, [target['start_height']])
				namespace_view = self._create_namespace_view(
					target, levels, block_timestamps.get(target['start_height']), len(descendant_rows))

				all_selected_rows = [target, *descendant_rows]
				alias_rows = [row for row in all_selected_rows if row['alias_type'] == 'mosaic']
				mosaic_groups = self._fetch_namespace_mosaic_groups(
					cursor, alias_rows, readable_height)
				sub_namespaces = [
					{
						'namespaceId': row['namespace_id'].upper(),
						'namespaceName': self._namespace_public_name(row),
						'parentId': row['parent_id'].upper()
					}
					for row in descendant_rows]
				return NamespaceDetailRecord(namespace_view, sub_namespaces, mosaic_groups)

	def _create_namespace_view(self, row, levels, start_timestamp, sub_namespace_count):
		return SymbolNamespaceView(
			namespace_id=row['namespace_id'],
			full_name=row['full_name'],
			levels=levels,
			alias_type=row['alias_type'],
			alias_mosaic_id=row['alias_mosaic_id'],
			alias_address=self._format_namespace_address(row['alias_address']),
			owner_address=self._format_namespace_address(row['owner_address']),
			start_height=row['start_height'],
			start_timestamp=start_timestamp,
			registration_type=row['registration_type'],
			end_height=row['end_height'],
			sub_namespace_count=sub_namespace_count)

	@staticmethod
	def _namespace_public_name(row):
		return row['full_name'] if row['full_name'] is not None else row['namespace_id'].upper()

	@classmethod
	def _fetch_namespace_descendants(cls, cursor, target, row_by_id, readable_height):
		frontier = [target['namespace_id']]
		visited = {target['namespace_id']}
		descendant_rows = []
		while frontier:
			cursor.execute(
				'''SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
					owner_address, start_height, end_height, alias_type, alias_mosaic_id, alias_address,
					updated_at_height
				FROM symbol_namespaces WHERE parent_id = ANY(%s::varchar[])''',
				(frontier,))
			children = [cls._create_namespace_record(row) for row in cursor.fetchall()]
			next_frontier = []
			for child in children:
				if child['namespace_id'] in visited:
					raise SymbolDataInvalid('symbol_namespaces.parent_id', 'namespace hierarchy contains a cycle')
				visited.add(child['namespace_id'])
				cls._assert_namespace_row_is_safe(child, readable_height)
				parent = row_by_id.get(child['parent_id'])
				cls._validate_namespace_child(child, parent)
				row_by_id[child['namespace_id']] = child
				descendant_rows.append(child)
				next_frontier.append(child['namespace_id'])
			frontier = next_frontier

		for row in descendant_rows:
			cls._create_namespace_levels(row, row_by_id)

		descendant_rows.sort(key=lambda row: (cls._namespace_public_name(row), row['namespace_id'].upper()))
		return descendant_rows

	@classmethod
	def _fetch_namespace_root_descendants(cls, cursor, target, row_by_id, readable_height):
		descendant_rows = cls._fetch_namespace_descendants(cursor, target, row_by_id, readable_height)
		cursor.execute(
			'''SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
				owner_address, start_height, end_height, alias_type, alias_mosaic_id, alias_address,
				updated_at_height
			FROM symbol_namespaces WHERE root_id = %s''',
			(target['root_id'],))
		family_rows = [cls._create_namespace_record(row) for row in cursor.fetchall()]
		family_by_id = {row['namespace_id']: row for row in family_rows}
		selected_ids = {target['namespace_id']} | {row['namespace_id'] for row in descendant_rows}
		if set(family_by_id) != selected_ids:
			raise SymbolDataInvalid('symbol_namespaces', 'namespace family is inconsistent')

		for row in family_rows:
			cls._assert_namespace_row_is_safe(row, readable_height)
			if row['namespace_id'] == row['root_id']:
				if row['parent_id'] is not None or row['registration_type'] != 'root' or row['depth'] != 1:
					raise SymbolDataInvalid('symbol_namespaces', 'root namespace is inconsistent')
				continue

			parent = family_by_id[row['parent_id']]
			cls._validate_namespace_child(row, parent)
			row_by_id[row['namespace_id']] = row

		for row in family_rows:
			cls._create_namespace_levels(row, family_by_id)

		return descendant_rows

	@classmethod
	def _fetch_namespace_mosaic_groups(cls, cursor, alias_rows, readable_height):
		if not alias_rows:
			return []

		mosaic_ids = set()
		for row in alias_rows:
			mosaic_id = row['alias_mosaic_id']
			if not cls._is_namespace_id(mosaic_id):
				raise SymbolDataInvalid('symbol_namespaces.alias_mosaic_id', 'invalid mosaic ID')

			mosaic_ids.add(mosaic_id)

		cursor.execute(
			f'''SELECT {MOSAIC_COLUMNS}, registration_block.timestamp, updated_at_height
			FROM symbol_mosaics
			LEFT JOIN symbol_blocks AS registration_block
				ON registration_block.height = symbol_mosaics.start_height
			WHERE mosaic_id = ANY(%s::varchar[])''',
			(list(mosaic_ids),))
		mosaic_rows = {row[0]: row for row in cursor.fetchall()}
		if mosaic_ids != set(mosaic_rows):
			raise SymbolDataInvalid('symbol_namespaces.alias_mosaic_id', 'linked mosaic is missing')

		mosaic_views = {}
		for mosaic_id in mosaic_ids:
			row = mosaic_rows[mosaic_id]
			if row[-1] > readable_height or row[2] > readable_height:
				raise SymbolDataUnavailable('Symbol namespace data is unavailable')

			try:
				mosaic_views[mosaic_id] = cls._create_mosaic_view(row[:-1])
			except (TypeError, ValueError) as error:
				raise SymbolDataInvalid('symbol_mosaics', 'invalid persisted Mosaic row') from error

		groups = []
		for namespace in sorted(alias_rows, key=lambda row: (cls._namespace_public_name(row), row['namespace_id'].upper())):
			view = mosaic_views[namespace['alias_mosaic_id']]
			groups.append(NamespaceMosaicGroupRecord(
				namespace['namespace_id'].upper(), cls._namespace_public_name(namespace),
				[view]))
		return groups

	@staticmethod
	def _validate_namespace_sync_state(cursor, sync_state):
		if not sync_state or sync_state.get('status') != 'healthy' or sync_state.get('dirty_state_from_height') is not None:
			raise SymbolDataUnavailable('Symbol namespace data is unavailable')

		last_synced_height = sync_state.get('last_synced_height')
		chain_height = sync_state.get('chain_height')
		last_synced_block_hash = sync_state.get('last_synced_block_hash')
		invalid_height = not isinstance(last_synced_height, int) or last_synced_height < 1
		invalid_chain_height = not isinstance(chain_height, int) or chain_height != last_synced_height
		if invalid_height or invalid_chain_height or not last_synced_block_hash:
			raise SymbolDataUnavailable('Symbol namespace data is unavailable')

		cursor.execute('SELECT hash FROM symbol_blocks WHERE height = %s', (last_synced_height,))
		result = cursor.fetchone()
		if not result or bytes(result[0]) != bytes(last_synced_block_hash):
			raise SymbolDataUnavailable('Symbol namespace data is unavailable')

		return last_synced_height

	@staticmethod
	def _create_namespace_filter(query):
		where_clauses = []
		parameters = []

		if query.alias_type is not None:
			where_clauses.append('alias_type = %s::symbol_namespace_alias_type')
			parameters.append(query.alias_type)

		if query.registration_type is not None:
			where_clauses.append('registration_type = %s::symbol_namespace_registration_type')
			parameters.append(query.registration_type)

		if query.owner_address is not None:
			where_clauses.append('owner_address = %s')
			parameters.append(query.owner_address)

		return where_clauses or ['TRUE'], parameters

	@staticmethod
	def _create_namespace_record(row):
		fields = (
			'namespace_id', 'parent_id', 'root_id', 'name', 'full_name', 'depth', 'registration_type',
			'owner_address', 'start_height', 'end_height', 'alias_type', 'alias_mosaic_id', 'alias_address',
			'updated_at_height'
		)
		record = dict(zip(fields, row))

		for field in ('namespace_id', 'root_id'):
			if not SymbolDatabase._is_namespace_id(record[field]):
				raise SymbolDataInvalid(f'symbol_namespaces.{field}', 'invalid namespace ID')

		if record['parent_id'] is not None and not SymbolDatabase._is_namespace_id(record['parent_id']):
			raise SymbolDataInvalid('symbol_namespaces.parent_id', 'invalid namespace ID')

		if record['alias_mosaic_id'] is not None and not SymbolDatabase._is_namespace_id(record['alias_mosaic_id']):
			raise SymbolDataInvalid('symbol_namespaces.alias_mosaic_id', 'invalid mosaic ID')

		return record

	@staticmethod
	def _is_namespace_id(value):
		return isinstance(value, str) and SYMBOL_ID_PATTERN.fullmatch(value) is not None

	@staticmethod
	def _validate_namespace_families(cursor, page_rows, readable_height):
		root_ids = {row['root_id'] for row in page_rows if row['namespace_id'] == row['root_id']}
		if not root_ids:
			return

		cursor.execute(
			'''SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
				owner_address, start_height, end_height, alias_type, alias_mosaic_id, alias_address,
				updated_at_height
			FROM symbol_namespaces WHERE root_id = ANY(%s::varchar[])''',
			(list(root_ids),))
		family_rows = [SymbolDatabase._create_namespace_record(row) for row in cursor.fetchall()]
		family_by_id = {row['namespace_id']: row for row in family_rows}
		for row in family_rows:
			SymbolDatabase._assert_namespace_row_is_safe(row, readable_height)
			if row['namespace_id'] == row['root_id']:
				continue

			parent = family_by_id.get(row['parent_id'])
			if not parent:
				raise SymbolDataInvalid('symbol_namespaces.parent_id', 'required ancestor is missing')
			SymbolDatabase._validate_namespace_child(row, parent)

	@staticmethod
	def _fetch_namespace_rows(cursor, namespace_ids):
		cursor.execute(
			'''SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
				owner_address, start_height, end_height, alias_type, alias_mosaic_id, alias_address,
				updated_at_height
			FROM symbol_namespaces WHERE namespace_id = ANY(%s::varchar[])''',
			(list(namespace_ids),))
		return [SymbolDatabase._create_namespace_record(row) for row in cursor.fetchall()]

	@staticmethod
	def _fetch_namespace_ancestors(cursor, row_by_id):
		pending = {row['parent_id'] for row in row_by_id.values() if row['parent_id'] is not None}

		while pending:
			missing = pending.difference(row_by_id)
			if not missing:
				break

			rows = SymbolDatabase._fetch_namespace_rows(cursor, missing)
			fetched = {row['namespace_id']: row for row in rows}
			if missing.difference(fetched):
				raise SymbolDataInvalid('symbol_namespaces.parent_id', 'required ancestor is missing')

			row_by_id.update(fetched)
			pending = {row['parent_id'] for row in fetched.values() if row['parent_id'] is not None}

	@staticmethod
	def _fetch_namespace_descendant_counts(  # pylint: disable=too-many-locals
		cursor, namespace_ids, row_by_id, readable_height):
		counts = {namespace_id: 0 for namespace_id in namespace_ids}
		frontier = [(namespace_id, namespace_id) for namespace_id in namespace_ids]
		seen_by_root = {namespace_id: set() for namespace_id in namespace_ids}
		while frontier:
			parent_ids = {parent_id for _, parent_id in frontier}
			cursor.execute(
				'''SELECT namespace_id, parent_id, root_id, name, full_name, depth, registration_type,
					owner_address, start_height, end_height, alias_type, alias_mosaic_id, alias_address,
					updated_at_height
				FROM symbol_namespaces WHERE parent_id = ANY(%s::varchar[])''',
				(list(parent_ids),))
			children = [SymbolDatabase._create_namespace_record(row) for row in cursor.fetchall()]
			children_by_parent = {}
			for child in children:
				SymbolDatabase._assert_namespace_row_is_safe(child, readable_height)
				parent = row_by_id.get(child['parent_id'])
				SymbolDatabase._validate_namespace_child(child, parent)
				row_by_id[child['namespace_id']] = child
				children_by_parent.setdefault(child['parent_id'], []).append(child)

			next_frontier = []
			for root_id, parent_id in frontier:
				for child in children_by_parent.get(parent_id, ()):
					child_id = child['namespace_id']
					if child_id not in seen_by_root[root_id]:
						seen_by_root[root_id].add(child_id)
						counts[root_id] += 1
					next_frontier.append((root_id, child_id))
			frontier = next_frontier

		return counts

	@staticmethod
	def _validate_namespace_child(child, parent):
		if child['root_id'] != parent['root_id'] or child['depth'] != parent['depth'] + 1 or child['registration_type'] != 'child':
			raise SymbolDataInvalid('symbol_namespaces', 'descendant relationship is inconsistent')

	@staticmethod
	def _fetch_namespace_block_timestamps(cursor, start_heights):
		cursor.execute(
			'SELECT height, timestamp FROM symbol_blocks WHERE height = ANY(%s::bigint[])',
			(list(set(start_heights)),))
		return dict(cursor.fetchall())

	@staticmethod
	def _assert_namespace_row_is_safe(row, readable_height):
		if row['updated_at_height'] > readable_height or row['start_height'] > readable_height:
			raise SymbolDataUnavailable('Symbol namespace data is unavailable')

	@staticmethod
	def _create_namespace_levels(row, row_by_id):
		path = []
		current = row
		seen = set()

		while True:
			if current['namespace_id'] in seen:
				raise SymbolDataInvalid('symbol_namespaces.parent_id', 'namespace hierarchy contains a cycle')
			seen.add(current['namespace_id'])
			path.append(current)

			if current['parent_id'] is None:
				break

			current = row_by_id.get(current['parent_id'])

		levels = []
		for index, level in enumerate(reversed(path)):
			if level['depth'] != index + 1:
				raise SymbolDataInvalid('symbol_namespaces.depth', 'namespace depth is inconsistent')
			if index == 0 and (level['parent_id'] is not None or level['registration_type'] != 'root'):
				raise SymbolDataInvalid('symbol_namespaces', 'root namespace is inconsistent')
			if index > 0 and level['registration_type'] != 'child':
				raise SymbolDataInvalid('symbol_namespaces.registration_type', 'child namespace is inconsistent')
			expected_root_id = levels[0]['namespaceId'] if levels else level['namespace_id'].upper()
			if level['root_id'].upper() != expected_root_id:
				raise SymbolDataInvalid('symbol_namespaces.root_id', 'namespace root is inconsistent')
			levels.append({
				'name': level['name'] if level['name'] is not None else level['namespace_id'].upper(),
				'namespaceId': level['namespace_id'].upper(),
				'parentId': level['parent_id'].upper() if level['parent_id'] else None
			})

		return levels

	@staticmethod
	def _format_namespace_address(value):
		if value is None:
			return None
		try:
			return _address(value)
		except (TypeError, ValueError) as error:
			raise SymbolDataInvalid('symbol_namespaces.address', 'invalid persisted address') from error

	def get_mosaic(self, mosaic_id):
		"""Gets current mosaic metadata by mosaic ID or namespace ID."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				if try_get_readable_height(sync_state) is None or is_non_public_state(sync_state):
					raise SymbolDataUnavailable('Symbol mosaic data is unavailable')

				try:
					resolved_mosaic_id = self._resolve_mosaic_id(cursor, mosaic_id, sync_state)
				except SymbolMosaicAliasNotFound:
					return None

				cursor.execute(
					f'''
					SELECT {MOSAIC_COLUMNS}, registration_block.timestamp
					FROM symbol_mosaics
					LEFT JOIN symbol_blocks AS registration_block
						ON registration_block.height = symbol_mosaics.start_height
					WHERE symbol_mosaics.mosaic_id = %s''',
					(resolved_mosaic_id,))
				result = cursor.fetchone()
				return self._create_mosaic_view(result) if result else None

	def get_blocks(self, from_height, limit, sort):
		"""Gets Symbol blocks using fromHeight cursor pagination."""

		if not isinstance(sort, SortOrder):
			raise ValueError('Sort must be either ASC or DESC')

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				readable_height = try_get_readable_height(sync_state)
				if readable_height is None:
					raise SymbolDataUnavailable('Symbol block data is unavailable')

				local_height = sync_state['last_synced_height']
				finalized_height = sync_state['finalized_height']
				is_non_public = is_non_public_state(sync_state)
				if is_non_public and from_height is not None and from_height > readable_height:
					raise SymbolDataUnavailable('Symbol block data is unavailable')
				start_height, end_height = self._calculate_height_range(
					local_height,
					limit,
					from_height,
					sort,
					should_clamp_to_local_height=not is_non_public)
				if start_height is None:
					return []
				if end_height > readable_height:
					raise SymbolDataUnavailable('Symbol block data is unavailable')

				cursor.execute(
					f'''
					SELECT {BLOCK_COLUMNS}
					FROM symbol_blocks
					WHERE height BETWEEN %s AND %s
					ORDER BY height {sort.value}
					''',
					(start_height, end_height))
				results = cursor.fetchall()

				return [self._create_block_view(result, finalized_height) for result in results]

	def get_block_statistics(self):
		"""Gets the latest statistics window and its preceding block, if present."""

		with self.connection() as connection:
			with connection.cursor() as cursor:
				self._start_read_transaction(cursor)
				sync_state = self._fetch_sync_state(cursor)
				readable_height = try_get_readable_height(sync_state)
				if readable_height is None:
					raise SymbolDataUnavailable('Symbol block statistics are unavailable')

				# Include the preceding block to calculate the first target block time, yielding at most 241 rows.
				start_height = max(1, readable_height - BLOCK_STATISTICS_WINDOW)
				cursor.execute(
					'''
					SELECT height, timestamp, total_fee, difficulty
					FROM symbol_blocks
					WHERE height BETWEEN %s AND %s
					ORDER BY height ASC
					''',
					(start_height, readable_height))
				results = cursor.fetchall()
				if len(results) != readable_height - start_height + 1:
					raise SymbolDataUnavailable('Symbol block statistics are unavailable')

				return [BlockStatisticsRecord(*result) for result in results]

	@staticmethod
	def _start_read_transaction(cursor):
		cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')

	@staticmethod
	def _fetch_sync_state(cursor):
		cursor.execute(f'SELECT {", ".join(SYNC_STATE_COLUMNS)} FROM symbol_sync_state WHERE id = 1')
		return _create_sync_state(SYNC_STATE_COLUMNS, cursor.fetchone())

	@staticmethod
	def _calculate_height_range(local_height, limit, from_height, sort, should_clamp_to_local_height=True):
		if 0 == limit:
			return None, None

		if from_height is not None and from_height < 1:
			raise ValueError('fromHeight must be greater than or equal to 1')

		if SortOrder.ASC == sort:
			start_height = from_height or 1
			if start_height > local_height:
				return None, None

			end_height = start_height + limit - 1
			return start_height, min(local_height, end_height) if should_clamp_to_local_height else end_height

		start_height = from_height or local_height
		if start_height > local_height or start_height < 1:
			return None, None

		return max(1, start_height - limit + 1), start_height

	@staticmethod
	def _create_block_view(result, finalized_height):
		return SymbolBlockView(
			height=result[0],
			block_hash=bytes_or_none(result[1]),
			previous_hash=bytes_or_none(result[2]),
			timestamp=result[3],
			network_timestamp=result[4],
			total_fee=result[5],
			total_transactions_count=result[6],
			statement_count=result[7],
			difficulty=result[8],
			fee_multiplier=result[9],
			block_type=result[10],
			harvester=_address(result[11]),
			beneficiary_address=_address(result[12]),
			signature=bytes_or_none(result[13]),
			size=result[14],
			proof_gamma=bytes_or_none(result[15]),
			proof_verification_hash=bytes_or_none(result[16]),
			proof_scalar=bytes_or_none(result[17]),
			state_hash=bytes_or_none(result[18]),
			transactions_hash=bytes_or_none(result[19]),
			receipts_hash=bytes_or_none(result[20]),
			state_hash_sub_cache_roots=result[21],
			voting_eligible_accounts_count=result[22],
			harvesting_eligible_accounts_count=result[23],
			total_voting_balance=result[24],
			previous_importance_block_hash=bytes_or_none(result[25]),
			block_reward=result[26],
			transactions_count=result[27],
			is_finalized=bool(finalized_height and result[0] <= finalized_height)
		)

	@staticmethod
	def _create_mosaic_view(result):
		(
			mosaic_id, owner_address, start_height, expiration_height,
			duration, supply, divisibility, supply_mutable,
			transferable, restrictable, revokable, alias_names, registration_timestamp
		) = result
		return SymbolMosaicView(
			mosaic_id=mosaic_id,
			owner_address=_address(owner_address),
			start_height=start_height,
			registration_timestamp=registration_timestamp,
			expiration_height=expiration_height,
			duration=duration,
			supply=supply,
			divisibility=divisibility,
			supply_mutable=supply_mutable,
			transferable=transferable,
			restrictable=restrictable,
			revokable=revokable,
			alias_names=alias_names
		)
