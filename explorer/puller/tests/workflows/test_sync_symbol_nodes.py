import pytest

from puller.workflows.symbol import main, parse_args


class RecordingSymbolNodeSync:
	def __init__(self, events):
		self._events = events

	async def __aenter__(self):
		self._events.append(('enter',))
		return self

	async def __aexit__(self, *_):
		self._events.append(('exit',))

	async def sync_nodes(self):
		self._events.append(('sync_nodes',))


@pytest.mark.parametrize(
	('arguments', 'missing_option'),
	[
		(['--db-config', 'test_config.ini'], '--nodewatch-url'),
		(['--nodewatch-url', 'https://nodewatch.example/'], '--db-config')
	],
	ids=['nodewatch-url', 'db-config'])
async def test_sync_nodes_requires_option(arguments, missing_option, capsys):
	# Act:
	with pytest.raises(SystemExit) as exception:
		await main(['sync-nodes', *arguments])

	# Assert:
	assert 2 == exception.value.code
	assert f'the following arguments are required: {missing_option}' in capsys.readouterr().err


async def test_sync_nodes_uses_parsed_args():
	# Arrange:
	arguments = parse_args(['sync-nodes', '--nodewatch-url', 'https://nodewatch.example/', '--db-config', 'test_config.ini'])
	events = []

	def node_sync_factory(nodewatch_url, config_file):
		events.append(('create', nodewatch_url, config_file))
		return RecordingSymbolNodeSync(events)

	# Act:
	await arguments.run_main(arguments, None, None, node_sync_factory=node_sync_factory)

	# Assert:
	assert [
		('create', 'https://nodewatch.example/', 'test_config.ini'),
		('enter',),
		('sync_nodes',),
		('exit',)
	] == events
