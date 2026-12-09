import argparse
import asyncio

from puller.facade.SymbolPuller import SymbolPuller
from puller.workflows import refresh_symbol_accounts, sync_symbol_block, sync_symbol_nodes
from puller.workflows.log_utils import configure_logging

COMMANDS = (
	(
		'sync-block',
		'Synchronize Symbol block headers. A database lock rejects overlapping sync-block and refresh-accounts runs, including manual runs. '
		'Once connected to the database, overlaps fail immediately with a nonzero exit; scheduling and retries are external.',
		sync_symbol_block
	),
	(
		'refresh-accounts',
		'Refresh Symbol accounts. A database lock rejects overlapping sync-block and refresh-accounts runs, including manual runs. '
		'Once connected to the database, overlaps fail immediately with a nonzero exit; scheduling and retries are external.',
		refresh_symbol_accounts
	),
	(
		'sync-nodes',
		'Copy the Nodewatch Symbol peer and API node lists into symbol_nodes, replacing the previous list. '
		'Runs independently of sync-block and refresh-accounts; scheduling and retries are external.',
		sync_symbol_nodes
	)
)


def _register_commands(subparsers):
	for name, help_text, module in COMMANDS:
		parser = subparsers.add_parser(name, help=help_text, description=help_text)
		module.add_arguments(parser)


def create_parser():
	"""Creates the Symbol workflow dispatcher parser."""

	parser = argparse.ArgumentParser(description='Run a Symbol puller workflow.')
	subparsers = parser.add_subparsers(dest='command', title='commands', metavar='<command>')
	_register_commands(subparsers)
	return parser


def parse_args(argv=None):
	"""Parses dispatcher arguments and rejects a missing command."""

	parser = create_parser()
	args = parser.parse_args(argv)
	if not hasattr(args, 'run_main'):
		parser.print_help()
		raise SystemExit(0)

	return args


async def main(argv=None, symbol_puller_factory=SymbolPuller, environment=None):
	"""Dispatches one Symbol workflow command."""

	configure_logging()

	args = parse_args(argv)
	await args.run_main(args, symbol_puller_factory, environment)


if __name__ == '__main__':  # pragma: no cover
	asyncio.run(main())  # pragma: no cover
