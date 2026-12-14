import asyncio
import configparser
from contextlib import AsyncExitStack
from datetime import datetime, timezone

from symbollightapi.model.Exceptions import NodeException
from zenlog import log

from puller.db.SymbolDatabase import SymbolDatabase
from puller.facade.SymbolPuller import DatabaseConfiguration
from puller.facade.SymbolPullerConnector import SymbolPullerConnector
from puller.model.symbol.Node import create_node_row

NODEWATCH_REQUEST_TIMEOUT_SECONDS = 10
NODEWATCH_CONNECTION_LIMIT = 2


def _utc_now():
	# Store UTC wall time in PostgreSQL's timestamp without time zone.
	return datetime.now(timezone.utc).replace(tzinfo=None)


class SymbolNodeSync:
	"""Copies the current Nodewatch node lists to the Symbol database."""

	def __init__(self, nodewatch_url, config_file, connector_factory=SymbolPullerConnector, time_source=_utc_now):
		"""Creates the resources for one node sync lifecycle."""

		config = configparser.ConfigParser()
		config.read(config_file)
		self.symbol_db = SymbolDatabase(DatabaseConfiguration(**config['symbol_db']))
		self._connector = connector_factory(
			nodewatch_url.rstrip('/'), NODEWATCH_REQUEST_TIMEOUT_SECONDS, connection_limit=NODEWATCH_CONNECTION_LIMIT)
		self._time_source = time_source
		self._exit_stack = None

	async def __aenter__(self):
		"""Opens the node connector and database."""

		async with AsyncExitStack() as stack:
			await stack.enter_async_context(self._connector)
			stack.enter_context(self.symbol_db)
			self._exit_stack = stack.pop_all()

		return self

	async def __aexit__(self, exc_type, exc_value, traceback):
		"""Exits the database and connector contexts in reverse order."""

		return await self._exit_stack.__aexit__(exc_type, exc_value, traceback)

	async def sync_nodes(self):
		"""Fetches both node lists and atomically replaces the persisted snapshot."""

		peer_request = asyncio.create_task(self._connector.get('api/symbol/nodes/peer'))
		api_request = asyncio.create_task(self._connector.get('api/symbol/nodes/api'))
		try:
			peer, api = await asyncio.gather(peer_request, api_request)
		except BaseException:  # pylint: disable=broad-exception-caught
			# Gather propagates the first failure. Cancel and collect the other request before closing the connector.
			peer_request.cancel()
			api_request.cancel()
			await asyncio.gather(peer_request, api_request, return_exceptions=True)
			raise

		if not isinstance(peer, list) or not isinstance(api, list):
			raise NodeException('Malformed Nodewatch node list response')

		synced_at = self._time_source()
		rows = [create_node_row(item, list_order, synced_at) for list_order, item in enumerate(peer + api)]
		self.symbol_db.replace_nodes(rows)
		log.info(f'Symbol node sync completed: peer={len(peer)} api={len(api)}')
