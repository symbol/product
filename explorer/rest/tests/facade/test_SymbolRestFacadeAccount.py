from datetime import datetime
from decimal import Decimal
from unittest import TestCase

from common.symbol.NativeMosaic import NativeMosaicInfo
from common.symbol.NodeConfiguration import SymbolNodeConfiguration
from flask import Flask
from symbolchain.symbol.Network import Network

from rest.db.SymbolDatabase import (
	AccountHarvestQuery,
	AccountHarvestRecord,
	AccountListRecord,
	AccountRecord,
	AccountStatisticsRecord,
	SortOrder
)
from rest.facade.SymbolRestFacade import SymbolRestFacade
from rest.facade.TtlCache import TtlCache
from rest.model.symbol.HarvestingBalanceRange import HarvestingBalanceRange
from rest.routes.symbol import setup_symbol_routes


def create_account_record(
	address=bytes.fromhex('98FD35818960C7B18B72F49A5598FA9F712A354DB33EDE57'),
	node_public_key=None,
	vrf_public_key=None):
	"""Creates a minimal valid account record for facade wiring tests."""

	return AccountRecord(
		address,
		None,
		'main',
		None,
		0,
		bytes.fromhex('11' * 32),
		node_public_key,
		vrf_public_key,
		[],
		[],
		2,
		[],
		())


# Keep the cache call history alongside the existing per-endpoint fixtures and query records.
class RecordingAccountDatabase:  # pylint: disable=too-many-instance-attributes
	def __init__(self):
		self.account_query = None
		self.account_record = create_account_record()
		self.account_list_query = None
		self.account_list_record = AccountListRecord(
			bytes.fromhex('98FD35818960C7B18B72F49A5598FA9F712A354DB33EDE57'),
			None, 'main', 0, '72C0212E67A08BCE', (), ())
		self.account_list_verification_caches = []
		self.account_statistics_query = None
		self.account_statistics_record = AccountStatisticsRecord(1, 1, 1, 1, Decimal('1'), ())
		self.account_statistics_caches = []
		self.account_harvest_queries = []
		self.account_harvest_records = ()

	def try_get_account(self, address, public_key):
		self.account_query = (address, public_key)

		return self.account_record

	def get_account_list(self, query, max_age_seconds, harvesting_active_window_days=7, verification_cache=None):
		self.account_list_query = (query, max_age_seconds, harvesting_active_window_days)
		self.account_list_verification_caches.append(verification_cache)
		return [self.account_list_record]

	def get_account_statistics(self, max_age_seconds, harvesting_active_window_days, harvesting_balance_range, cache=None):
		self.account_statistics_query = (max_age_seconds, harvesting_active_window_days, harvesting_balance_range)
		self.account_statistics_caches.append(cache)
		return self.account_statistics_record

	def get_account_harvests(self, query):
		self.account_harvest_queries.append(query)
		return self.account_harvest_records


class SymbolRestFacadeAccountTest(TestCase):
	def test_get_account_harvests_forwards_query_and_formats_records_in_database_order(self):
		# Arrange:
		database = RecordingAccountDatabase()
		database.account_harvest_records = (
			AccountHarvestRecord(30, datetime(2026, 6, 1, 12, 0, 30), 345),
			AccountHarvestRecord(10, datetime(2026, 6, 1, 12, 0, 10), 100),
			AccountHarvestRecord(20, datetime(2026, 6, 1, 12, 0, 20), 250))
		query = AccountHarvestQuery(
			bytes.fromhex('98FD35818960C7B18B72F49A5598FA9F712A354DB33EDE57'), 3, 2, SortOrder.DESC, is_rewarded_only=True)
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 2),
			Network.TESTNET)

		# Act:
		result = facade.get_account_harvests(query)

		# Assert:
		self.assertEqual(1, len(database.account_harvest_queries))
		self.assertIs(query, database.account_harvest_queries[0])
		self.assertEqual([
			{'height': 30, 'timestamp': '2026-06-01 12:00:30', 'amount': 3.45, 'type': 'harvesting'},
			{'height': 10, 'timestamp': '2026-06-01 12:00:10', 'amount': 1.0, 'type': 'harvesting'},
			{'height': 20, 'timestamp': '2026-06-01 12:00:20', 'amount': 2.5, 'type': 'harvesting'}
		], result)

	def test_get_account_statistics_passes_refresh_settings_to_database(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6),
			Network.TESTNET,
			7200,
			7,
			harvesting_balance_range=HarvestingBalanceRange(1, 2))

		# Act:
		facade.get_account_statistics()

		# Assert:
		self.assertEqual((7200, 7, HarvestingBalanceRange(1, 2)), database.account_statistics_query)

	def test_get_account_statistics_passes_one_cache_across_requests(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6),
			Network.TESTNET,
			1234,
			7,
			harvesting_balance_range=HarvestingBalanceRange(1, 2))
		facade.get_account_statistics()

		# Act:
		facade.get_account_statistics()

		# Assert:
		self.assertEqual(2, len(database.account_statistics_caches))
		cache = database.account_statistics_caches[0]
		self.assertIs(cache, database.account_statistics_caches[1])
		self.assertIsInstance(cache, TtlCache)
		self.assertEqual(1234, cache.ttl_seconds)
		self.assertEqual(2, cache.max_entries)

	def test_statistics_requests_reuse_configured_balance_range_without_node_access(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database, SymbolNodeConfiguration.from_url('http://node.test:3000'), NativeMosaicInfo('72C0212E67A08BCE', 6), Network.TESTNET, 7200, 7,
			harvesting_balance_range=HarvestingBalanceRange(100, 200))
		app = Flask(__name__)
		setup_symbol_routes(app, facade)
		client = app.test_client()

		# Act:
		responses = [client.get('/api/symbol/account/statistics') for _ in range(2)]

		# Assert:
		self.assertEqual([200, 200], [response.status_code for response in responses])
		self.assertEqual((7200, 7, HarvestingBalanceRange(100, 200)), database.account_statistics_query)

	def test_get_accounts_formats_snapshot_list_and_passes_refresh_age(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6),
			Network.TESTNET,
			7200,
			7)

		# Act:
		result = facade.get_accounts('query')

		# Assert:
		self.assertEqual(('query', 7200, 7), database.account_list_query)
		self.assertEqual([{
			'address': 'TD6TLAMJMDD3DC3S6SNFLGH2T5YSUNKNWM7N4VY',
			'publicKey': None,
			'accountType': 'main',
			'importance': 0.0,
			'balance': 0,
			'namespaces': [],
			'mosaics': [],
			'description': None,
			'isHarvestingActive': False,
			'isMultisig': False
		}], result)

	def test_get_accounts_passes_one_verification_cache_across_requests(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6),
			Network.TESTNET,
			account_refresh_max_age_seconds=3600,
			harvesting_active_window_days=7)

		# Act:
		facade.get_accounts('first query')
		facade.get_accounts('second query')

		# Assert:
		self.assertEqual(2, len(database.account_list_verification_caches))
		first_cache = database.account_list_verification_caches[0]
		self.assertIsInstance(first_cache, TtlCache)
		self.assertIs(first_cache, database.account_list_verification_caches[1])
		self.assertEqual(3600, first_cache.ttl_seconds)
		self.assertEqual(8, first_cache.max_entries)

	def test_try_get_account_passes_search_and_network_to_view(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6),
			Network.TESTNET)

		# Act:
		result = facade.try_get_account(None, bytes.fromhex('01' * 32))

		# Assert:
		self.assertEqual((None, bytes.fromhex('01' * 32)), database.account_query)
		self.assertEqual('TD6TLAMJMDD3DC3S6SNFLGH2T5YSUNKNWM7N4VY', result['address'])
		self.assertEqual('TD6TLAMJMDD3DC3S6SNFLGH2T5YSUNKNWM7N4VY', result['supplementalKeys']['linked'])

	def test_try_get_account_formats_mainnet_account_and_supplemental_keys(self):
		# Arrange:
		database = RecordingAccountDatabase()
		database.account_record = create_account_record(
			bytes.fromhex('68A991D03CBA797AED52A061E6BF2F7F238D8A85CFCED03D'),
			bytes.fromhex('22' * 32),
			bytes.fromhex('00' * 32))
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6),
			Network.MAINNET)

		# Act:
		result = facade.try_get_account(None, bytes.fromhex('01' * 32))

		# Assert:
		self.assertEqual('NCUZDUB4XJ4XV3KSUBQ6NPZPP4RY3CUFZ7HNAPI', result['address'])
		self.assertEqual((None, bytes.fromhex('01' * 32)), database.account_query)
		self.assertEqual({
			'linked': 'ND6TLAMJMDD3DC3S6SNFLGH2T5YSUNKNWO7UY5Y',
			'node': 'NAHJNXEF62ZEVSOI3NP7YWODLCAMBNZCY4X3FNY',
			'vrf': 'NAXQUTQQNS6JEJG7PLC6FRVJ2USS44GLMUL5QKI'
		}, result['supplementalKeys'])


class SymbolRestFacadeAccountListConfigurationTest(TestCase):
	def test_facade_without_refresh_age_has_no_verification_cache(self):
		# Arrange:
		database = RecordingAccountDatabase()
		node_config = SymbolNodeConfiguration.from_url('http://node.test:3000')
		native_mosaic_info = NativeMosaicInfo('72C0212E67A08BCE', 6)

		# Act:
		facade = SymbolRestFacade(database, node_config, native_mosaic_info, Network.TESTNET, harvesting_active_window_days=7)

		# Assert:
		self.assertIsNone(facade.account_list_verification_cache)

	def test_get_accounts_requires_configured_refresh_age(self):
		# Arrange:
		facade = SymbolRestFacade(
			RecordingAccountDatabase(),
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6), Network.TESTNET)

		# Act:
		with self.assertRaises(ValueError) as context:
			facade.get_accounts('query')

		# Assert:
		self.assertEqual('Symbol account refresh max age is required', str(context.exception))

	def test_get_accounts_requires_configured_harvesting_window(self):
		# Arrange:
		facade = SymbolRestFacade(
			RecordingAccountDatabase(),
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6), Network.TESTNET, 7200)

		# Act:
		with self.assertRaises(ValueError) as context:
			facade.get_accounts('query')

		# Assert:
		self.assertEqual('Symbol harvesting active window is required', str(context.exception))


class SymbolRestFacadeAccountStatisticsConfigurationTest(TestCase):
	def test_facade_without_refresh_age_has_no_account_statistics_cache(self):
		# Arrange:
		database = RecordingAccountDatabase()

		# Act:
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6), Network.TESTNET,
			harvesting_active_window_days=7,
			harvesting_balance_range=HarvestingBalanceRange(1, 2))

		# Assert:
		self.assertIsNone(facade.account_statistics_cache)

	def test_get_account_statistics_requires_configured_refresh_age(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6), Network.TESTNET,
			harvesting_active_window_days=7)

		# Act:
		with self.assertRaises(ValueError) as context:
			facade.get_account_statistics()

		# Assert:
		self.assertEqual('Symbol account refresh max age is required', str(context.exception))
		self.assertIsNone(database.account_statistics_query)

	def test_get_account_statistics_requires_configured_harvesting_window(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database,
			SymbolNodeConfiguration.from_url('http://node.test:3000'),
			NativeMosaicInfo('72C0212E67A08BCE', 6), Network.TESTNET, account_refresh_max_age_seconds=7200)

		# Act:
		with self.assertRaises(ValueError) as context:
			facade.get_account_statistics()

		# Assert:
		self.assertEqual('Symbol harvesting active window is required', str(context.exception))
		self.assertIsNone(database.account_statistics_query)

	def test_get_account_statistics_requires_configured_harvesting_balance_range(self):
		# Arrange:
		database = RecordingAccountDatabase()
		facade = SymbolRestFacade(
			database, SymbolNodeConfiguration.from_url('http://node.test:3000'), NativeMosaicInfo('72C0212E67A08BCE', 6), Network.TESTNET, 7200, 7)

		# Act:
		with self.assertRaises(ValueError) as context:
			facade.get_account_statistics()

		# Assert:
		self.assertEqual('Symbol harvesting balance range is required', str(context.exception))
		self.assertIsNone(database.account_statistics_query)
