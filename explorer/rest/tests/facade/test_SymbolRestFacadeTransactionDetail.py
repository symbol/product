import asyncio
from datetime import datetime
from unittest import TestCase
from unittest.mock import create_autospec

from common.symbol.NativeMosaic import NativeMosaicInfo
from common.symbol.NodeConfiguration import SymbolNodeConfiguration
from symbolchain.sc import TransactionType
from symbolchain.symbol.Network import Network

from rest.db.SymbolDatabase import SymbolDatabase
from rest.db.SymbolDatabaseCommon import SymbolDataUnavailable
from rest.db.SymbolTransactionDetail import TransactionDetailReadResult
from rest.facade.SymbolRestFacade import SymbolRestFacade
from rest.facade.SymbolTransactionNodeBacking import SymbolNodeNotFound, SymbolNodeUnavailable, SymbolTransactionNodeBacking
from rest.model.symbol.TransactionView import TransactionMosaicRecord, TransactionViewRecord
from rest.model.symbol.validation import SymbolDataInvalid

from ..test.SymbolUnconfirmedTransactionTestUtils import create_meta_info, get_unconfirmed_aggregate_children, get_unconfirmed_transaction

NATIVE_MOSAIC_INFO = NativeMosaicInfo('72C0212E67A08BCE', 6)
DETAIL_HASH = '01' * 32
DETAIL_RECIPIENT = 'TCJCFUWF6GIGFDZAR3DFFWJB33HWPHKRZIESUVY'
DETAIL_SENDER = 'TDPO5E6N2BZZNRNDLHHQ2FC3D6RBVUEOXEO26YY'


class TransactionDetailSymbolDatabase:
	def __init__(self, result=None, pending_view_error=None):
		self.native_mosaic_info = NATIVE_MOSAIC_INFO
		self.result = result or TransactionDetailReadResult(None, 'miss', 10, 10)
		self.pending_view_error = pending_view_error
		self.detail_hashes = []
		self.view_requests = []
		self.supplement_requests = []

	def get_transaction_detail(self, transaction_hash):
		self.detail_hashes.append(transaction_hash)
		return self.result

	def get_unconfirmed_transactions(self, items, network):
		self.view_requests.append((items, network))
		if self.pending_view_error is not None:
			raise self.pending_view_error

		return SymbolDatabase.get_unconfirmed_transactions(self, items, network)

	@staticmethod
	def get_mosaic_divisibility(mosaic_ids, native_mosaic_info):
		return {mosaic_id: (mosaic_id, native_mosaic_info.divisibility) for mosaic_id in mosaic_ids if mosaic_id == native_mosaic_info.id}

	def supplement_transaction_detail(self, transaction_hash, record):
		self.supplement_requests.append((transaction_hash, record))
		return record


class TransactionDetailTransport:
	def __init__(self, responses):
		self.responses = responses
		self.paths = []

	async def get_json(self, path):
		self.paths.append(path)
		response = self.responses[path]
		if isinstance(response, Exception):
			raise response

		return response


def _detail_transfer():
	item = get_unconfirmed_transaction(TransactionType.TRANSFER)
	item.pop('id')
	item['transaction']['message'] = '004869'
	return item


def _expected_native_mosaic(amount):
	return {'id': NATIVE_MOSAIC_INFO.id, 'name': NATIVE_MOSAIC_INFO.id, 'amount': amount}


def _expected_detail_transfer(amount, message):
	return {'recipient': DETAIL_RECIPIENT, 'mosaics': [_expected_native_mosaic(amount)], 'message': message}


def _expected_transfer_graphic(detail):
	return {'transactions': [{'type': 'TRANSFER', 'sender': DETAIL_SENDER, 'recipient': DETAIL_RECIPIENT, 'detail': detail}]}


class SymbolRestFacadeTransactionDetailTest(TestCase):
	@staticmethod
	def _create_facade(database, responses):
		config = SymbolNodeConfiguration.from_url('http://127.0.0.1:3000', allow_loopback=True)
		backing = SymbolTransactionNodeBacking(config, Network.TESTNET, NATIVE_MOSAIC_INFO, TransactionDetailTransport(responses))
		return SymbolRestFacade(database, config, NATIVE_MOSAIC_INFO, Network.TESTNET, node_backing=backing)

	def _assert_pending_detail(self, facade, transaction_hash, items, extra_fields):
		facade.symbol_connector.get_unconfirmed_transactions = create_autospec(
			facade.symbol_connector.get_unconfirmed_transactions, return_value=items)

		# Act:
		list_result = asyncio.run(facade.get_unconfirmed_transactions())
		detail_result = asyncio.run(facade.get_transaction_detail(transaction_hash))

		# Assert:
		self.assertEqual(1, len(list_result))
		self.assertEqual({**list_result[0], **extra_fields}, detail_result)
		self.assertEqual((*list_result[0], *extra_fields), tuple(detail_result))
		self.assertEqual([(items, Network.TESTNET)] * 2, facade.symbol_db.view_requests)
		self.assertEqual(1, len(facade.symbol_db.supplement_requests))
		requested_hash, record = facade.symbol_db.supplement_requests[0]
		self.assertEqual(bytes.fromhex(transaction_hash), requested_hash)
		self.assertEqual(transaction_hash, record.view.transaction_hash)

	def test_get_transaction_detail_formats_confirmed_hit_using_its_view(self):
		# Arrange:
		database = TransactionDetailSymbolDatabase()
		facade = self._create_facade(database, {})
		record = facade.node_backing.to_detail_record(_detail_transfer(), 'unconfirmed', DETAIL_HASH)
		view = TransactionViewRecord(
			DETAIL_HASH, None, None, TransactionType.TRANSFER, DETAIL_SENDER, DETAIL_RECIPIENT,
			[{'message': {'type': 0, 'payload': '4869'}}], (TransactionMosaicRecord(NATIVE_MOSAIC_INFO.id, 123000000, 6),),
			datetime(2022, 11, 2, 7, 25, 23), 'AB' * 64, 176, 1, 0.125, 7, datetime(2026, 1, 7))
		database.result = TransactionDetailReadResult(record._replace(view=view), 'hit', 10, 10)
		transfer_detail = _expected_detail_transfer(123, {'type': 'plain', 'text': 'Hi'})
		expected = {
			'transactionHash': DETAIL_HASH,
			'transactionType': 'TRANSFER',
			'fromAddress': DETAIL_SENDER,
			'toAddress': DETAIL_RECIPIENT,
			'value': [{'message': {'type': 0, 'payload': '4869'}}, _expected_native_mosaic(123)],
			'embeddedTransactions': None,
			'fee': 0.125,
			'height': 7,
			'timestamp': '2026-01-07 00:00:00',
			'deadline': '2022-11-02 07:25:23',
			'signature': 'AB' * 64,
			'size': 176,
			'version': 1,
			'group': 'confirmed',
			'cosignatures': None,
			'hashLock': None,
			'detail': transfer_detail,
			'graphic': _expected_transfer_graphic(transfer_detail)
		}

		# Act:
		result = asyncio.run(facade.get_transaction_detail(DETAIL_HASH))

		# Assert:
		self.assertEqual(expected, result)
		self.assertEqual(tuple(expected), tuple(result))
		self.assertEqual([bytes.fromhex(DETAIL_HASH)], database.detail_hashes)
		self.assertEqual([], database.view_requests)
		self.assertEqual([], database.supplement_requests)
		self.assertEqual([], facade.node_backing.transport.paths)

	def test_get_transaction_detail_matches_the_list_for_an_unconfirmed_transfer(self):
		# Arrange:
		item = _detail_transfer()
		status_path = f'transactionStatus/{DETAIL_HASH}'
		detail_path = f'transactions/unconfirmed/{DETAIL_HASH}'
		facade = self._create_facade(TransactionDetailSymbolDatabase(), {
			status_path: {'group': 'unconfirmed', 'hash': DETAIL_HASH}, detail_path: item})
		transfer_detail = _expected_detail_transfer(123, {'type': 'plain', 'text': 'Hi'})

		# Act + Assert:
		self._assert_pending_detail(facade, DETAIL_HASH, [item], {
			'group': 'unconfirmed', 'cosignatures': None, 'hashLock': None,
			'detail': transfer_detail, 'graphic': _expected_transfer_graphic(transfer_detail)})
		self.assertEqual([status_path, detail_path], facade.node_backing.transport.paths)

	def test_get_transaction_detail_matches_the_list_when_partial_aggregate_child_hash_is_lowercase(self):
		# Arrange:
		aggregate = get_unconfirmed_transaction(TransactionType.AGGREGATE_BONDED)
		aggregate.pop('id')
		children = get_unconfirmed_aggregate_children(aggregate['meta']['hash'])
		transaction_hash = 'AB' * 32
		aggregate['meta'] = create_meta_info(transaction_hash)
		for child in children:
			child['meta']['aggregateHash'] = transaction_hash

		node_children = [{**child, 'meta': {**child['meta'], 'aggregateHash': transaction_hash.lower()}} for child in children]
		payload = {'meta': aggregate['meta'], 'transaction': {**aggregate['transaction'], 'transactions': node_children}}
		status_path = f'transactionStatus/{transaction_hash}'
		detail_path = f'transactions/partial/{transaction_hash}'
		lock_path = f'lock/hash/{transaction_hash}'
		lock = {
			'hash': transaction_hash, 'ownerAddress': children[0]['transaction']['recipientAddress'],
			'mosaicId': NATIVE_MOSAIC_INFO.id, 'amount': '10000000', 'endHeight': '12', 'status': 0
		}
		facade = self._create_facade(TransactionDetailSymbolDatabase(), {
			status_path: {'group': 'partial', 'hash': transaction_hash}, detail_path: payload, lock_path: {'lock': lock}})
		expected_lock = {
			'transactionHash': transaction_hash, 'ownerAddress': DETAIL_RECIPIENT, 'endHeight': 12, 'status': 'unused',
			'mosaics': [{**_expected_native_mosaic(10), 'isNative': True}]
		}

		# Act + Assert:
		self._assert_pending_detail(facade, transaction_hash, [aggregate, *children], {
			'group': 'partial', 'cosignatures': [], 'hashLock': expected_lock,
			'detail': {'transactionsHash': '2C03591ED233B317D8617565D7F75085E0710804EB836933171DDEBC3BBC4294'},
			'graphic': _expected_transfer_graphic(_expected_detail_transfer(5, None))})
		self.assertEqual([status_path, detail_path, lock_path], facade.node_backing.transport.paths)
		self.assertEqual(bytes.fromhex(transaction_hash), facade.symbol_db.supplement_requests[0][1].hash_lock.hash)

	def test_get_transaction_detail_rejects_confirmed_status_without_a_database_hit(self):
		# Arrange:
		database = TransactionDetailSymbolDatabase(TransactionDetailReadResult(None, 'confirmed_lag', 10, 10))
		status_path = f'transactionStatus/{DETAIL_HASH}'
		facade = self._create_facade(database, {status_path: {'group': 'confirmed', 'hash': DETAIL_HASH, 'height': '11'}})

		# Act + Assert:
		with self.assertRaises(SymbolDataUnavailable) as error:
			asyncio.run(facade.get_transaction_detail(DETAIL_HASH))

		self.assertEqual(
			'Symbol transaction detail data is unavailable: confirmed transaction is not in the database', str(error.exception))
		self.assertEqual([status_path], facade.node_backing.transport.paths)
		self.assertEqual([], database.view_requests)

	def test_get_transaction_detail_rejects_disappearing_pending_detail(self):
		# Arrange:
		status_path = f'transactionStatus/{DETAIL_HASH}'
		for group in ('unconfirmed', 'partial'):
			with self.subTest(group=group):
				detail_path = f'transactions/{group}/{DETAIL_HASH}'
				database = TransactionDetailSymbolDatabase()
				facade = self._create_facade(database, {
					status_path: {'group': group, 'hash': DETAIL_HASH}, detail_path: SymbolNodeNotFound()})

				# Act + Assert:
				with self.assertRaises(SymbolDataUnavailable) as error:
					asyncio.run(facade.get_transaction_detail(DETAIL_HASH))

				self.assertEqual('Symbol transaction detail data is unavailable: pending detail is missing', str(error.exception))
				self.assertEqual([status_path, detail_path], facade.node_backing.transport.paths)
				self.assertEqual([], database.view_requests)

	def test_get_transaction_detail_maps_node_and_data_errors_to_unavailability(self):
		# Arrange:
		status_path = f'transactionStatus/{DETAIL_HASH}'
		detail_path = f'transactions/unconfirmed/{DETAIL_HASH}'
		status = {'group': 'unconfirmed', 'hash': DETAIL_HASH}
		node_error = SymbolNodeUnavailable()
		data_error = SymbolDataInvalid('unconfirmed_transaction', 'invalid node response')
		cases = (
			(node_error, {status_path: node_error}, None, [status_path]),
			(data_error, {status_path: status, detail_path: _detail_transfer()}, data_error, [status_path, detail_path])
		)

		# Act + Assert:
		for expected_cause, responses, view_error, expected_paths in cases:
			with self.subTest(cause=type(expected_cause).__name__):
				database = TransactionDetailSymbolDatabase(pending_view_error=view_error)
				facade = self._create_facade(database, responses)
				with self.assertRaises(SymbolDataUnavailable) as error:
					asyncio.run(facade.get_transaction_detail(DETAIL_HASH))

				self.assertEqual('Symbol transaction detail data is unavailable', str(error.exception))
				self.assertIs(expected_cause, error.exception.__cause__)
				self.assertEqual(expected_paths, facade.node_backing.transport.paths)
				self.assertEqual([], database.supplement_requests)
