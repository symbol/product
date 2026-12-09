from puller.facade.SymbolNodeSync import SymbolNodeSync


def add_arguments(parser):
	"""Adds the sync-nodes command arguments to a parser."""

	parser.add_argument('--nodewatch-url', required=True)
	parser.add_argument('--db-config', required=True)
	parser.set_defaults(run_main=run_main)


async def run_main(  # pylint: disable=unused-argument
	args, symbol_puller_factory=None, environment=None, *, node_sync_factory=SymbolNodeSync
):
	"""Synchronizes Symbol nodes for the parsed Nodewatch URL and database configuration."""

	async with node_sync_factory(args.nodewatch_url, args.db_config) as node_sync:
		await node_sync.sync_nodes()
