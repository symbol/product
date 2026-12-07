import asyncio
import configparser
from datetime import datetime, timezone

from symbollightapi.model.Exceptions import NodeException
from zenlog import log

from puller.db.SymbolDatabase import SymbolDatabase
from puller.facade.async_utils import CONTROL_FLOW_EXCEPTIONS, log_cleanup_failure_safely, select_exception_by_priority
from puller.facade.SymbolPuller import DatabaseConfiguration
from puller.facade.SymbolPullerConnector import SymbolPullerConnector
from puller.model.symbol.Node import create_node_row


def _utc_now():
	# Store UTC wall time in PostgreSQL's timestamp without time zone.
	return datetime.now(timezone.utc).replace(tzinfo=None)


class SymbolNodeSync:
	"""Copies the current Nodewatch node lists to the Symbol database."""

	def __init__(
		self, nodewatch_url, config_file, connector_factory=SymbolPullerConnector, time_source=_utc_now, *, database_factory=SymbolDatabase
	):
		"""Creates the resources for one node sync lifecycle."""

		config = configparser.ConfigParser()
		config.read(config_file)
		self.symbol_db = database_factory(DatabaseConfiguration(**config['symbol_db']))
		self._connector = connector_factory(nodewatch_url.rstrip('/'), 10, connection_limit=2)
		self._time_source = time_source

	async def __aenter__(self):
		"""Opens the node connector and database."""

		try:
			await self._connector.open()
			self.symbol_db.__enter__()
		except BaseException as primary_error:  # pylint: disable=broad-exception-caught
			await self._close_connector(primary_error)
			raise

		return self

	async def __aexit__(self, exc_type, exc_value, traceback):
		"""Closes both resources with the Symbol puller lifecycle's exception priorities."""

		database_error = None
		try:
			self.symbol_db.__exit__(exc_type, exc_value, traceback)
		except BaseException as error:  # pylint: disable=broad-exception-caught
			database_error = error

		await self._close_connector(exc_value, database_error)
		return False

	async def _close_connector(self, primary_error, database_error=None):
		selected_error = select_exception_by_priority(primary_error, database_error)
		try:
			await self._connector.close()
		except BaseException as connector_error:  # pylint: disable=broad-exception-caught
			selected_error = select_exception_by_priority(selected_error, connector_error)
			if selected_error is not connector_error and not isinstance(connector_error, CONTROL_FLOW_EXCEPTIONS):
				log_cleanup_failure_safely(log, f'Failed to close Nodewatch connector: {connector_error}')

		if database_error is not None and selected_error is not database_error and not isinstance(database_error, CONTROL_FLOW_EXCEPTIONS):
			log_cleanup_failure_safely(log, f'Failed to close Symbol node sync database: {database_error}')

		if selected_error is not None and selected_error is not primary_error:
			raise selected_error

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
