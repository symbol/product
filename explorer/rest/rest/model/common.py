from collections import namedtuple

DEFAULT_HARVESTING_ACTIVE_WINDOW_DAYS = 60
DEFAULT_NODE_REQUEST_TIMEOUT_SECONDS = 5

STATISTICS_CACHE_TTL_SECONDS = 900
STATISTICS_CACHE_MAX_ENTRIES = 4
STATISTICS_RANGE_CACHE_MAX_ENTRIES = 64

# Cache finalized prefixes every 10,000 blocks (about 3.5 days). Refills take about 0.6 s for the total and up to 6 s for 48 months.
TRANSACTION_STATISTICS_CHECKPOINT_INTERVAL = 10000
# Checkpoint keys are immutable. The TTL only bounds memory.
TRANSACTION_STATISTICS_CHECKPOINT_CACHE_TTL_SECONDS = 86400
# Keep the current checkpoint and the one it replaced.
TRANSACTION_STATISTICS_CHECKPOINT_CACHE_MAX_ENTRIES = 2

DatabaseConfig = namedtuple('DatabaseConfig', ['database', 'user', 'password', 'host', 'port'])
Pagination = namedtuple('Pagination', ['limit', 'offset'])
Sorting = namedtuple('Sorting', ['field', 'order'])
RestConfig = namedtuple(
	'RestConfig',
	['network_name', 'node_url', 'max_lag_blocks', 'harvesting_active_window_days', 'node_request_timeout_seconds']
)
