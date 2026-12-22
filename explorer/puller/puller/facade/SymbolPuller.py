# pylint: disable=too-many-lines

import asyncio
import configparser
import json
import re
import time
import uuid
from collections import defaultdict, namedtuple
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from common.symbol.NativeMosaic import normalize_mosaic_id, validate_native_mosaic_response
from common.symbol.NodeConfiguration import SymbolNodeConfiguration
from common.symbol.ReceiptTypes import (
	INFLATION_RECEIPT_TYPE,
	MOSAIC_EXPIRED_RECEIPT_TYPE,
	NAMESPACE_DELETED_RECEIPT_TYPE,
	NAMESPACE_EXPIRED_RECEIPT_TYPE
)
from psycopg2 import Error as PsycopgError
from symbolchain.facade.SymbolFacade import SymbolFacade
from symbolchain.sc import TransactionType
from symbolchain.symbol.Network import Address, Network
from symbollightapi.model.Exceptions import NodeException
from zenlog import log

from puller.db.AccountRetentionConfiguration import ACCOUNT_RETENTION_TIME_BUDGET_SECONDS, create_retention_configuration
from puller.db.SymbolDatabase import RollbackRefreshEntries, SymbolDatabase
from puller.facade.async_utils import CONTROL_FLOW_EXCEPTIONS, gather_in_chunks, log_cleanup_failure_safely, select_exception_by_priority
from puller.facade.RequestRateLimiter import RequestRateLimiter
from puller.facade.SymbolPullerConnector import SymbolPullerConnector
from puller.facade.SymbolSyncPerformance import SyncPerformance, request_category
from puller.model.symbol.Account import HARVESTING_ACTIVE_WINDOW_DAYS, create_account_row, create_multisig_row
from puller.model.symbol.AccountRestriction import ACCOUNT_RESTRICTION_TRANSACTION_TYPES, create_account_restriction_row
from puller.model.symbol.Block import create_block_row
from puller.model.symbol.format import is_exact_integer
from puller.model.symbol.Lock import (
	RollbackLockKeys,
	create_hash_lock_key,
	create_hash_lock_row,
	create_secret_lock_row,
	create_secret_lock_search_key_from_hex_secret,
	lock_hash_algorithm_label
)
from puller.model.symbol.Metadata import (
	METADATA_TRANSACTION_TYPE_LABELS,
	METADATA_TYPE_NUMBERS,
	canonical_metadata_hex,
	canonical_metadata_key,
	create_metadata_row,
	metadata_target_from_relations
)
from puller.model.symbol.Mosaic import create_mosaic_row
from puller.model.symbol.MosaicRestriction import (
	MOSAIC_RESTRICTION_ENTRY_TYPE_BY_TRANSACTION_TYPE,
	MosaicRestrictionEntryType,
	MosaicRestrictionKey,
	create_mosaic_restriction_key,
	create_mosaic_restriction_row,
	mosaic_restriction_entry_type_to_enum_value
)
from puller.model.symbol.Namespace import create_alias_name_rows, create_namespace_row
from puller.model.symbol.Receipt import create_receipt_rows
from puller.model.symbol.Resolution import is_alias_mosaic_id, select_resolution_entry
from puller.model.symbol.Transaction import create_transaction_row, unique_address_rows

DatabaseConfiguration = namedtuple('DatabaseConfiguration', ['database', 'user', 'password', 'host', 'port'])
TransactionSource = namedtuple('TransactionSource', ['primary_id', 'secondary_id'])
TransactionCountExpectation = namedtuple('TransactionCountExpectation', ['top_level_count', 'total_count'])
ResolutionStatements = namedtuple('ResolutionStatements', ['address', 'mosaic'])
ResolutionRequest = namedtuple('ResolutionRequest', ['height', 'kind'])
SavedBranchScan = namedtuple('SavedBranchScan', ['mismatch_height', 'last_verified_height', 'last_verified_hash'])
MAX_PAGE_SIZE = 100
MAX_UINT64_VALUE = (1 << 64) - 1
MAX_UINT32_FINALIZATION = (1 << 32) - 1
MAX_POSTGRES_INT_VALUE = (1 << 31) - 1
MAX_POSTGRES_BIGINT_VALUE = (1 << 63) - 1
ACCOUNT_BATCH_FETCH_SIZE = MAX_PAGE_SIZE
BLOCK_PAGE_FETCH_CONCURRENCY = 10
TRANSACTION_PAGE_FETCH_CONCURRENCY = 10
RESOLUTION_FETCH_CONCURRENCY = 10
METADATA_FETCH_CONCURRENCY = 10
LOCK_FETCH_CONCURRENCY = 10
MOSAIC_RESTRICTION_FETCH_CONCURRENCY = 10
ACCOUNT_RESTRICTION_FETCH_CONCURRENCY = 10
DEFAULT_MAX_REQUESTS_PER_SECOND = 20
DEFAULT_MAX_TRANSACTIONS_PER_BATCH = 100_000
ACCOUNT_PAGE_SIZE = 100
NEMESIS_PREVIOUS_BLOCK_HASH = bytes(32)
# Namespace detail and account multisig fetches use one request per item in a max-size batch.
# Pin the pool to that application concurrency policy, even though aiohttp currently has the same default limit.
SYMBOL_HTTP_CONNECTION_POOL_LIMIT = max(
	BLOCK_PAGE_FETCH_CONCURRENCY,
	RESOLUTION_FETCH_CONCURRENCY,
	METADATA_FETCH_CONCURRENCY,
	LOCK_FETCH_CONCURRENCY,
	MOSAIC_RESTRICTION_FETCH_CONCURRENCY,
	ACCOUNT_RESTRICTION_FETCH_CONCURRENCY,
	MAX_PAGE_SIZE,
	ACCOUNT_BATCH_FETCH_SIZE)


def _get_symbol_network(network_type):
	if 'mainnet' == network_type:
		return Network.MAINNET
	if 'testnet' == network_type:
		return Network.TESTNET

	raise ValueError(f'Unsupported Symbol network "{network_type}". Supported values: mainnet, testnet')


class SymbolRollbackError(RuntimeError):
	"""Raised when Symbol rollback repair is outside the safe Backend2 scope."""


def _raise_if_node_error(response, allow_not_found=False):
	if isinstance(response, dict) and 'code' in response and 'message' in response:
		if allow_not_found and 'ResourceNotFound' == response.get('code'):
			return

		raise NodeException(f'{response["code"]}: {response["message"]}')


def _is_not_found_response(response):
	return isinstance(response, dict) and 'ResourceNotFound' == response.get('code')


class SymbolPuller:  # pylint: disable=too-many-instance-attributes
	"""Facade for pulling data from Symbol network."""

	def __init__(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
		self,
		node_url,
		config_file,
		network_type='mainnet',
		node_config=None,
		max_requests_per_second=DEFAULT_MAX_REQUESTS_PER_SECOND,
		rate_limiter=None,
		time_source=time.monotonic,
		performance_logger=log,
		connector_factory=SymbolPullerConnector,
		cleanup_logger=log,
		max_transactions_per_batch=DEFAULT_MAX_TRANSACTIONS_PER_BATCH,
		retention_time_source=None,
		retention_time_budget_seconds=ACCOUNT_RETENTION_TIME_BUDGET_SECONDS,
		retention_logger=log
	):
		"""Creates a Symbol puller facade object."""

		if not is_exact_integer(max_transactions_per_batch) or max_transactions_per_batch < 1:
			raise ValueError('max_transactions_per_batch must be greater than or equal to 1')

		config = configparser.ConfigParser()
		config.read(config_file)

		db_config = config['symbol_db']

		self._time_source = time_source
		self._performance_logger = performance_logger
		self._cleanup_logger = cleanup_logger
		self._active_performance = None
		self.symbol_db = SymbolDatabase(
			DatabaseConfiguration(**db_config),
			commit_observer=self._record_commit,
			time_source=time_source,
			retention_time_source=retention_time_source,
			retention_time_budget_seconds=retention_time_budget_seconds,
			retention_logger=retention_logger,
			retention_config=create_retention_configuration(
				config['symbol_account_retention'] if config.has_section('symbol_account_retention') else None))
		self.node_config = node_config or SymbolNodeConfiguration.from_url(node_url)
		symbol_node_endpoint = self.node_config.assert_request_allowed(self.node_config.base_url)
		self._symbol_connector = connector_factory(
			symbol_node_endpoint,
			self.node_config.timeout_seconds,
			SYMBOL_HTTP_CONNECTION_POOL_LIMIT)
		self.symbol_facade = SymbolFacade(_get_symbol_network(network_type))
		self._retry_delay = 2
		self._rate_limiter = rate_limiter or RequestRateLimiter(max_requests_per_second, time_source=time_source)
		self._max_transactions_per_batch = max_transactions_per_batch
		self._native_mosaic_info = None
		self._network_properties = None

	def _record_performance(self, method_name, *args):
		if self._active_performance is None:
			return

		try:
			getattr(self._active_performance, method_name)(*args)
		except Exception:  # pylint: disable=broad-exception-caught
			# Metrics must not alter synchronization or exception propagation.
			return

	def _record_commit(self, elapsed_seconds, succeeded):
		self._record_performance('record_commit', elapsed_seconds, succeeded)

	def _log_performance_event(self, performance, event_name, status, exception=None):
		try:
			event = performance.event(event_name, status, exception)
			self._performance_logger.info(json.dumps(event, sort_keys=True, separators=(',', ':')))
		except Exception:  # pylint: disable=broad-exception-caught
			# Event construction or logging failure must never replace the synchronization result.
			pass

	async def __aenter__(self):
		"""Enters the puller lifecycle and opens its factory-created node session."""

		try:
			await self._symbol_connector.open()
			self.symbol_db.__enter__()
			return self
		except BaseException as primary_error:  # pylint: disable=broad-exception-caught
			try:
				await self._symbol_connector.close()
			except BaseException as cleanup_error:  # pylint: disable=broad-exception-caught
				selected_error = select_exception_by_priority(primary_error, cleanup_error)
				if selected_error is primary_error:
					if isinstance(cleanup_error, CONTROL_FLOW_EXCEPTIONS):
						raise primary_error from cleanup_error
					log_cleanup_failure_safely(
						self._cleanup_logger,
						f'Failed to close Symbol node session after lifecycle failure: {cleanup_error}')
				else:
					raise cleanup_error
			raise

	async def __aexit__(self, exc_type, exc_value, traceback):
		"""Exits the puller lifecycle without masking an operation or cleanup failure."""

		primary_error = exc_value
		cleanup_error = None
		control_flow_error = None
		try:
			self.symbol_db.__exit__(exc_type, exc_value, traceback)
		except CONTROL_FLOW_EXCEPTIONS as error:
			control_flow_error = select_exception_by_priority(control_flow_error, error)
		except BaseException as error:  # pylint: disable=broad-exception-caught
			cleanup_error = error

		try:
			await self._symbol_connector.close()
		except CONTROL_FLOW_EXCEPTIONS as error:
			control_flow_error = select_exception_by_priority(control_flow_error, error)
		except BaseException as error:  # pylint: disable=broad-exception-caught
			if cleanup_error is None:
				cleanup_error = error
			else:
				log_cleanup_failure_safely(
					self._cleanup_logger,
					f'Failed to close Symbol node session after database cleanup failure: {error}')

		return self._resolve_lifecycle_exit(primary_error, control_flow_error, cleanup_error)

	def _resolve_lifecycle_exit(self, primary_error, control_flow_error, cleanup_error):
		if control_flow_error is not None:
			if select_exception_by_priority(primary_error, control_flow_error) is primary_error:
				if cleanup_error is not None:
					log_cleanup_failure_safely(
						self._cleanup_logger,
						f'Failed to clean up Symbol puller after operation failure: {cleanup_error}')
				return False
			if cleanup_error is not None:
				log_cleanup_failure_safely(
					self._cleanup_logger,
					f'Failed to clean up Symbol puller during interruption: {cleanup_error}')
			raise control_flow_error

		if primary_error is not None:
			if cleanup_error is not None:
				log_cleanup_failure_safely(
					self._cleanup_logger,
					f'Failed to clean up Symbol puller after operation failure: {cleanup_error}')
			return False

		if cleanup_error is not None:
			raise cleanup_error

		return False

	def _validate_symbol_node_path(self, url_path):
		parsed_url = urlparse(url_path)
		if parsed_url.scheme or parsed_url.netloc:
			raise ValueError('Symbol node connector paths must be relative')
		if parsed_url.fragment:
			raise ValueError('Symbol node connector paths must not include fragments')

		normalized_path = url_path.lstrip('/')
		self.node_config.assert_request_allowed(self.node_config.base_url)

		return normalized_path

	async def _retry_operation(  # pylint: disable=too-many-arguments,too-many-positional-arguments
		self,
		operation,
		description,
		retries=3,
		not_found_as_error=True,
		method='GET',
		category='other'
	):
		"""Retries a Symbol node operation with exponential backoff."""

		for attempt_index in range(retries):
			try:
				wait_seconds = await self._rate_limiter.wait_for_turn()
				self._record_performance('record_rate_limit_wait', wait_seconds or 0)
				self._record_performance('record_request_attempt', method, category)
				response = await operation()
				_raise_if_node_error(response, allow_not_found=not not_found_as_error)
				if not isinstance(response, dict) or 'code' not in response or 'message' not in response:
					self._record_performance('record_request_success')
				return response
			except NodeException as error:
				attempt = attempt_index + 1
				if retries == attempt:
					log.error(f'Failed {description} after {retries} attempts: {error}')
					raise

				wait_time = self._retry_delay * (2 ** attempt_index)
				self._record_performance('record_retry')
				log.warning(f'Error {description} (attempt {attempt}/{retries}): {error}. Retrying in {wait_time}s...')
				await asyncio.sleep(wait_time)

	async def get_symbol_node(self, url_path, property_name=None, not_found_as_error=True):
		"""Validates and dispatches a Symbol node GET request."""

		normalized_path = self._validate_symbol_node_path(url_path)
		return await self._retry_operation(
			lambda: self._symbol_connector.get(normalized_path, property_name, not_found_as_error),
			f'fetching Symbol node path {normalized_path}',
			not_found_as_error=not_found_as_error,
			method='GET',
			category=request_category('GET', normalized_path)
		)

	async def post_symbol_node(self, url_path, request_payload, property_name=None, not_found_as_error=True):
		"""Validates and dispatches a Symbol node POST request."""

		normalized_path = self._validate_symbol_node_path(url_path)
		return await self._retry_operation(
			lambda: self._symbol_connector.post(normalized_path, request_payload, property_name, not_found_as_error),
			f'posting Symbol node path {normalized_path}',
			not_found_as_error=not_found_as_error,
			method='POST',
			category=request_category('POST', normalized_path)
		)

	async def sync_block_headers(self, max_height=None):
		"""Synchronizes Symbol block headers under database workflow exclusion."""

		with self.symbol_db.workflow_lock():
			self.symbol_db.create_tables()
			self.symbol_db.recover_abandoned_account_refresh()
			await self._sync_block_headers_with_performance(max_height)
			self._prune_account_refresh_generations()

	async def _sync_block_headers_with_performance(self, max_height):
		performance = SyncPerformance(self._time_source)
		self._active_performance = performance
		try:
			await self._sync_block_headers(max_height)
			self._log_performance_event(performance, 'symbol_sync_completed', 'completed')
		except Exception as exception:
			try:
				sync_state = self.symbol_db.get_sync_state()
				if sync_state:
					self._record_performance('set_last_completed_height', sync_state['last_synced_height'])
					if sync_state['dirty_state_from_height'] is not None or 'repairing' == sync_state['status']:
						self.symbol_db.mark_sync_unhealthy()
			except Exception as state_error:  # pylint: disable=broad-exception-caught
				# Preserve the primary failure if the best-effort failure-state update also fails.
				log.error(f'Failed to record Symbol sync failure: {state_error}')
			performance.set_failed_phase()
			self._log_performance_event(performance, 'symbol_sync_failed', 'failed', exception)
			raise
		finally:
			self._active_performance = None

	async def _sync_block_headers(self, max_height=None):  # pylint: disable=too-many-branches,too-many-locals,too-many-statements
		"""Runs one non-overlapping Symbol block synchronization attempt."""

		self._record_performance('set_phase', 'chain_info_fetch')
		chain_info = await self.get_symbol_node('/chain/info')
		try:
			node_chain_height = self._parse_node_height(chain_info['height'], 'Malformed Symbol chain height in chain info')
			node_finalized_block = chain_info['latestFinalizedBlock']
			node_finalized_height = self._parse_node_height(
				node_finalized_block['height'], 'Malformed Symbol finalized height in chain info')
			node_finalized_hash = self._parse_node_block_hash(node_finalized_block['hash'])
			node_finalized_epoch = self._parse_node_finalization_number(
				node_finalized_block['finalizationEpoch'], 'finalizationEpoch')
			node_finalized_point = self._parse_node_finalization_number(
				node_finalized_block['finalizationPoint'], 'finalizationPoint')
			if node_chain_height < 1 or node_finalized_height < 0:
				raise ValueError('Symbol chain or finalized height is outside the valid range')

			if node_finalized_height > MAX_UINT64_VALUE:
				raise ValueError('Symbol finalized height exceeds uint64')

			if node_chain_height > MAX_UINT64_VALUE:
				raise ValueError('Symbol chain height exceeds uint64')

			if 0 == node_finalized_height and node_finalized_hash != bytes(32):
				raise ValueError('Symbol zero-height finalized block must have a zero hash')
		except Exception as exception:
			self._mark_stored_sync_state_unhealthy()
			raise SymbolRollbackError('Malformed Symbol finalized block in chain info') from exception
		if node_finalized_height > node_chain_height:
			self._mark_stored_sync_state_unhealthy()
			raise SymbolRollbackError('Node finalized height exceeds node chain height')
		chain_height = self._get_sync_chain_height(node_chain_height, max_height)
		if chain_height > MAX_POSTGRES_INT_VALUE:
			self._mark_stored_sync_state_unhealthy()
			raise SymbolRollbackError('Effective Symbol chain height exceeds PostgreSQL int range')

		# The finalized watermark is bounded by chain_height after validation and cap application.
		finalized_height, finalized_hash, finalized_epoch, finalized_point, is_finalization_capped = (
			self._get_finalized_watermark(
				node_finalized_height, chain_height, node_finalized_hash, node_finalized_epoch, node_finalized_point)
		)
		if not is_finalization_capped and (finalized_epoch > MAX_POSTGRES_INT_VALUE or finalized_point > MAX_POSTGRES_INT_VALUE):
			self._mark_stored_sync_state_unhealthy()
			raise SymbolRollbackError('Node finalization metadata exceeds PostgreSQL int range')

		self._record_performance('set_phase', 'network_properties_fetch')
		network_properties = await self._get_network_properties()
		finalization_epoch_grouping = None
		if is_finalization_capped:
			try:
				grouping_text = network_properties['chain']['votingSetGrouping']
				if not isinstance(grouping_text, str) or not re.fullmatch(r'[0-9]+', grouping_text):
					raise ValueError('Symbol chain.votingSetGrouping must be a positive integer string')

				finalization_epoch_grouping = int(grouping_text)
				if finalization_epoch_grouping <= 0:
					raise ValueError('Symbol chain.votingSetGrouping must be greater than zero')

				if finalization_epoch_grouping > MAX_UINT64_VALUE:
					raise ValueError('Symbol chain.votingSetGrouping exceeds uint64')

				if self._calculate_finalization_epoch(finalized_height, finalization_epoch_grouping) > MAX_POSTGRES_INT_VALUE:
					raise ValueError('Calculated Symbol finalization epoch exceeds PostgreSQL int range')
			except Exception as exception:
				self._mark_stored_sync_state_unhealthy()
				raise SymbolRollbackError('Invalid capped Symbol finalization epoch') from exception
		epoch_adjustment_seconds = self._parse_epoch_adjustment(network_properties)
		self._record_performance('set_phase', 'sync_state_read')
		raw_sync_state = self.symbol_db.get_sync_state()
		self._record_performance('set_phase', 'native_mosaic_fetch')
		native_mosaic_info = await self._get_native_mosaic_info()
		if is_finalization_capped and raw_sync_state:
			raw_last_synced_height = raw_sync_state['last_synced_height']
			if raw_last_synced_height and raw_last_synced_height >= finalized_height:
				finalized_hash = self.symbol_db.get_block_hash(finalized_height)

		dirty_state_from_height = raw_sync_state['dirty_state_from_height'] if raw_sync_state else None
		is_node_chain_shorter_than_dirty = (
			dirty_state_from_height is not None and node_chain_height < dirty_state_from_height)
		is_dirty_repair_blocked_by_cap = False
		if dirty_state_from_height is not None and not is_node_chain_shorter_than_dirty:
			is_dirty_repair_blocked_by_cap = max_height is not None and max_height < node_chain_height
		# A dirty marker gives only the tail's lower bound, so capped repair could change rows outside the operator scope.
		# When blocked by the cap, exclude the marker from this repair decision and skip unfinalized verification; finalized
		# safety checks still run. The persisted marker is then retained, status is set unhealthy, and forward sync is skipped.
		self._record_performance('set_phase', 'rollback_repair')
		start_height = await self._repair_from_recorded_finalized_anchor(
			raw_sync_state,
			finalized_height,
			finalized_hash,
			chain_height,
			dirty_state_from_height=None if is_dirty_repair_blocked_by_cap else dirty_state_from_height,
			node_chain_height=node_chain_height,
			node_finalized_height=node_finalized_height,
			node_finalized_hash=node_finalized_hash,
			max_height=max_height,
			should_verify_unfinalized=not is_dirty_repair_blocked_by_cap)
		if is_dirty_repair_blocked_by_cap:
			self.symbol_db.mark_sync_unhealthy()
			return

		bounded_sync_state = self._get_bounded_sync_state(raw_sync_state, chain_height)
		if not start_height:
			start_height = (
				bounded_sync_state['last_synced_height'] + 1
				if bounded_sync_state and bounded_sync_state['last_synced_height'] else 1)
		elif start_height <= chain_height:
			bounded_sync_state = {
				**(bounded_sync_state or {}),
				'last_synced_height': start_height - 1 if start_height > 1 else None,
				'last_synced_block_hash': self.symbol_db.get_block_hash(start_height - 1) if start_height > 1 else None
			}
		elif bounded_sync_state and start_height == chain_height + 1:
			bounded_sync_state = self.symbol_db.get_sync_state()
		self._active_performance.set_bounds(start_height, chain_height)

		self._record_performance('set_phase', 'block_sync')
		checkpoint_state = {
			'chain_height': chain_height,
			'node_finalized_height': node_finalized_height,
			'finalized_height': finalized_height,
			'finalized_hash': finalized_hash,
			'finalized_epoch': finalized_epoch,
			'finalized_point': finalized_point,
			'is_finalization_capped': is_finalization_capped,
			'finalization_epoch_grouping': finalization_epoch_grouping,
			'previous_checkpoint_height': (
				bounded_sync_state['last_synced_height']
				if bounded_sync_state and bounded_sync_state['last_synced_height'] else None)
		}
		last_synced_height, last_synced_block_hash = await self._sync_block_pages(
			start_height,
			chain_height,
			epoch_adjustment_seconds,
			native_mosaic_info,
			checkpoint_state)
		if last_synced_height is None and bounded_sync_state:
			last_synced_height = bounded_sync_state['last_synced_height']
			last_synced_block_hash = bounded_sync_state['last_synced_block_hash']
		self._record_performance('set_last_completed_height', last_synced_height)
		if is_finalization_capped:
			finalized_hash = last_synced_block_hash if finalized_height == last_synced_height else self.symbol_db.get_block_hash(finalized_height)
			if not finalized_hash:
				raise ValueError(f'Unable to determine finalized hash for height {finalized_height}')
			checkpoint_state = {**checkpoint_state, 'finalized_hash': finalized_hash}

		self._record_performance('set_phase', 'finalization_lock_cleanup')
		await self._sync_finalization_lock_cleanup(finalized_height)

		self._record_performance('set_phase', 'sync_state_write')
		self.symbol_db.upsert_sync_state(self._create_published_sync_state(
			checkpoint_state,
			last_synced_height,
			last_synced_block_hash))

	@staticmethod
	def _create_published_sync_state(
		checkpoint_state,
		last_synced_height,
		last_synced_block_hash
	):
		"""Builds sync state whose finalization fields do not exceed the persisted checkpoint."""

		finalized_height = checkpoint_state['finalized_height']
		finalized_hash = checkpoint_state['finalized_hash']
		finalized_epoch = checkpoint_state['finalized_epoch']
		finalized_point = checkpoint_state['finalized_point']
		if not last_synced_height:
			published_finalized_height = None
			published_finalized_hash = None
			published_finalized_epoch = None
			published_finalized_point = None
		elif finalized_height <= last_synced_height:
			published_finalized_height = finalized_height
			published_finalized_hash = finalized_hash or (
				last_synced_block_hash if finalized_height == last_synced_height else None)
			published_finalized_epoch = finalized_epoch
			published_finalized_point = finalized_point
		else:
			published_finalized_height = last_synced_height
			published_finalized_hash = last_synced_block_hash
			published_finalized_epoch = None
			published_finalized_point = None
		if checkpoint_state['is_finalization_capped'] and published_finalized_height:
			published_finalized_epoch = SymbolPuller._calculate_finalization_epoch(
				published_finalized_height,
				checkpoint_state['finalization_epoch_grouping'])
			published_finalized_point = None

		return {
			'status': 'healthy',
			'chain_height': checkpoint_state['chain_height'],
			'finalized_height': published_finalized_height,
			'finalized_hash': published_finalized_hash,
			'finalized_epoch': published_finalized_epoch,
			'finalized_point': published_finalized_point,
			'last_synced_height': last_synced_height,
			'last_synced_block_hash': last_synced_block_hash,
			'dirty_state_from_height': None
		}

	@staticmethod
	def _get_sync_chain_height(node_chain_height, max_height):
		if max_height is None:
			return node_chain_height
		if max_height < 1:
			raise ValueError('max_height must be greater than or equal to 1')

		return min(node_chain_height, max_height)

	@staticmethod
	def _get_finalized_watermark(
		node_finalized_height, chain_height, node_finalized_hash, node_finalized_epoch, node_finalized_point
	):
		if node_finalized_height > chain_height:
			return chain_height, None, None, None, True

		return (
			node_finalized_height,
			node_finalized_hash,
			node_finalized_epoch,
			node_finalized_point,
			False
		)

	@staticmethod
	def _calculate_finalization_epoch(height, grouping):
		"""Calculates the core finalization epoch for a positive height and grouping."""

		if 1 == height:
			return 1

		return 1 + (height + grouping - 1) // grouping

	def _get_bounded_sync_state(self, sync_state, chain_height):
		"""Returns the state used for this run's forward-sync watermark."""

		if not sync_state or not sync_state['last_synced_height'] or sync_state['last_synced_height'] <= chain_height:
			return sync_state

		return {
			**sync_state,
			'chain_height': chain_height,
			'last_synced_height': chain_height,
			'last_synced_block_hash': self.symbol_db.get_block_hash(chain_height)
		}

	async def _repair_from_recorded_finalized_anchor(
		self,
		sync_state,
		finalized_height,
		finalized_hash,
		chain_height,
		dirty_state_from_height=None,
		node_chain_height=None,
		node_finalized_height=None,
		node_finalized_hash=None,
		max_height=None,
		should_verify_unfinalized=True
	):  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals,too-many-branches,too-many-statements
		if sync_state and max_height is not None and (sync_state['finalized_height'] or 0) > max_height:
			raise self._rollback_error(sync_state, 'max_height is below the recorded finalized height')
		anchor_height = (sync_state['finalized_height'] or 0) if sync_state else 0
		latest_node_finalized_height = node_finalized_height if node_finalized_height is not None else finalized_height
		latest_node_finalized_hash = node_finalized_hash if node_finalized_hash is not None else finalized_hash
		anchor_hash = sync_state['finalized_hash'] if sync_state else None
		has_zero_anchor = sync_state and 0 == sync_state['finalized_height'] and anchor_hash is not None \
			and bytes(anchor_hash) == NEMESIS_PREVIOUS_BLOCK_HASH
		has_empty_initial_state = sync_state and 0 == sync_state['finalized_height'] \
			and not sync_state['last_synced_height'] and not anchor_hash

		if sync_state and anchor_height and latest_node_finalized_height < anchor_height:
			raise self._rollback_error(sync_state, 'Node finalized height is below the recorded finalized height')
		if sync_state and 0 == sync_state['finalized_height'] and not (has_zero_anchor or has_empty_initial_state):
			raise self._rollback_error(sync_state, 'Recorded zero-height finalized anchor has an inconsistent hash')
		if sync_state and not sync_state['last_synced_height'] and (anchor_height or anchor_hash) and not has_zero_anchor:
			raise self._rollback_error(sync_state, 'Recorded finalized anchor is missing from local sync state')

		if not sync_state or not sync_state['last_synced_height']:
			if dirty_state_from_height is None or not should_verify_unfinalized:
				return None

			return await self._repair_dirty_range_without_checkpoint(
				sync_state,
				dirty_state_from_height,
				chain_height,
				node_chain_height,
				node_finalized_height if node_finalized_height is not None else finalized_height,
				node_finalized_hash if node_finalized_hash is not None else finalized_hash,
				max_height)

		# The node's latest finalized watermark can be ahead of the explorer's saved tail.
		# Use the previously committed anchor as the verification floor; the incoming node
		# finalized height is only a new checkpoint candidate and must not skip saved rows.
		remote_anchor_hash = None
		if anchor_height and anchor_height > sync_state['last_synced_height']:
			raise self._rollback_error(sync_state, 'Recorded finalized anchor exceeds local saved height')
		if not anchor_height and anchor_hash and not has_zero_anchor:
			raise self._rollback_error(sync_state, 'Recorded finalized anchor hash has no height')
		if not anchor_height and not has_zero_anchor and sync_state['last_synced_height'] \
			and (node_finalized_height or finalized_height):
			raise self._rollback_error(sync_state, 'Recorded finalized anchor is missing from local sync state')
		verified_node_finalized_block = None
		try:
			if anchor_height:
				local_anchor_hash = self.symbol_db.get_block_hash(anchor_height)
				if not local_anchor_hash or not anchor_hash or bytes(local_anchor_hash) != bytes(anchor_hash):
					raise self._rollback_error(sync_state, 'Recorded finalized anchor is missing or inconsistent in local database')
				anchor_block = await self._get_node_block_evidence(anchor_height)
				remote_anchor_hash = anchor_block[0]
				if bytes(local_anchor_hash) != bytes(remote_anchor_hash):
					raise self._rollback_error(sync_state, 'Recorded finalized anchor hash does not match node block')
				if anchor_height == latest_node_finalized_height:
					verified_node_finalized_block = await self._verify_latest_node_finalized_block(
						sync_state,
						latest_node_finalized_height,
						latest_node_finalized_hash,
						anchor_block)
		except SymbolRollbackError:
			raise
		except Exception as exception:  # pylint: disable=broad-exception-caught
			raise self._rollback_error(sync_state, 'Unable to verify recorded finalized anchor') from exception
		local_saved_height = sync_state['last_synced_height']
		should_read_physical_tip = any((
			max_height is None,
			dirty_state_from_height is not None,
			chain_height > local_saved_height,
			latest_node_finalized_height > local_saved_height
		))
		if should_read_physical_tip:
			try:
				local_saved_height = self.symbol_db.get_max_block_height() or 0
			except Exception as exception:  # pylint: disable=broad-exception-caught
				self._mark_rollback_unhealthy(sync_state)
				message = 'Unable to verify persisted dirty block range' if dirty_state_from_height is not None \
					else 'Unable to verify persisted saved block range'
				raise SymbolRollbackError(message) from exception
		if 0 < latest_node_finalized_height <= local_saved_height:
			verified_node_finalized_block = await self._verify_latest_node_finalized_block(
				sync_state,
				latest_node_finalized_height,
				latest_node_finalized_hash,
				verified_node_finalized_block)
		if not should_verify_unfinalized:
			return None

		verify_start_height = anchor_height + 1
		local_saved_height = max(sync_state['last_synced_height'], local_saved_height)
		node_is_shorter = node_chain_height is not None and node_chain_height < local_saved_height
		verify_limit = node_chain_height if node_is_shorter else chain_height
		verify_end_height = min(local_saved_height, verify_limit)
		repair_height = None
		is_branch_mismatch = False
		confirmed_parent_hash = remote_anchor_hash if anchor_height else NEMESIS_PREVIOUS_BLOCK_HASH
		last_verified_height = anchor_height
		if verify_start_height <= verify_end_height:
			try:
				scan = await self._scan_saved_branch(
					verify_start_height, verify_end_height, confirmed_parent_hash,
					latest_node_finalized_height, verified_node_finalized_block)
				repair_height = scan.mismatch_height
				is_branch_mismatch = repair_height is not None
				last_verified_height = scan.last_verified_height
				confirmed_parent_hash = scan.last_verified_hash
			except Exception as exception:  # pylint: disable=broad-exception-caught
				raise self._rollback_error(sync_state, 'Unable to verify saved block range') from exception

		if repair_height is None and node_is_shorter:
			repair_height = node_chain_height + 1
			is_branch_mismatch = True

		if dirty_state_from_height is not None:
			dirty_repair_height = min(dirty_state_from_height, node_chain_height + 1)
			repair_height = dirty_repair_height if repair_height is None else min(repair_height, dirty_repair_height)

		if repair_height is not None:
			if repair_height <= anchor_height:
				raise self._rollback_error(sync_state, 'Rollback boundary is at or below recorded finalized height')

			self._guard_rollback_max_height(repair_height, sync_state, max_height)
			if latest_node_finalized_height > local_saved_height:
				verified_node_finalized_block = await self._verify_latest_node_finalized_block(
					sync_state,
					latest_node_finalized_height,
					latest_node_finalized_hash,
					verified_node_finalized_block)

			if repair_height <= latest_node_finalized_height:
				await self._verify_node_chain_to_finalized(
					sync_state,
					last_verified_height + 1,
					latest_node_finalized_height,
					confirmed_parent_hash,
					verified_node_finalized_block)

			return await self._repair_from_height(
				repair_height,
				sync_state,
				latest_node_finalized_height,
				is_branch_mismatch,
				is_branch_mismatch)

		return None

	async def _repair_dirty_range_without_checkpoint(
		self,
		sync_state,
		dirty_state_from_height,
		chain_height,
		node_chain_height,
		node_finalized_height,
		node_finalized_hash,
		max_height=None
	):  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals,too-many-branches,too-many-statements
		"""Verifies a partial first batch before retrying it without a stable checkpoint."""

		try:
			max_block_height = self.symbol_db.get_max_block_height() or 0
		except Exception as exception:  # pylint: disable=broad-exception-caught
			raise self._rollback_error(sync_state, 'Unable to verify persisted dirty block range') from exception

		node_is_shorter = node_chain_height < max_block_height
		verify_limit = node_chain_height if node_is_shorter else chain_height
		verify_end_height = min(max_block_height, verify_limit)
		latest_node_finalized_height = node_finalized_height or 0
		remote_finalized_block = None
		if latest_node_finalized_height and latest_node_finalized_height <= max_block_height:
			remote_finalized_block = await self._verify_latest_node_finalized_block(
				sync_state,
				latest_node_finalized_height,
				node_finalized_hash)

		first_mismatch_height = None
		branch_mismatch = node_is_shorter
		last_verified_height = 0
		last_verified_hash = NEMESIS_PREVIOUS_BLOCK_HASH
		scan_parent_hash = None
		if dirty_state_from_height <= verify_end_height:
			try:
				expected_parent_hash = NEMESIS_PREVIOUS_BLOCK_HASH if 1 == dirty_state_from_height else (
					await self._get_node_block_hash(dirty_state_from_height - 1))
				scan_parent_hash = expected_parent_hash
				scan = await self._scan_saved_branch(
					dirty_state_from_height, verify_end_height, expected_parent_hash,
					latest_node_finalized_height, remote_finalized_block)
				first_mismatch_height = scan.mismatch_height
				branch_mismatch = branch_mismatch or first_mismatch_height is not None
				last_verified_height = scan.last_verified_height
				last_verified_hash = scan.last_verified_hash
			except Exception as exception:  # pylint: disable=broad-exception-caught
				raise self._rollback_error(sync_state, 'Unable to verify persisted dirty block range') from exception

		repair_height = min(dirty_state_from_height, node_chain_height + 1)
		if first_mismatch_height is not None:
			repair_height = min(repair_height, first_mismatch_height)

		self._guard_rollback_max_height(repair_height, sync_state, max_height)
		if repair_height > 1:
			try:
				local_parent_hash = self.symbol_db.get_block_hash(repair_height - 1)
				if repair_height == dirty_state_from_height <= verify_end_height:
					remote_parent_hash = scan_parent_hash
				elif latest_node_finalized_height == repair_height - 1 and remote_finalized_block is not None:
					remote_parent_hash = remote_finalized_block[0]
				else:
					remote_parent_hash = await self._get_node_block_hash(repair_height - 1)

				if local_parent_hash is None or bytes(local_parent_hash) != remote_parent_hash:
					raise ValueError(f'Saved dirty parent does not match node block at height {repair_height - 1}')
			except Exception as exception:  # pylint: disable=broad-exception-caught
				raise self._rollback_error(sync_state, 'Unable to verify retained dirty parent') from exception

			if last_verified_height < repair_height - 1:
				last_verified_height = repair_height - 1
				last_verified_hash = remote_parent_hash

		if latest_node_finalized_height > max_block_height:
			remote_finalized_block = await self._verify_latest_node_finalized_block(
				sync_state,
				latest_node_finalized_height,
				node_finalized_hash,
				remote_finalized_block)

		if repair_height <= latest_node_finalized_height:
			await self._verify_node_chain_to_finalized(
				sync_state,
				last_verified_height + 1,
				latest_node_finalized_height,
				last_verified_hash,
				remote_finalized_block)

		if repair_height <= (node_finalized_height or 0) and branch_mismatch:
			return await self._repair_from_height(
				repair_height,
				sync_state,
				node_finalized_height,
				should_guard_finalized_lock_events=True,
				guard_artifact_state_gaps=True)

		return await self._repair_from_height(
			repair_height,
			sync_state,
			node_finalized_height,
			guard_artifact_state_gaps=branch_mismatch)

	async def _scan_saved_branch(self, start_height, end_height, parent_hash, finalized_height, finalized_block):
		"""Compares saved block hashes with node blocks linked from a confirmed parent."""

		expected_height = start_height
		last_verified_height = start_height - 1
		last_verified_hash = parent_hash
		for height, local_hash in self.symbol_db.get_block_hashes(start_height, end_height):
			if height != expected_height:
				return SavedBranchScan(expected_height, last_verified_height, last_verified_hash)

			if height == finalized_height and finalized_block is not None:
				if finalized_block[1] != bytes(last_verified_hash):
					raise ValueError(f'Symbol block previous hash does not match confirmed parent at height {height}')

				remote_hash = finalized_block[0]
			else:
				remote_hash = await self._get_node_block_hash(height, last_verified_hash)

			last_verified_height = height
			last_verified_hash = remote_hash
			if bytes(local_hash) != remote_hash:
				return SavedBranchScan(height, last_verified_height, last_verified_hash)

			expected_height += 1

		mismatch_height = expected_height if expected_height <= end_height else None
		return SavedBranchScan(mismatch_height, last_verified_height, last_verified_hash)

	async def _verify_node_chain_to_finalized(
		self, sync_state, start_height, finalized_height, expected_previous_hash, verified_finalized_block
	):
		"""Verifies paginated node blocks from the last confirmed parent through finality."""

		try:
			height = start_height
			while height <= finalized_height:
				if height == finalized_height and verified_finalized_block is not None:
					_, previous_hash = verified_finalized_block
					if previous_hash != bytes(expected_previous_hash):
						raise ValueError(
							f'Symbol block previous hash does not match confirmed parent at height {height}')

					break

				blocks = await self._get_block_page(height - 1)
				if not isinstance(blocks, list) or not blocks or len(blocks) > MAX_PAGE_SIZE:
					raise ValueError(f'Malformed Symbol block page at height {height}')

				required_count = min(MAX_PAGE_SIZE, finalized_height - height + 1)
				if len(blocks) < required_count:
					raise ValueError(f'Short Symbol block page before finalized height {finalized_height}')

				for block_response in blocks[:required_count]:
					block_hash, previous_hash = self._validate_node_block_evidence(height, block_response)
					if previous_hash != bytes(expected_previous_hash):
						raise ValueError(
							f'Symbol block previous hash does not match confirmed parent at height {height}')

					if height == finalized_height and verified_finalized_block is not None \
						and (block_hash, previous_hash) != verified_finalized_block:
						raise ValueError('Symbol finalized block page does not match validated block')

					expected_previous_hash = block_hash
					height += 1
		except Exception as exception:  # pylint: disable=broad-exception-caught
			raise self._rollback_error(sync_state, 'Unable to verify node branch through finalized height') from exception

	async def _verify_latest_node_finalized_block(self, sync_state, height, expected_hash, known_block=None):
		"""Verifies /chain/info finalized hash against one validated block response."""

		try:
			block_evidence = known_block or await self._get_node_block_evidence(height)
		except Exception as exception:  # pylint: disable=broad-exception-caught
			raise self._rollback_error(sync_state, 'Unable to verify latest node finalized block') from exception

		if expected_hash is None or block_evidence[0] != bytes(expected_hash):
			raise self._rollback_error(sync_state, 'Node finalized block hash does not match chain info')

		return block_evidence

	async def _get_node_block_hash(self, height, expected_previous_hash=None):
		"""Fetches and validates a node block hash, optionally checking its confirmed parent."""

		block_hash, previous_hash = await self._get_node_block_evidence(height)
		if expected_previous_hash is not None and previous_hash != bytes(expected_previous_hash):
			raise ValueError(f'Symbol block previous hash does not match confirmed parent at height {height}')

		return block_hash

	async def _get_node_block_evidence(self, height):
		"""Fetches a node block and returns its validated hash and previous block hash."""

		block_response = await self.get_symbol_node(f'/blocks/{height}')
		return self._validate_node_block_evidence(height, block_response)

	def _validate_node_block_evidence(self, height, block_response):
		"""Validates one block returned by a single-height or paginated request."""

		if not isinstance(block_response, dict) or not isinstance(block_response.get('block'), dict):
			raise ValueError(f'Malformed Symbol block response at height {height}')
		response_height = self._parse_node_height(
			block_response['block']['height'], f'Malformed Symbol block response height at height {height}')
		if response_height != height:
			raise ValueError(f'Symbol block response height does not match requested height {height}')
		return (
			self._parse_node_block_hash(block_response.get('meta', {}).get('hash')),
			self._parse_node_block_hash(block_response['block'].get('previousBlockHash')))

	async def _get_observed_chain_height(self):
		"""Bounds the node state that may have been seen by the preceding fetches."""

		chain_info = await self.get_symbol_node('/chain/info')
		error_message = 'Malformed Symbol chain height in chain info'
		height = self._parse_node_height(chain_info.get('height') if isinstance(chain_info, dict) else None, error_message)
		if not 1 <= height <= MAX_UINT64_VALUE:
			raise ValueError(error_message)

		return height

	@staticmethod
	def _create_sync_observation_if_ahead(persisted_height, refresh_from_height, observed_chain_height, observed_finalized_height):
		if not persisted_height or observed_chain_height <= persisted_height:
			return None

		# Raw uint64 node heights can exceed bigint. Every possible fork height still fits in int.
		return (
			persisted_height,
			refresh_from_height,
			min(observed_chain_height, MAX_POSTGRES_BIGINT_VALUE),
			min(observed_finalized_height, MAX_POSTGRES_BIGINT_VALUE))

	@staticmethod
	def _parse_node_height(height_value, error_message):
		if is_exact_integer(height_value):
			return int(height_value)

		if isinstance(height_value, str) and re.fullmatch(r'[0-9]+', height_value):
			return int(height_value)

		raise ValueError(error_message)

	@staticmethod
	def _parse_node_finalization_number(value, field_name):
		if not is_exact_integer(value) or not 0 <= value <= MAX_UINT32_FINALIZATION:
			raise ValueError(f'Symbol {field_name} must be a uint32 JSON integer')

		return value

	@staticmethod
	def _parse_node_block_hash(hash_text):
		if not isinstance(hash_text, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', hash_text):
			raise ValueError('Symbol block hash must contain exactly 64 hexadecimal characters')

		return bytes.fromhex(hash_text)

	def _guard_rollback_max_height(self, repair_height, sync_state, max_height):
		if max_height is None:
			return

		try:
			persisted_max_height = self.symbol_db.get_max_block_height() or 0
		except Exception as exception:  # pylint: disable=broad-exception-caught
			raise self._rollback_error(sync_state, 'Unable to verify persisted block range before capped rollback') from exception

		if persisted_max_height > max_height and repair_height <= persisted_max_height:
			raise self._rollback_error(sync_state, 'Rollback would delete persisted blocks above max_height')

	def _rollback_error(self, sync_state, message):
		"""Marks a rejected rollback unhealthy and returns the error for the caller to raise."""

		self._mark_rollback_unhealthy(sync_state)
		return SymbolRollbackError(message)

	def _mark_stored_sync_state_unhealthy(self):
		"""Marks the stored sync state unhealthy when one exists."""

		sync_state = self.symbol_db.get_sync_state()
		if sync_state:
			self._mark_rollback_unhealthy(sync_state)

	def _mark_rollback_unhealthy(self, sync_state):
		"""Marks a failed rollback check unhealthy without replacing its committed anchor."""

		try:
			self.symbol_db.upsert_sync_state({**sync_state, 'status': 'unhealthy'})
		except Exception as exception:  # pylint: disable=broad-exception-caught
			log.error(f'Failed to mark Symbol rollback state unhealthy: {exception}')

	async def _repair_from_height(  # pylint: disable=too-many-locals,too-many-positional-arguments
		self,
		height,
		sync_state,
		finalized_height=0,
		should_guard_finalized_lock_events=False,
		guard_artifact_state_gaps=False
	):
		# Namespaces, mosaics, and metadata have no broad re-dirty signal: only
		# registration, alias, supply, expiry, or metadata events touch their keys, and none may recur after a
		# fork. Re-fetch node state before the repair write and apply it in the same transaction, deleting an
		# artifact only when the node confirms it is gone.
		observed_height = height - 1  # Height one repairs against the genesis boundary at height zero.
		if should_guard_finalized_lock_events and height <= finalized_height and self.symbol_db.has_rollback_lock_events(height):
			raise self._rollback_error(
				sync_state,
				'Finalized rollback contains lock events whose pruned state cannot be reconstructed safely')
		if guard_artifact_state_gaps:
			try:
				if self.symbol_db.has_artifact_state_gaps(height):
					raise self._rollback_error(
						sync_state,
						'Rollback contains namespace or mosaic events whose missing current state cannot be reconstructed safely')
			except SymbolRollbackError:
				raise
			except Exception as exception:  # pylint: disable=broad-exception-caught
				raise self._rollback_error(sync_state, 'Unable to verify rollback namespace and mosaic state') from exception
		try:
			refresh_from_height = self.symbol_db.get_rollback_refresh_floor(height)
			refresh_entries = await self._fetch_rollback_refresh_entries(height, refresh_from_height, observed_height)
			repair_chain_height = await self._get_observed_chain_height()
			observation = self._create_sync_observation_if_ahead(
				observed_height, min(refresh_from_height, observed_height), repair_chain_height, sync_state['finalized_height'] or 0)
			self.symbol_db.repair_rollback_from_height(height, {
				**sync_state,
				'status': 'repairing',
				'last_synced_height': observed_height if observed_height > 0 else None,
				'last_synced_block_hash': self.symbol_db.get_block_hash(observed_height) if observed_height > 0 else None
			}, refresh_entries, observation=observation)
		except Exception:  # pylint: disable=broad-exception-caught
			self._mark_rollback_unhealthy(sync_state)
			raise
		return height

	async def _fetch_rollback_refresh_entries(self, height, refresh_from_height, observed_height):  # pylint: disable=too-many-locals
		# Earlier batches may have read state from the fork. Only widen candidate selection, never surviving history or deletes.
		account_addresses = self.symbol_db.get_rollback_account_addresses(refresh_from_height)
		beneficiary_timestamps = self.symbol_db.get_rollback_beneficiary_timestamps(height, account_addresses)
		dirty_addresses = {
			Address(address): beneficiary_timestamps.get(address) or datetime.min.replace(tzinfo=timezone.utc)
			for address in account_addresses
		}
		if self._active_performance:
			self._record_performance('set_phase', 'native_mosaic_fetch')
		native_mosaic_info = await self._get_native_mosaic_info()
		account_entries = await self._fetch_rollback_accounts(dirty_addresses, observed_height, native_mosaic_info)
		namespace_ids = self.symbol_db.get_namespace_ids_updated_from_height(refresh_from_height)
		namespace_entries = await self._fetch_dirty_namespaces(namespace_ids, observed_height)
		mosaic_ids = self.symbol_db.get_mosaic_ids_updated_from_height(refresh_from_height)
		mosaic_ids.extend(self.symbol_db.get_rollback_inflation_mosaic_ids(refresh_from_height))
		mosaic_ids = list(dict.fromkeys(mosaic_ids))
		mosaic_entries = await self._fetch_dirty_mosaics(
			mosaic_ids, observed_height, should_confirm_missing_mosaics=True)
		metadata_keys = self._union_metadata_keys(
			self.symbol_db.get_metadata_keys_updated_from_height(refresh_from_height),
			self.symbol_db.get_confirmed_metadata_keys_since(refresh_from_height))
		metadata_entries = await self._fetch_dirty_metadata(metadata_keys, observed_height)
		# Current rows recover Lock state still present after the fork. Finalized ranges with lock history
		# are rejected above because finalization cleanup can erase keys that receipts cannot reconstruct.
		hash_lock_keys = self.symbol_db.get_hash_lock_hashes_updated_from_height(refresh_from_height)
		secret_lock_keys = self.symbol_db.get_secret_lock_search_keys_updated_from_height(refresh_from_height)
		hash_lock_entries = await self._fetch_dirty_hash_locks(hash_lock_keys, observed_height)
		secret_lock_entries = await self._fetch_dirty_secret_locks(secret_lock_keys, observed_height)
		# Restrictions need both current rows and persisted transaction child rows: an orphaned branch can
		# have deleted a current row before the rollback, leaving the transaction-derived logical key as
		# the only way to fetch and restore that state before the destructive rollback transaction.
		mosaic_restriction_keys = set(self.symbol_db.get_mosaic_restriction_keys_updated_from_height(refresh_from_height))
		mosaic_restriction_keys.update(self.symbol_db.get_confirmed_mosaic_restriction_keys_since(refresh_from_height))
		mosaic_restriction_entries = await self._fetch_dirty_mosaic_restrictions(
			list(mosaic_restriction_keys), observed_height)
		# An orphaned transaction can remove an account's last rule and its current row.
		# The persisted transaction signer is then the only source for its address.
		account_restriction_addresses = set(self.symbol_db.get_account_restriction_addresses_updated_from_height(refresh_from_height))
		account_restriction_addresses.update(self.symbol_db.get_confirmed_account_restriction_addresses_since(refresh_from_height))
		if refresh_from_height < height:
			log.info(
				f'Expanded Symbol rollback refresh fork_height={height} refresh_from_height={refresh_from_height} '
				f'accounts={len(account_addresses)} namespaces={len(namespace_ids)} mosaics={len(mosaic_ids)} metadata={len(metadata_keys)} '
				f'hash_locks={len(hash_lock_keys)} secret_locks={len(secret_lock_keys)} '
				f'mosaic_restrictions={len(mosaic_restriction_keys)} account_restrictions={len(account_restriction_addresses)}')

		account_restriction_entries = await self._fetch_dirty_account_restrictions(
			list(account_restriction_addresses), observed_height)
		return RollbackRefreshEntries(
			namespace_entries,
			mosaic_entries,
			metadata_entries,
			hash_lock_entries,
			secret_lock_entries,
			mosaic_restriction_entries,
			account_entries,
			account_restriction_entries=account_restriction_entries)

	async def _fetch_rollback_accounts(  # pylint: disable=too-many-locals
		self, dirty_addresses, observed_height, native_mosaic_info):
		"""Fetches old-branch accounts with explicit not-found checks before rollback writes."""

		addresses = list(dirty_addresses)
		entries = []
		for chunk_start in range(0, len(addresses), ACCOUNT_BATCH_FETCH_SIZE):
			chunk = addresses[chunk_start:chunk_start + ACCOUNT_BATCH_FETCH_SIZE]
			response = await self.post_symbol_node('/accounts', {'addresses': [str(address) for address in chunk]})
			if not isinstance(response, list):
				raise ValueError('Malformed Symbol accounts batch response during rollback')
			account_items_by_address = {}
			requested_addresses = {requested.bytes for requested in chunk}
			for item in response:
				address = bytes.fromhex(item['account']['address'])
				if address not in requested_addresses or address in account_items_by_address:
					raise ValueError('Unexpected or duplicate Symbol account in rollback batch response')
				account_items_by_address[address] = item

			for address in chunk:
				address_bytes = address.bytes
				item = account_items_by_address.get(address_bytes)
				if item is None:
					item = await self.get_symbol_node(f'/accounts/{address}', not_found_as_error=False)
					if _is_not_found_response(item):
						entries.append({
							'address': address_bytes,
							'account_row': None,
							'mosaic_rows': [],
							'overwrite_is_harvesting_active': True,
							'multisig_row': None
						})
						continue
					if not isinstance(item, dict) or 'account' not in item:
						raise ValueError(f'Malformed Symbol account lookup response for {address}')
					if bytes.fromhex(item['account']['address']) != address_bytes:
						raise ValueError(f'Symbol account lookup returned a different address for {address}')

				multisig_response = await self.get_symbol_node(
					f'/account/{address}/multisig', not_found_as_error=False)
				is_valid_multisig_response = isinstance(multisig_response, dict) and isinstance(
					multisig_response.get('multisig'), dict)
				if not _is_not_found_response(multisig_response) and not is_valid_multisig_response:
					raise ValueError(f'Malformed Symbol multisig response for {address}')
				account_row, mosaic_rows = create_account_row(
					item,
					self.symbol_facade.network,
					observed_height,
					native_mosaic_info.id,
					native_mosaic_info.divisibility)
				harvested_block_timestamp = dirty_addresses[address]
				account_row['is_harvesting_active'] = self._is_harvested_block_within_active_window(
					harvested_block_timestamp)
				entries.append({
					'address': address_bytes,
					'account_row': account_row,
					'mosaic_rows': mosaic_rows,
					'overwrite_is_harvesting_active': True,
					'multisig_row': None if _is_not_found_response(multisig_response) else create_multisig_row(
						address_bytes,
						multisig_response['multisig'],
						observed_height)
				})

		return entries

	async def _sync_block_pages(  # pylint: disable=too-many-locals
		self,
		start_height,
		chain_height,
		epoch_adjustment_seconds,
		native_mosaic_info,
		checkpoint_state
	):
		last_synced_height = None
		last_synced_block_hash = None
		all_offsets = range(start_height - 1, chain_height, MAX_PAGE_SIZE)
		previous_block_hash = self.symbol_db.get_block_hash(start_height - 1) if start_height > 1 else None

		for batch_start in range(0, len(all_offsets), BLOCK_PAGE_FETCH_CONCURRENCY):
			batch_offsets = all_offsets[batch_start:batch_start + BLOCK_PAGE_FETCH_CONCURRENCY]
			batch = self._active_performance.start_batch(
				batch_offsets[0] + 1,
				min(chain_height, batch_offsets[-1] + MAX_PAGE_SIZE))
			is_final_batch = False
			try:
				with batch.measure('block_fetch_ms', 'block_fetch'):
					pages = await asyncio.gather(*[self._get_block_page(offset) for offset in batch_offsets])

					batch_rows = []
					for offset, blocks in zip(batch_offsets, pages):
						if not blocks:
							raise ValueError(f'Expected Symbol blocks at offset {offset} before chain height {chain_height}')

						rows = [
							create_block_row(block, epoch_adjustment_seconds, self.symbol_facade.network)
							for block in blocks
							if int(block['block']['height']) <= chain_height
						]
						if not rows:
							raise ValueError(
								f'Symbol block page at offset {offset} does not contain blocks at or below chain height {chain_height}')

						self._validate_block_page(rows, offset + 1)
						previous_block_hash = self._validate_block_chain(rows, previous_block_hash)
						last_row = rows[-1]
						if len(blocks) < MAX_PAGE_SIZE and last_row['height'] < chain_height:
							raise ValueError(
								f'Short Symbol block page ended at height {last_row["height"]} before chain height {chain_height}')

						batch_rows.extend(rows)
						batch.set_count('block_count', len(batch_rows))
						last_synced_height = last_row['height']
						last_synced_block_hash = last_row['hash']

						if len(blocks) < MAX_PAGE_SIZE:
							batch.set_range(batch_rows[0]['height'], batch_rows[-1]['height'])
							is_final_batch = True
							break
			except Exception as exception:
				# Ranges aren't known until the entire block-fetch window is available.
				self._active_performance.fail_batch(batch)
				self._log_performance_event(
					batch, 'symbol_sync_batch_failed', 'failed', exception)
				raise

			await self._sync_block_rows_in_ranges(
				batch_rows, epoch_adjustment_seconds, native_mosaic_info, checkpoint_state, batch)
			if is_final_batch:
				return last_synced_height, last_synced_block_hash

		return last_synced_height, last_synced_block_hash

	async def _sync_block_rows_in_ranges(
		self,
		block_rows,
		epoch_adjustment_seconds,
		native_mosaic_info,
		checkpoint_state,
		batch
	):
		"""Completes and checkpoints each transaction-count-limited block range."""

		block_ranges = self._split_block_rows_by_transaction_count(block_rows, self._max_transactions_per_batch)
		# Attribute the shared block-prefetch timing and request counts to the first range only.
		for range_index, range_rows in enumerate(block_ranges):
			if range_index:
				batch = self._active_performance.start_batch(
					range_rows[0]['height'], range_rows[-1]['height'])
			else:
				batch.set_range(range_rows[0]['height'], range_rows[-1]['height'])
			batch.set_count('block_count', len(range_rows))
			try:
				await self._sync_block_batch_with_dirty_state(
					range_rows, epoch_adjustment_seconds, native_mosaic_info, batch, checkpoint_state)
				self._checkpoint_sync_batch(range_rows, checkpoint_state, batch)
				self._record_performance('complete_batch', batch)
				self._record_performance('set_last_completed_height', batch.end_height)
				self._log_performance_event(
					batch, 'symbol_sync_batch_completed', 'completed')
			except Exception as exception:
				self._active_performance.fail_batch(batch)
				self._log_performance_event(
					batch, 'symbol_sync_batch_failed', 'failed', exception)
				raise

	@staticmethod
	def _split_block_rows_by_transaction_count(block_rows, max_transactions_per_batch=DEFAULT_MAX_TRANSACTIONS_PER_BATCH):
		"""Partitions contiguous block rows using their embedded-inclusive transaction counts."""

		if not block_rows:
			return []

		ranges = []
		current_range = []
		current_transaction_count = 0
		for row in block_rows:
			transaction_count = row['total_transactions_count']
			if current_range and current_transaction_count + transaction_count > max_transactions_per_batch:
				ranges.append(current_range)
				current_range = []
				current_transaction_count = 0

			current_range.append(row)
			current_transaction_count += transaction_count

		if current_range:
			ranges.append(current_range)

		return ranges

	def _checkpoint_sync_batch(self, batch_rows, checkpoint_state, batch):
		"""Publishes a completely written batch before performance state or later work advances."""

		last_row = batch_rows[-1]
		self._validate_new_finalized_block_hash(last_row['height'], checkpoint_state)
		batch.set_phase('checkpoint_commit')
		published_state = self._create_published_sync_state(checkpoint_state, last_row['height'], last_row['hash'])
		self.symbol_db.checkpoint_sync_state(published_state)

	def _validate_new_finalized_block_hash(self, batch_end_height, checkpoint_state):
		"""Rejects a newly covered finalized hash that disagrees with persisted block evidence."""

		if checkpoint_state['is_finalization_capped'] or not checkpoint_state['finalized_hash']:
			return

		finalized_height = checkpoint_state['finalized_height']
		previous_checkpoint_height = checkpoint_state['previous_checkpoint_height'] or 0
		if finalized_height <= previous_checkpoint_height or finalized_height > batch_end_height:
			return

		local_hash = self.symbol_db.get_block_hash(finalized_height)
		if not local_hash:
			raise SymbolRollbackError('Finalized block is missing from local database')
		if bytes(local_hash) != bytes(checkpoint_state['finalized_hash']):
			raise SymbolRollbackError('Finalized block hash does not match local database')

	async def _sync_block_batch_with_dirty_state(  # pylint: disable=too-many-locals,too-many-statements
		self,
		batch_rows,
		epoch_adjustment_seconds,
		native_mosaic_info,
		batch,
		checkpoint_state
	):
		node_finalized_height = checkpoint_state['node_finalized_height']
		expected_transaction_counts = {
			row['height']: TransactionCountExpectation(row['transactions_count'], row['total_transactions_count'])
			for row in batch_rows
		}
		with batch.measure('transaction_fetch_ms', 'transaction_fetch'):
			transaction_rows_by_height = await self._get_transaction_rows_by_height(
				batch_rows[0]['height'],
				batch_rows[-1]['height'],
				epoch_adjustment_seconds,
				expected_transaction_counts,
				checkpoint_state['finalized_height']
			)
			batch.set_count('transaction_count', sum(len(rows) for rows in transaction_rows_by_height.values()))
		with batch.measure('receipt_fetch_ms', 'receipt_fetch'):
			receipt_rows_by_height = await self._get_receipt_rows_by_height(
				batch_rows[0]['height'], batch_rows[-1]['height'])
			batch.set_count('receipt_count', sum(len(rows) for rows in receipt_rows_by_height.values()))
		with batch.measure('resolution_fetch_ms', 'resolution_fetch'):
			await self._resolve_transaction_rows_for_batch(transaction_rows_by_height)
		batch.set_phase('dirty_key_collection')
		dirty_addresses = self._collect_dirty_addresses_for_batch(
			batch_rows,
			transaction_rows_by_height,
			receipt_rows_by_height)
		batch.set_count('dirty_account_count', len(dirty_addresses))
		observed_height = max(row['height'] for row in batch_rows)
		with batch.measure('account_fetch_ms', 'account_fetch'):
			dirty_account_rows = await self._fetch_dirty_accounts_for_batch(
				dirty_addresses,
				observed_height,
				native_mosaic_info)
		dirty_namespace_ids = self._expand_dirty_namespace_ids(
			self._collect_dirty_namespace_ids_for_batch(transaction_rows_by_height, receipt_rows_by_height))
		batch.set_count('dirty_namespace_count', len(dirty_namespace_ids))
		with batch.measure('namespace_fetch_ms', 'namespace_fetch'):
			dirty_namespace_entries = await self._fetch_dirty_namespaces(dirty_namespace_ids, observed_height)
		dirty_mosaic_ids = self._collect_dirty_mosaic_ids_for_batch(transaction_rows_by_height, receipt_rows_by_height)
		batch.set_count('dirty_mosaic_count', len(dirty_mosaic_ids))
		with batch.measure('mosaic_fetch_ms', 'mosaic_fetch'):
			dirty_mosaic_entries = await self._fetch_dirty_mosaics(dirty_mosaic_ids, observed_height)
		dirty_metadata_keys = self._collect_dirty_metadata_keys_for_batch(transaction_rows_by_height)
		batch.set_count('dirty_metadata_count', len(dirty_metadata_keys))
		with batch.measure('metadata_fetch_ms', 'metadata_fetch'):
			dirty_metadata_entries = await self._fetch_dirty_metadata(dirty_metadata_keys, observed_height)
		dirty_lock_keys = self._collect_dirty_lock_keys_for_batch(transaction_rows_by_height)
		batch.set_count('dirty_hash_lock_count', len(dirty_lock_keys.hash_keys))
		batch.set_count('dirty_secret_lock_count', len(dirty_lock_keys.secret_keys))
		with batch.measure('hash_lock_fetch_ms', 'hash_lock_fetch'):
			dirty_hash_lock_entries = await self._fetch_dirty_hash_locks(
				list(dirty_lock_keys.hash_keys), observed_height)
		with batch.measure('secret_lock_fetch_ms', 'secret_lock_fetch'):
			dirty_secret_lock_entries = await self._fetch_dirty_secret_locks(
				list(dirty_lock_keys.secret_keys), observed_height)
		dirty_mosaic_restriction_keys = self._collect_dirty_mosaic_restriction_keys_for_batch(
			transaction_rows_by_height)
		batch.set_count('dirty_mosaic_restriction_count', len(dirty_mosaic_restriction_keys))
		with batch.measure('mosaic_restriction_fetch_ms', 'mosaic_restriction_fetch'):
			dirty_mosaic_restriction_entries = await self._fetch_dirty_mosaic_restrictions(
				list(dirty_mosaic_restriction_keys), observed_height)
		dirty_account_restriction_addresses = self._collect_dirty_account_restriction_addresses_for_batch(
			transaction_rows_by_height)
		batch.set_count('dirty_account_restriction_count', len(dirty_account_restriction_addresses))
		with batch.measure('account_restriction_fetch_ms', 'account_restriction_fetch'):
			dirty_account_restriction_entries = await self._fetch_dirty_account_restrictions(
				dirty_account_restriction_addresses, observed_height)
		with batch.measure('observation_fetch_ms', 'observation_fetch'):
			observed_chain_height = await self._get_observed_chain_height()

		with batch.measure('db_write_total_ms', 'db_write'):
			self.symbol_db.mark_sync_write_intent(batch_rows[0]['height'])
			observation = self._create_sync_observation_if_ahead(
				observed_height, batch_rows[0]['height'], observed_chain_height, node_finalized_height)
			if observation is not None:
				self.symbol_db.record_sync_observation(*observation)

			with batch.measure('block_transaction_receipt_write_ms', 'db_write'):
				self._sync_block_batch(batch_rows, transaction_rows_by_height, receipt_rows_by_height)
			with batch.measure('account_multisig_write_ms', 'db_write'):
				self._write_dirty_accounts_for_batch(dirty_account_rows)
			with batch.measure('current_state_write_ms', 'db_write'):
				self.symbol_db.apply_namespace_entries(dirty_namespace_entries)
				self._write_dirty_mosaics(dirty_mosaic_entries)
				self._write_dirty_metadata(dirty_metadata_entries)
				self._write_dirty_hash_locks(dirty_hash_lock_entries)
				self._write_dirty_secret_locks(dirty_secret_lock_entries)
				self._write_dirty_mosaic_restrictions(dirty_mosaic_restriction_entries)
				self._write_dirty_account_restrictions(dirty_account_restriction_entries)

	async def _sync_finalization_lock_cleanup(self, finalized_height):
		"""Reconciles all current Lock rows whose end height has reached finalization."""

		hash_lock_keys = self.symbol_db.get_hash_lock_hashes_reaching_finalized_height(finalized_height)
		secret_lock_keys = self.symbol_db.get_secret_lock_search_keys_reaching_finalized_height(finalized_height)
		# Fetch every replacement before the first cleanup write so a failed request leaves all state untouched.
		hash_lock_entries = await self._fetch_dirty_hash_locks(hash_lock_keys, finalized_height)
		secret_lock_entries = await self._fetch_dirty_secret_locks(secret_lock_keys, finalized_height)
		self.symbol_db.apply_finalization_lock_entries(hash_lock_entries, secret_lock_entries)

	def _sync_block_batch(self, batch_rows, transaction_rows_by_height, receipt_rows_by_height):
		"""Writes previously-fetched block, transaction, and receipt rows for one batch.

		Takes already-fetched rows rather than fetching them itself so all of a batch's network
		fetches complete before any of its writes begin — a mid-batch fetch failure leaves no partial writes.
		The reward is written with the block row because the receipts were already fetched.
		"""

		block_rows = [
			{**row, 'block_reward': self._calculate_block_reward(receipt_rows_by_height.get(row['height'], []))}
			for row in batch_rows
		]
		self.symbol_db.upsert_blocks(block_rows)
		self._upsert_transactions_for_batch(batch_rows, transaction_rows_by_height)
		self._upsert_receipts_for_batch(batch_rows, receipt_rows_by_height)

	def _upsert_transactions_for_batch(self, block_rows, rows_by_height):
		for row in block_rows:
			self.symbol_db.upsert_transactions_for_height(row['height'], rows_by_height.get(row['height'], []))

	async def _get_transaction_rows_by_height(  # pylint: disable=too-many-locals
		self,
		start_height,
		end_height,
		epoch_adjustment_seconds,
		expected_transaction_counts,
		observed_finalized_height=None
	):
		# Source: _symbol/openapi/spec/schemas/Pagination.yml and TransactionPage.yml at 0f4c95e7098bbd84a8ceb9e2a101496bdfe662cf.
		# Symbol pagination exposes pageNumber/pageSize only; finalized ranges derive page count from block metadata.
		expected_total = sum(expectation.total_count for expectation in expected_transaction_counts.values())
		is_finalized_range = is_exact_integer(observed_finalized_height) and observed_finalized_height >= end_height
		page_results = {1: await self._get_transaction_page(start_height, end_height, 1)}
		if is_finalized_range:
			page_count = max(1, (expected_total + MAX_PAGE_SIZE - 1) // MAX_PAGE_SIZE)
			self._validate_transaction_page_count(page_results[1], 1, self._expected_transaction_page_size(expected_total, 1))
			if page_count > 1:
				await self._get_transaction_pages_bounded(
					start_height,
					end_height,
					expected_total,
					end_page_number=page_count,
					page_results=page_results)
		else:
			page_number = 1
			while len(page_results[page_number]) == MAX_PAGE_SIZE:
				page_number += 1
				page_results[page_number] = await self._get_transaction_page(start_height, end_height, page_number)
			page_count = len(page_results)

		items = [
			item
			for page_number in range(1, page_count + 1)
			for item in page_results[page_number]
		]
		if len(items) != expected_total:
			raise ValueError(f'Expected {expected_total} Symbol transactions, received {len(items)}')

		rows_by_height = {}
		seen_transaction_keys = set()
		for item in items:
			if not isinstance(item, dict):
				raise ValueError('Malformed Symbol transaction item')

			row = create_transaction_row(item, self.symbol_facade.network, epoch_adjustment_seconds)
			transaction_key = self._transaction_identity(row)
			if transaction_key in seen_transaction_keys:
				raise ValueError(f'Duplicate Symbol transaction at height {row["height"]}')

			seen_transaction_keys.add(transaction_key)
			if not start_height <= row['height'] <= end_height:
				raise ValueError(f'Symbol transaction height {row["height"]} is outside requested range')

			rows_by_height.setdefault(row['height'], []).append(row)
			self._record_performance('add_count', 'transaction_count', 1)

		for height, expected_counts in expected_transaction_counts.items():
			rows_at_height = rows_by_height.get(height, [])
			actual_top_level_count = sum(not row['is_embedded'] for row in rows_at_height)
			if actual_top_level_count != expected_counts.top_level_count:
				raise ValueError(
					f'Expected {expected_counts.top_level_count} top-level Symbol transactions at height {height}, '
					f'received {actual_top_level_count}')
			if len(rows_at_height) != expected_counts.total_count:
				raise ValueError(
					f'Expected {expected_counts.total_count} total Symbol transactions at height {height}, '
					f'received {len(rows_at_height)}')

		return rows_by_height

	@staticmethod
	def _expected_transaction_page_size(expected_total, page_number):
		page_start = (page_number - 1) * MAX_PAGE_SIZE
		return max(0, min(MAX_PAGE_SIZE, expected_total - page_start))

	async def _get_transaction_page(self, start_height, end_height, page_number):
		response = await self.get_symbol_node(
			f'/transactions/confirmed?fromHeight={start_height}&toHeight={end_height}'
			f'&pageSize={MAX_PAGE_SIZE}&pageNumber={page_number}&order=asc&embedded=true'
		)
		if not isinstance(response, dict) or 'data' not in response or 'pagination' not in response:
			raise ValueError('Malformed Symbol transaction page response')

		items = response['data']
		pagination = response['pagination']
		if not isinstance(items, list) or not isinstance(pagination, dict):
			raise ValueError('Malformed Symbol transaction page response')
		if 'pageNumber' not in pagination or 'pageSize' not in pagination:
			raise ValueError('Malformed Symbol transaction pagination')
		if not is_exact_integer(pagination['pageNumber']) or not is_exact_integer(pagination['pageSize']):
			raise ValueError('Invalid Symbol transaction pagination')
		if pagination['pageNumber'] != page_number:
			raise ValueError(
				f'Symbol transaction page number {pagination["pageNumber"]} does not match requested page {page_number}')
		if pagination['pageSize'] != MAX_PAGE_SIZE:
			raise ValueError('Symbol transaction page size does not match requested page size')
		if len(items) > MAX_PAGE_SIZE:
			raise ValueError('Symbol transaction page data exceeds requested page size')

		return items

	@staticmethod
	def _validate_transaction_page_count(items, page_number, expected_count):
		if len(items) != expected_count:
			raise ValueError(
				f'Expected {expected_count} transactions on Symbol transaction page {page_number}, received {len(items)}')

	async def _get_transaction_pages_bounded(
		self,
		start_height,
		end_height,
		expected_total,
		end_page_number,
		page_results
	):
		next_page_number = 2
		allocation_lock = asyncio.Lock()

		async def fetch_pages():
			nonlocal next_page_number
			while True:
				async with allocation_lock:
					if next_page_number > end_page_number:
						return
					page_number = next_page_number
					next_page_number += 1

				items = await self._get_transaction_page(start_height, end_height, page_number)
				self._validate_transaction_page_count(
					items,
					page_number,
					self._expected_transaction_page_size(expected_total, page_number))
				page_results[page_number] = items

		worker_count = min(TRANSACTION_PAGE_FETCH_CONCURRENCY, end_page_number - 1)
		workers = [asyncio.create_task(fetch_pages()) for _ in range(worker_count)]
		try:
			await asyncio.gather(*workers)
		except BaseException:  # pylint: disable=broad-exception-caught
			await self._cancel_transaction_page_workers(workers)
			raise

	@staticmethod
	async def _cancel_transaction_page_workers(workers):
		for worker in workers:
			if not worker.done():
				worker.cancel()

		cleanup = asyncio.gather(*workers, return_exceptions=True)
		# Preserve the original page-fetch exception by draining workers despite one cancellation during cleanup.
		# Retry the shielded wait once; another cancellation during that retry propagates instead,
		# so worker collection is not guaranteed under repeated cancellation.
		try:
			await asyncio.shield(cleanup)
		except asyncio.CancelledError:
			await asyncio.shield(cleanup)

	@staticmethod
	def _transaction_identity(row):
		if row['is_embedded']:
			return 'embedded', row['aggregate_hash'], row['embedded_index']

		return 'top_level', row['hash']

	async def _get_block_page(self, offset):
		response = await self.get_symbol_node(f'/blocks?pageSize={MAX_PAGE_SIZE}&offset={offset}&orderBy=height')
		return self._get_node_page_data(response, 'Malformed Symbol block page response')

	async def _get_receipt_rows_by_height(self, start_height, end_height):
		statement_items = []
		page_number = 1
		while True:
			response = await self.get_symbol_node(
				f'/statements/transaction?fromHeight={start_height}&toHeight={end_height}'
				f'&pageSize={MAX_PAGE_SIZE}&pageNumber={page_number}'
			)
			items = self._get_node_page_data(response, 'Malformed Symbol statement page response')
			statement_items.extend(items)
			if len(items) < MAX_PAGE_SIZE:
				break

			page_number += 1

		rows_by_height = defaultdict(list)
		for statement_item in statement_items:
			for row in create_receipt_rows(statement_item):
				rows_by_height[row['height']].append(row)

		return dict(rows_by_height)

	async def _get_resolution_statements(self, request):
		resolution_entries_by_unresolved = {}
		page_number = 1
		while True:
			response = await self.get_symbol_node(
				f'/statements/resolutions/{request.kind}?height={request.height}&pageSize={MAX_PAGE_SIZE}&pageNumber={page_number}'
			)
			items = self._get_node_page_data(response, f'Malformed Symbol {request.kind} resolution page response')
			for item in items:
				statement = item['statement']
				resolution_entries_by_unresolved[statement['unresolved'].upper()] = statement['resolutionEntries']

			if len(items) < MAX_PAGE_SIZE:
				return resolution_entries_by_unresolved

			page_number += 1

	@staticmethod
	def _get_node_page_data(response, error_message):
		if not isinstance(response, dict) or 'data' not in response:
			raise ValueError(error_message)

		return response['data']

	@staticmethod
	def _transaction_resolution_source(row, top_level_rows_by_hash):
		if not row['is_embedded']:
			return TransactionSource(row['block_index'] + 1, 0)

		parent_row = top_level_rows_by_hash.get(row['aggregate_hash'])
		if parent_row is None:
			raise ValueError(f'Missing aggregate transaction for embedded transaction at height {row["height"]}')

		return TransactionSource(parent_row['block_index'] + 1, row['embedded_index'] + 1)

	@staticmethod
	def _resolve_transaction_alias(statements, unresolved_hex, source, kind, height):
		if unresolved_hex not in statements:
			raise ValueError(f'Missing Symbol {kind} resolution at height {height} for unresolved {unresolved_hex}')

		resolved = select_resolution_entry(statements[unresolved_hex], source.primary_id, source.secondary_id)
		if resolved is None:
			raise ValueError(f'Missing Symbol {kind} resolution entry at height {height} for unresolved {unresolved_hex}')

		return resolved

	@staticmethod
	def _alias_values_for_transaction_row(row):
		addresses = [
			*(address_row['address'] for address_row in row['address_rows']),
			row['recipient_address'],
			row['target_address']
		]
		alias_addresses = {
			address
			for address in addresses
			if address is not None and Address(address).is_alias()
		}
		alias_mosaic_ids = {
			mosaic_row['mosaic_id']
			for mosaic_row in row['mosaic_rows']
			if is_alias_mosaic_id(mosaic_row['mosaic_id'])
		}
		return alias_addresses, alias_mosaic_ids

	@classmethod
	def _alias_values_for_transaction_rows(cls, transaction_rows):
		alias_addresses = set()
		alias_mosaic_ids = set()
		for row in transaction_rows:
			row_alias_addresses, row_alias_mosaic_ids = cls._alias_values_for_transaction_row(row)
			alias_addresses.update(row_alias_addresses)
			alias_mosaic_ids.update(row_alias_mosaic_ids)

		return alias_addresses, alias_mosaic_ids

	def _resolve_transaction_row(self, row, top_level_rows_by_hash, resolution_statements, height):
		alias_addresses, alias_mosaic_ids = self._alias_values_for_transaction_row(row)
		if not alias_addresses and not alias_mosaic_ids:
			return

		source = self._transaction_resolution_source(row, top_level_rows_by_hash)
		if alias_addresses:
			def _resolve_transaction_alias_address(address):
				resolved_hex = self._resolve_transaction_alias(
					resolution_statements.address,
					address.hex().upper(),
					source,
					'address',
					height)
				return bytes.fromhex(resolved_hex)

			for address_row in row['address_rows']:
				if address_row['address'] in alias_addresses:
					address_row['address'] = _resolve_transaction_alias_address(address_row['address'])
			row['address_rows'] = unique_address_rows(row['address_rows'])
			for field_name in ('recipient_address', 'target_address'):
				address = row[field_name]
				if address in alias_addresses:
					row[field_name] = _resolve_transaction_alias_address(address)

		if alias_mosaic_ids:
			def _resolve_transaction_alias_mosaic(mosaic_id):
				return self._resolve_transaction_alias(
					resolution_statements.mosaic,
					mosaic_id.upper(),
					source,
					'mosaic',
					height)

			for mosaic_row in row['mosaic_rows']:
				if mosaic_row['mosaic_id'] in alias_mosaic_ids:
					mosaic_row['mosaic_id'] = _resolve_transaction_alias_mosaic(mosaic_row['mosaic_id'])
				if 'metadata_target' == mosaic_row['role']:
					mosaic_row['mosaic_id'] = canonical_metadata_hex(mosaic_row['mosaic_id'], 'target id')

	async def _resolve_transaction_rows_for_batch(self, transaction_rows_by_height):  # pylint: disable=too-many-locals
		resolution_requests = []
		resolution_statements_by_height = {}
		for height, transaction_rows in transaction_rows_by_height.items():
			alias_addresses, alias_mosaic_ids = self._alias_values_for_transaction_rows(transaction_rows)
			if not alias_addresses and not alias_mosaic_ids:
				continue

			resolution_statements_by_height[height] = ResolutionStatements({}, {})
			if alias_addresses:
				resolution_requests.append(ResolutionRequest(height, 'address'))
			if alias_mosaic_ids:
				resolution_requests.append(ResolutionRequest(height, 'mosaic'))

		for batch_start in range(0, len(resolution_requests), RESOLUTION_FETCH_CONCURRENCY):
			batch_requests = resolution_requests[batch_start:batch_start + RESOLUTION_FETCH_CONCURRENCY]
			batch_statements = await asyncio.gather(*(
				self._get_resolution_statements(request)
				for request in batch_requests
			))
			for request, statements in zip(batch_requests, batch_statements):
				resolution_statements_by_height[request.height] = resolution_statements_by_height[request.height]._replace(
					**{request.kind: statements})

		for height, transaction_rows in transaction_rows_by_height.items():
			if height not in resolution_statements_by_height:
				continue

			resolution_statements = resolution_statements_by_height[height]
			top_level_rows_by_hash = {
				row['hash']: row
				for row in transaction_rows
				if not row['is_embedded']
			}
			for row in transaction_rows:
				self._resolve_transaction_row(row, top_level_rows_by_hash, resolution_statements, height)

	@staticmethod
	def _calculate_block_reward(receipts):
		return sum(receipt['amount'] for receipt in receipts if INFLATION_RECEIPT_TYPE == receipt['receipt_type'])

	def _upsert_receipts_for_batch(self, block_rows, rows_by_height):
		for row in block_rows:
			receipt_rows = rows_by_height.get(row['height'], [])
			block_reward = self._calculate_block_reward(receipt_rows)
			self.symbol_db.upsert_receipts_for_height(row['height'], receipt_rows, block_reward)

	@staticmethod
	def _parse_epoch_adjustment(network_properties):
		raw_epoch_adjustment = network_properties['network']['epochAdjustment']
		raw_epoch_adjustment = str(raw_epoch_adjustment)
		return int(raw_epoch_adjustment[:-1] if raw_epoch_adjustment.endswith('s') else raw_epoch_adjustment)

	async def _get_network_properties(self):
		"""Gets and memoizes Symbol network properties for this puller instance."""

		if self._network_properties is None:
			self._network_properties = await self.get_symbol_node('/network/properties')

		return self._network_properties

	async def _get_native_mosaic_info(self):
		"""Gets and memoizes the native mosaic id and divisibility for this puller instance."""

		if self._native_mosaic_info:
			return self._native_mosaic_info

		network_properties = await self._get_network_properties()
		native_mosaic_id = normalize_mosaic_id(network_properties['chain']['currencyMosaicId'])
		mosaic_definition = await self.get_symbol_node(f'/mosaics/{native_mosaic_id}')
		self._native_mosaic_info = validate_native_mosaic_response(native_mosaic_id, mosaic_definition)

		return self._native_mosaic_info

	@staticmethod
	def _collect_dirty_addresses_for_batch(  # pylint: disable=too-many-branches
		block_rows,
		transaction_rows_by_height,
		receipt_rows_by_height
	):
		"""Collects unique dirty addresses touched by synced block, transaction, and receipt rows."""

		dirty_addresses = {}
		latest_block_by_beneficiary = {}
		for row in block_rows:
			current_row = latest_block_by_beneficiary.get(row['beneficiary_address'])
			if not current_row or (row['timestamp'], row['height']) > (current_row['timestamp'], current_row['height']):
				latest_block_by_beneficiary[row['beneficiary_address']] = row

		for address, block_row in latest_block_by_beneficiary.items():
			dirty_addresses[Address(address)] = {
				'is_beneficiary': True,
				'harvested_block_timestamp': block_row['timestamp']
			}

		for transaction_rows in transaction_rows_by_height.values():
			for transaction_row in transaction_rows:
				for address_row in transaction_row['address_rows']:
					# Address Restriction targets can have restriction state without account state, so keep the
					# transaction relation but do not require an account refresh for this role.
					if transaction_row['type'] in (
						TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
						TransactionType.MOSAIC_ADDRESS_RESTRICTION.value
					) and 'target' == address_row['role']:
						continue

					address = Address(address_row['address'])
					if address not in dirty_addresses:
						dirty_addresses[address] = {
							'is_beneficiary': False,
							'harvested_block_timestamp': None
						}

		for receipt_rows in receipt_rows_by_height.values():
			for receipt_row in receipt_rows:
				if 'balanceChange' == receipt_row['receipt_group']:
					receipt_addresses = [receipt_row['target_address']]
				elif 'balanceTransfer' == receipt_row['receipt_group']:
					receipt_addresses = [receipt_row['sender_address'], receipt_row['recipient_address']]
				else:
					continue

				for address in receipt_addresses:
					if address is not None:
						address = Address(address)
						if address not in dirty_addresses:
							dirty_addresses[address] = {
								'is_beneficiary': False,
								'harvested_block_timestamp': None
							}

		return dirty_addresses

	@staticmethod
	def _collect_dirty_namespace_ids_for_batch(transaction_rows_by_height, receipt_rows_by_height):
		"""Collects deduplicated namespace ids whose current state may have changed in a synced batch, in first-encounter order."""

		dirty_namespace_ids = {}
		for transaction_rows in transaction_rows_by_height.values():
			for transaction_row in transaction_rows:
				if TransactionType.NAMESPACE_REGISTRATION.value == transaction_row['type']:
					dirty_namespace_ids[transaction_row['body']['id']] = None
				elif transaction_row['type'] in (TransactionType.ADDRESS_ALIAS.value, TransactionType.MOSAIC_ALIAS.value):
					dirty_namespace_ids[transaction_row['body']['namespaceId']] = None

		for receipt_rows in receipt_rows_by_height.values():
			for receipt_row in receipt_rows:
				if receipt_row['receipt_type'] in (NAMESPACE_EXPIRED_RECEIPT_TYPE, NAMESPACE_DELETED_RECEIPT_TYPE):
					dirty_namespace_ids[receipt_row['artifact_id']] = None

		return list(dirty_namespace_ids)

	def _expand_dirty_namespace_ids(self, direct_namespace_ids):
		"""Preserves direct dirty first-encounter order and appends newly discovered root descendants.

		Namespace state is order-independent, but carrying transaction/receipt scan order through root expansion
		keeps namespace detail request chunks deterministic. A set would make request order implementation-dependent,
		while sorting would impose an unrelated namespace-ID priority.
		"""

		descendant_ids_by_root = self.symbol_db.get_namespace_ids_by_root_ids(direct_namespace_ids)
		namespace_ids = dict.fromkeys(direct_namespace_ids)
		for root_id in direct_namespace_ids:
			for namespace_id in descendant_ids_by_root.get(root_id, []):
				namespace_ids.setdefault(namespace_id, None)

		return list(namespace_ids)

	async def _fetch_dirty_namespaces(self, namespace_ids, observed_height):
		"""Fetches current namespace state and names for dirty namespace ids, processing ids in the given order."""

		if not namespace_ids:
			return []

		found_items_by_namespace_id = {}
		for chunk_start in range(0, len(namespace_ids), MAX_PAGE_SIZE):
			chunk = namespace_ids[chunk_start:chunk_start + MAX_PAGE_SIZE]
			for namespace_id, item in zip(chunk, await asyncio.gather(*(
				self.get_symbol_node(f'/namespaces/{namespace_id}', not_found_as_error=False)
				for namespace_id in chunk
			))):
				if not _is_not_found_response(item):
					found_items_by_namespace_id[namespace_id] = item

		level_ids = {}
		for item in found_items_by_namespace_id.values():
			for level_index in range(int(item['namespace']['depth'])):
				level_ids[item['namespace'][f'level{level_index}']] = None
		level_ids = list(level_ids)
		names_by_id = {}
		for chunk_start in range(0, len(level_ids), MAX_PAGE_SIZE):
			response = await self.post_symbol_node('/namespaces/names', {'namespaceIds': level_ids[chunk_start:chunk_start + MAX_PAGE_SIZE]})
			if not isinstance(response, list):
				raise ValueError('Malformed Symbol namespace names response')
			for name_entry in response:
				names_by_id[name_entry['id']] = name_entry['name']

		entries = []
		for namespace_id in namespace_ids:
			if namespace_id not in found_items_by_namespace_id:
				entries.append({'namespace_id': namespace_id})
				continue

			item = found_items_by_namespace_id[namespace_id]
			row = create_namespace_row(item, names_by_id, observed_height)
			entries.append({
				'row': row,
				'alias_rows': create_alias_name_rows(row)
			})

		return entries

	@staticmethod
	def _collect_dirty_mosaic_ids_for_batch(transaction_rows_by_height, receipt_rows_by_height):
		"""Collects deduplicated mosaic ids whose current state may have changed in a synced batch."""

		dirty_mosaic_ids = {}
		for transaction_rows in transaction_rows_by_height.values():
			for transaction_row in transaction_rows:
				if transaction_row['type'] == TransactionType.MOSAIC_DEFINITION.value:
					dirty_mosaic_ids[transaction_row['body']['id']] = None
				elif transaction_row['type'] == TransactionType.MOSAIC_SUPPLY_CHANGE.value:
					dirty_mosaic_ids[transaction_row['mosaic_rows'][0]['mosaic_id']] = None

		for receipt_rows in receipt_rows_by_height.values():
			for receipt_row in receipt_rows:
				if receipt_row['receipt_type'] == MOSAIC_EXPIRED_RECEIPT_TYPE:
					dirty_mosaic_ids[receipt_row['artifact_id']] = None

		return list(dirty_mosaic_ids)

	async def _fetch_dirty_mosaics(self, mosaic_ids, observed_height, should_confirm_missing_mosaics=False):
		"""Fetches current mosaic state in batches and returns ordered upsert/delete entries."""

		if not mosaic_ids:
			return []

		found_items_by_mosaic_id = {}
		for chunk_start in range(0, len(mosaic_ids), MAX_PAGE_SIZE):
			chunk = mosaic_ids[chunk_start:chunk_start + MAX_PAGE_SIZE]
			response = await self.post_symbol_node('/mosaics', {'mosaicIds': chunk})
			if not isinstance(response, list):
				raise ValueError('Malformed Symbol mosaics batch response')
			for item in response:
				mosaic_id = item['mosaic']['id']
				if should_confirm_missing_mosaics and (mosaic_id not in chunk or mosaic_id in found_items_by_mosaic_id):
					raise ValueError('Unexpected or duplicate Symbol mosaic in rollback batch response')
				found_items_by_mosaic_id[mosaic_id] = item

		entries = []
		for mosaic_id in mosaic_ids:
			mosaic_item = found_items_by_mosaic_id.get(mosaic_id)
			if mosaic_item is None and should_confirm_missing_mosaics:
				mosaic_item = await self._fetch_rollback_mosaic_by_id(mosaic_id)

			if mosaic_item is None:
				entries.append({'mosaic_id': mosaic_id})
			else:
				entries.append({'row': create_mosaic_row(mosaic_item, observed_height)})

		return entries

	async def _fetch_rollback_mosaic_by_id(self, mosaic_id):
		"""Confirms a missing batch mosaic before rollback may delete its current row."""

		if self._native_mosaic_info and mosaic_id == self._native_mosaic_info.id:
			raise ValueError('Native mosaic exists by singular lookup but is missing from Symbol mosaics batch response')

		mosaic_item = await self.get_symbol_node(f'/mosaics/{mosaic_id}', not_found_as_error=False)
		if _is_not_found_response(mosaic_item):
			return None
		if not isinstance(mosaic_item, dict) or not isinstance(mosaic_item.get('mosaic'), dict):
			raise ValueError(f'Malformed Symbol mosaic lookup response for {mosaic_id}')
		if mosaic_item['mosaic']['id'] != mosaic_id:
			raise ValueError(f'Symbol mosaic lookup returned a different id for {mosaic_id}')

		return mosaic_item

	def _write_dirty_mosaics(self, entries):
		"""Writes fetched mosaic current-state changes after namespace rows are persisted."""

		for entry in entries:
			if 'mosaic_id' in entry:
				self.symbol_db.delete_mosaic(entry['mosaic_id'])
			else:
				self.symbol_db.upsert_mosaic(entry['row'])

	@staticmethod
	def _collect_dirty_metadata_keys_for_batch(transaction_rows_by_height):
		"""Collects natural keys for exact-key metadata searches and deduplication.

		Empty exact-key searches must delete the local row, but supply no composite hash from the node.
		"""

		dirty_metadata_keys = {}
		for transaction_rows in transaction_rows_by_height.values():
			for transaction_row in transaction_rows:
				metadata_type = METADATA_TRANSACTION_TYPE_LABELS.get(transaction_row['type'])
				if metadata_type is None:
					continue

				metadata_target_rows = [
					mosaic_row
					for mosaic_row in transaction_row['mosaic_rows']
					if 'metadata_target' == mosaic_row['role']
				]
				body = transaction_row['body']
				target_id = metadata_target_from_relations(metadata_type, metadata_target_rows)
				if 'namespace' == metadata_type:
					target_id = body['targetNamespaceId']

				key = canonical_metadata_key({
					'metadata_type': metadata_type,
					'source_address': transaction_row['signer_address'],
					'target_address': transaction_row['target_address'],
					'scoped_metadata_key': body['scopedMetadataKey'],
					'target_id': target_id
				})
				key_identity = (
					key['metadata_type'],
					key['source_address'],
					key['target_address'],
					key['scoped_metadata_key'],
					key['target_id'])
				dirty_metadata_keys[key_identity] = key

		return list(dirty_metadata_keys.values())

	@staticmethod
	def _union_metadata_keys(*metadata_key_collections):
		metadata_keys = {}
		for collection in metadata_key_collections:
			for metadata_key in collection:
				metadata_key = canonical_metadata_key(metadata_key)
				identity = (
					metadata_key['metadata_type'],
					metadata_key['source_address'],
					metadata_key['target_address'],
					metadata_key['scoped_metadata_key'],
					metadata_key['target_id'])
				metadata_keys[identity] = metadata_key

		return list(metadata_keys.values())

	async def _fetch_dirty_metadata(self, metadata_keys, observed_height):
		"""Fetches metadata by exact natural key in bounded concurrent batches."""

		if not metadata_keys:
			return []

		async def fetch_entry(metadata_key):
			address = Address(metadata_key['source_address'])
			target_address = Address(metadata_key['target_address'])
			metadata_number = METADATA_TYPE_NUMBERS[metadata_key['metadata_type']]
			path = (
				f'/metadata?sourceAddress={address}&targetAddress={target_address}'
				f'&scopedMetadataKey={metadata_key["scoped_metadata_key"]}&metadataType={metadata_number}'
			)
			if metadata_key['target_id'] is not None:
				path += f'&targetId={metadata_key["target_id"]}'

			response = await self.get_symbol_node(path)
			items = self._get_node_page_data(response, 'Malformed Symbol metadata search response')
			if not isinstance(items, list):
				raise ValueError('Malformed Symbol metadata search data')
			if len(items) > 1:
				raise ValueError('Symbol metadata exact-key search returned multiple entries')
			if not items:
				return {'key': metadata_key}

			return {'row': create_metadata_row(items[0], observed_height)}

		return await gather_in_chunks(metadata_keys, METADATA_FETCH_CONCURRENCY, fetch_entry)

	def _write_dirty_metadata(self, entries):
		"""Writes fetched metadata current-state changes after all batch fetches complete."""

		for entry in entries:
			if 'key' in entry:
				self.symbol_db.delete_metadata_by_key(entry['key'])
			else:
				self.symbol_db.upsert_metadata(entry['row'])

	@staticmethod
	def _assert_resolved_transaction_address(address, field_name, collector_name):
		if address is not None and Address(address).is_alias():
			raise ValueError(
				f'Unresolved Symbol transaction {field_name} reached {collector_name} dirty-key collection')

	@staticmethod
	def _assert_resolved_transaction_mosaic_id(mosaic_id, field_name, collector_name):
		try:
			is_unresolved = not isinstance(mosaic_id, str) or is_alias_mosaic_id(mosaic_id)
		except (TypeError, ValueError):
			is_unresolved = True
		if is_unresolved:
			raise ValueError(
				f'Unresolved Symbol transaction {field_name} reached {collector_name} dirty-key collection')

	def _collect_dirty_lock_keys_for_batch(self, transaction_rows_by_height):
		"""Collects Hash and Secret Lock dirty keys from transactions in the current batch."""

		hash_keys = set()
		secret_keys = set()
		for transaction_rows in transaction_rows_by_height.values():
			for transaction_row in transaction_rows:
				transaction_type = transaction_row['type']
				body = transaction_row['body']
				if TransactionType.HASH_LOCK.value == transaction_type:
					self._assert_lock_mosaic_rows_resolved(transaction_row, 'hash_lock')
					hash_keys.add(create_hash_lock_key(body['hash']))
				elif TransactionType.AGGREGATE_BONDED.value == transaction_type:
					hash_keys.add(create_hash_lock_key(transaction_row['hash']))
				elif transaction_type in (TransactionType.SECRET_LOCK.value, TransactionType.SECRET_PROOF.value):
					if TransactionType.SECRET_LOCK.value == transaction_type:
						self._assert_lock_mosaic_rows_resolved(transaction_row, 'secret_lock')
					self._assert_resolved_transaction_address(transaction_row['recipient_address'], 'recipient_address', 'Lock')
					owner_address = transaction_row['signer_address'] if TransactionType.SECRET_LOCK.value == transaction_type else None
					self._assert_resolved_transaction_address(owner_address, 'signer_address', 'Lock')
					secret_keys.add(create_secret_lock_search_key_from_hex_secret(
						owner_address,
						transaction_row['recipient_address'],
						body['secret'],
						lock_hash_algorithm_label(body['hashAlgorithm'])))

		return RollbackLockKeys(hash_keys, secret_keys)

	@staticmethod
	def _assert_lock_mosaic_rows_resolved(transaction_row, role):
		for mosaic_row in transaction_row.get('mosaic_rows', []):
			if mosaic_row.get('role') == role and mosaic_row.get('position') == 0:
				SymbolPuller._assert_resolved_transaction_mosaic_id(mosaic_row.get('mosaic_id'), 'mosaic_id', 'Lock')

	@staticmethod
	def _collect_dirty_mosaic_restriction_keys_for_batch(transaction_rows_by_height):
		"""Collects resolved Mosaic Restriction logical keys touched by transactions."""

		dirty_keys = set()
		for transaction_rows in transaction_rows_by_height.values():
			for transaction_row in transaction_rows:
				transaction_type = transaction_row['type']
				entry_type = MOSAIC_RESTRICTION_ENTRY_TYPE_BY_TRANSACTION_TYPE.get(transaction_type)
				if entry_type is None:
					continue

				position_zero_rows = [
					mosaic_row
					for mosaic_row in transaction_row['mosaic_rows']
					if mosaic_row['role'] == 'restriction' and mosaic_row['position'] == 0
				]
				if len(position_zero_rows) != 1:
					raise ValueError(
						f'Invalid Symbol transaction restriction mosaic relation at height {transaction_row["height"]}')
				mosaic_id = position_zero_rows[0]['mosaic_id']
				SymbolPuller._assert_resolved_transaction_mosaic_id(
					mosaic_id, 'mosaic_id', 'Mosaic Restriction')
				mosaic_id = mosaic_id.upper()
				if entry_type is MosaicRestrictionEntryType.ADDRESS:
					address = transaction_row['target_address']
					SymbolPuller._assert_resolved_transaction_address(address, 'target_address', 'Mosaic Restriction')
				else:
					address = None

				dirty_keys.add(create_mosaic_restriction_key(entry_type, mosaic_id, address))

		return dirty_keys

	@staticmethod
	def _collect_dirty_account_restriction_addresses_for_batch(transaction_rows_by_height):
		"""Collects signers whose account restrictions were modified."""

		return {
			transaction_row['signer_address']
			for transaction_rows in transaction_rows_by_height.values()
			for transaction_row in transaction_rows
			if transaction_row['type'] in ACCOUNT_RESTRICTION_TRANSACTION_TYPES
		}

	async def _fetch_dirty_hash_locks(self, hash_keys, observed_height):
		"""Fetches Hash Lock detail state in bounded concurrent batches."""

		async def fetch_entry(hash_key):
			path = f'/lock/hash/{hash_key.hash.hex().upper()}'
			response = await self.get_symbol_node(path, not_found_as_error=False)
			if _is_not_found_response(response):
				return {'hash': hash_key}

			row = create_hash_lock_row(response, observed_height)
			if row['hash'] != hash_key.hash:
				raise ValueError('Symbol Hash Lock response hash does not match dirty key')

			return {'row': row}

		return await gather_in_chunks(hash_keys, LOCK_FETCH_CONCURRENCY, fetch_entry)

	async def _fetch_dirty_secret_locks(self, search_keys, observed_height):
		"""Fetches and exactly filters paginated Secret Lock search results in bounded concurrent batches."""

		async def fetch_entry(search_key):
			page_number = 1
			matching_rows = []
			composite_hashes = set()
			while True:
				path = '/lock/secret?'
				if search_key.owner_address is not None:
					path += f'address={Address(search_key.owner_address)}&'
				path += f'secret={search_key.secret.hex().upper()}&pageSize={MAX_PAGE_SIZE}&pageNumber={page_number}'
				response = await self.get_symbol_node(path, not_found_as_error=False)
				if _is_not_found_response(response):
					items = []
				else:
					if not isinstance(response, dict) or not isinstance(response.get('data'), list):
						raise ValueError('Malformed Symbol Secret Lock search response')
					items = response['data']

				for item in items:
					row = create_secret_lock_row(item, observed_height)
					if row['composite_hash'] in composite_hashes:
						raise ValueError('Duplicate Symbol Secret Lock composite hash')
					composite_hashes.add(row['composite_hash'])
					if search_key.owner_address is not None and row['owner_address'] != search_key.owner_address:
						continue
					if row['recipient_address'] != search_key.recipient_address:
						continue
					if row['secret'] != search_key.secret:
						continue
					if row['hash_algorithm'] != search_key.hash_algorithm:
						continue
					matching_rows.append(row)

				if len(items) < MAX_PAGE_SIZE:
					return {'key': search_key, 'rows': matching_rows}

				page_number += 1

		return await gather_in_chunks(search_keys, LOCK_FETCH_CONCURRENCY, fetch_entry)

	async def _fetch_dirty_mosaic_restrictions(self, restriction_keys, observed_height):
		"""Fetches exact Mosaic Restriction state in bounded concurrent batches."""

		async def fetch_entry(restriction_key):
			entry_type = mosaic_restriction_entry_type_to_enum_value(restriction_key.entry_type)
			path = (
				f'/restrictions/mosaic?mosaicId={restriction_key.mosaic_id}'
				f'&entryType={entry_type}&pageSize={MAX_PAGE_SIZE}&pageNumber=1'
			)
			if restriction_key.entry_type is MosaicRestrictionEntryType.ADDRESS:
				path += f'&targetAddress={Address(restriction_key.target_address)}'

			response = await self.get_symbol_node(path)
			if not isinstance(response, dict) or not isinstance(response.get('pagination'), dict):
				raise ValueError('Malformed Symbol Mosaic Restriction search response')
			pagination = response['pagination']
			# A page-one request does not guarantee matching node pagination metadata. Treating an
			# incorrectly paged empty result as a deletion would destructively remove current state.
			page_number = pagination.get('pageNumber')
			page_size = pagination.get('pageSize')
			if not is_exact_integer(page_number) or page_number != 1 or not is_exact_integer(page_size) or page_size != MAX_PAGE_SIZE:
				raise ValueError('Invalid Symbol Mosaic Restriction search pagination')
			items = response.get('data')
			if not isinstance(items, list):
				raise ValueError('Malformed Symbol Mosaic Restriction search data')
			if len(items) > 1:
				raise ValueError('Symbol Mosaic Restriction exact-key search returned multiple entries')
			if not items:
				return {'key': restriction_key, 'rows': []}

			row = create_mosaic_restriction_row(items[0], observed_height)
			row_key = MosaicRestrictionKey(row['entry_type'], row['mosaic_id'], row['target_address'])
			if row_key != restriction_key:
				raise ValueError('Symbol Mosaic Restriction response does not match dirty key')
			return {'key': restriction_key, 'rows': [row]}

		return await gather_in_chunks(
			restriction_keys, MOSAIC_RESTRICTION_FETCH_CONCURRENCY, fetch_entry)

	async def _fetch_dirty_account_restrictions(self, addresses, observed_height):
		"""Fetches exact account restriction state in bounded concurrent batches."""

		async def fetch_entry(address):
			# POST /restrictions/account silently omits addresses. Deleting on omission could erase
			# state with no subsequent transaction to refresh it. Observed maxima per 100 blocks
			# were 28 mainnet and 116 testnet signers (2026-12-11), so use one exact GET per signer.
			response = await self.get_symbol_node(f'/restrictions/account/{Address(address)}', not_found_as_error=False)
			if _is_not_found_response(response):
				return {'address': address, 'row': None}

			return {'address': address, 'row': create_account_restriction_row(response, address, observed_height)}

		return await gather_in_chunks(list(addresses), ACCOUNT_RESTRICTION_FETCH_CONCURRENCY, fetch_entry)

	def _write_dirty_hash_locks(self, entries):
		"""Writes fetched Hash Lock current-state changes after all batch fetches complete."""

		for entry in entries:
			if 'hash' in entry:
				self.symbol_db.delete_hash_lock(entry['hash'])
			else:
				self.symbol_db.upsert_hash_lock(entry['row'])

	def _write_dirty_secret_locks(self, entries):
		"""Replaces fetched Secret Lock logical keys after all batch fetches complete."""

		for entry in entries:
			self.symbol_db.replace_secret_locks(entry['key'], entry['rows'])

	def _write_dirty_mosaic_restrictions(self, entries):
		"""Replaces fetched Mosaic Restriction logical keys after all batch fetches complete."""

		for entry in entries:
			self.symbol_db.replace_mosaic_restrictions(entry['key'], entry['rows'])

	def _write_dirty_account_restrictions(self, entries):
		"""Replaces fetched account restriction rows after all batch fetches complete."""

		for entry in entries:
			self.symbol_db.replace_account_restriction(entry['address'], entry['row'])

	async def _fetch_dirty_accounts_for_batch(  # pylint: disable=too-many-locals
		self,
		dirty_addresses,
		observed_height,
		native_mosaic_info
	):
		"""Fetches current-state account and multisig rows touched by a synced block batch."""

		addresses = list(dirty_addresses.keys())

		dirty_account_rows = []
		for chunk_start in range(0, len(addresses), ACCOUNT_BATCH_FETCH_SIZE):
			chunk = addresses[chunk_start:chunk_start + ACCOUNT_BATCH_FETCH_SIZE]
			accounts_response = await self.post_symbol_node('/accounts', {
				'addresses': [str(address) for address in chunk]
			})
			if not isinstance(accounts_response, list):
				raise ValueError('Malformed Symbol accounts batch response')
			account_items_by_address = {
				Address(bytes.fromhex(item['account']['address'])): item
				for item in accounts_response
			}

			multisig_responses = await asyncio.gather(*(
				self.get_symbol_node(f'/account/{address}/multisig', not_found_as_error=False)
				for address in chunk
			))

			for address, multisig_response in zip(chunk, multisig_responses):
				if address not in account_items_by_address:
					raise ValueError(f'Missing Symbol accounts batch item for address {address}')

				item = account_items_by_address[address]
				account_row, mosaic_rows = create_account_row(
					item,
					self.symbol_facade.network,
					observed_height,
					native_mosaic_info.id,
					native_mosaic_info.divisibility)

				dirty_info = dirty_addresses[address]
				overwrite_is_harvesting_active = dirty_info['is_beneficiary'] and self._is_harvested_block_within_active_window(
					dirty_info['harvested_block_timestamp'])
				if overwrite_is_harvesting_active:
					account_row['is_harvesting_active'] = True

				address_bytes = address.bytes
				dirty_account_rows.append({
					'address': address_bytes,
					'account_row': account_row,
					'mosaic_rows': mosaic_rows,
					'overwrite_is_harvesting_active': overwrite_is_harvesting_active,
					'multisig_row': None if _is_not_found_response(multisig_response) else create_multisig_row(
						address_bytes,
						multisig_response['multisig'],
						observed_height)
				})

		return dirty_account_rows

	def _write_dirty_accounts_for_batch(self, dirty_account_rows):
		"""Writes fetched dirty account current-state rows after block rows are persisted."""

		for dirty_account_row in dirty_account_rows:
			self.symbol_db.upsert_account_current_state(
				dirty_account_row['account_row'],
				dirty_account_row['mosaic_rows'],
				overwrite_is_harvesting_active=dirty_account_row['overwrite_is_harvesting_active'])
			self.symbol_db.upsert_multisig(
				dirty_account_row['address'],
				dirty_account_row['multisig_row'])

	@staticmethod
	def _is_harvested_block_within_active_window(harvested_block_timestamp):
		cutoff_timestamp = datetime.now(timezone.utc) - timedelta(days=HARVESTING_ACTIVE_WINDOW_DAYS)
		if harvested_block_timestamp.tzinfo is None:
			harvested_block_timestamp = harvested_block_timestamp.replace(tzinfo=timezone.utc)

		return harvested_block_timestamp >= cutoff_timestamp

	async def refresh_accounts(self):
		"""Refreshes accounts and performs bounded retention under database workflow exclusion."""

		with self.symbol_db.workflow_lock():
			self.symbol_db.create_tables()
			await self._refresh_accounts()

	async def _refresh_accounts(self):  # pylint: disable=too-many-locals
		refresh_run_id = str(uuid.uuid4())
		started_at = datetime.now(timezone.utc)

		try:
			self.symbol_db.begin_account_refresh(refresh_run_id, started_at)
			provisional_total_importance = self.symbol_db.get_last_successful_refresh_total_importance()
			chain_info = await self.get_symbol_node('/chain/info')
			snapshot_height = int(chain_info['height'])
			native_mosaic_info = await self._get_native_mosaic_info()
			cutoff_timestamp = started_at - timedelta(days=HARVESTING_ACTIVE_WINDOW_DAYS)
			recently_harvesting_addresses = self.symbol_db.get_recently_harvesting_addresses(cutoff_timestamp)

			malformed_page_error = 'Malformed Symbol accounts page response'
			account_search_order = 0
			page_number = 1
			cursor = None
			while True:
				url = f'/accounts?pageSize={ACCOUNT_PAGE_SIZE}&orderBy=id&order=desc'
				if cursor is not None:
					url += f'&offset={cursor}'

				response = await self.get_symbol_node(url)
				items = self._get_node_page_data(response, malformed_page_error)
				is_short_page = len(items) < ACCOUNT_PAGE_SIZE
				account_entries = []
				for item in items:
					account_row, mosaic_rows = create_account_row(
						item,
						self.symbol_facade.network,
						snapshot_height,
						native_mosaic_info.id,
						native_mosaic_info.divisibility)
					account_row['is_harvesting_active'] = account_row['address'] in recently_harvesting_addresses
					account_entries.append({
						'refresh_run_id': refresh_run_id,
						'account_search_order': account_search_order,
						'account_row': account_row,
						'mosaic_rows': mosaic_rows,
						'snapshot_height': snapshot_height,
						'snapshot_at': started_at
					})
					account_search_order += 1

				self.symbol_db.upsert_account_refresh_page(account_entries, page_number, provisional_total_importance)
				if is_short_page:
					break

				next_cursor = items[-1].get('id')
				if not isinstance(next_cursor, str) or not next_cursor:
					raise ValueError(malformed_page_error)

				if next_cursor == cursor:
					raise ValueError('Symbol accounts page cursor did not advance')

				cursor = next_cursor
				page_number += 1

			self.symbol_db.finalize_account_refresh(
				refresh_run_id,
				native_mosaic_info.id,
				snapshot_height,
				datetime.now(timezone.utc))
		except Exception as exception:
			try:
				self.symbol_db.mark_account_refresh_failed(refresh_run_id, str(exception))
			except Exception as state_error:  # pylint: disable=broad-exception-caught
				# Preserve the original refresh failure when failure-state persistence also fails.
				log.error(f'Failed to record Symbol account refresh failure: {state_error}')

			raise

		self._prune_account_refresh_generations()

	def _prune_account_refresh_generations(self):
		try:
			self.symbol_db.prune_account_refresh_generations()
		except Exception as exception:  # pylint: disable=broad-exception-caught
			sqlstate = exception.pgcode if isinstance(exception, PsycopgError) else None  # pylint: disable=no-member
			log_cleanup_failure_safely(
				self._cleanup_logger, 'Symbol account snapshot retention failed after successful workflow: '
				f'error_type={type(exception).__name__} sqlstate={sqlstate}')

	@staticmethod
	def _validate_block_page(rows, expected_start_height):
		for index, row in enumerate(rows):
			expected_height = expected_start_height + index
			if row['height'] != expected_height:
				raise ValueError(f'Unexpected Symbol block height {row["height"]}; expected {expected_height}')

	@staticmethod
	def _validate_block_chain(rows, previous_block_hash):
		for row in rows:
			expected_hash = NEMESIS_PREVIOUS_BLOCK_HASH if 1 == row['height'] else bytes(previous_block_hash)
			actual_previous_hash = bytes(row['previous_hash'])
			if actual_previous_hash != expected_hash:
				raise ValueError(
					f'Symbol block chain mismatch at height {row["height"]}: '
					f'expected previous hash {expected_hash.hex().upper()}, got {actual_previous_hash.hex().upper()}'
				)

			previous_block_hash = row['hash']

		return previous_block_hash
