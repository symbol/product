// Symbol account, block, node and transaction statistics come from Explorer REST and market data from CoinGecko.
import config from '@/app/config';
import { TRANSACTION_CHART_TYPE } from '@/app/constants';
import { formatTransactionsPerBlock, transactionChartFilterToType, truncateDecimals } from '@/app/utils/common';
import { createApiUrl, createCursorURL, createSearchCriteria, makeRequest } from '@/app/utils/server';

/** @typedef {import('../types/Stats').BlockStatistics} BlockStatistics */
/** @typedef {import('../types/Stats').MarketData} MarketData */
/** @typedef {import('../types/Stats').NodeStatistics} NodeStatistics */
/** @typedef {import('../types/Stats').TransactionChart} TransactionChart */
/** @typedef {import('../types/Stats').TransactionStatistics} TransactionStatistics */

const TRANSACTION_CHART_BLOCK_COUNT = 240;

export const fetchAccountStats = async () => {
	const stats = await makeRequest(createApiUrl('account/statistics'));

	return {
		total: stats.total,
		harvesting: stats.harvestedAccounts,
		eligibleForHarvesting: stats.eligibleHarvestAccounts,
		top10AccountsImportance: truncateDecimals(stats.top10AccountsImportance, 2),
		harvestingAccountsPercentage: stats.harvestingAccountsPercentage,
		importanceBreakdown: stats.importanceBreakdown,
		harvestingAccountsChart: stats.harvestingAccountsChart
	};
};

/**
 * Fetches the transaction chart.
 * @param {object} filter - The chart filter (isPerDay, isPerMonth).
 * @returns {Promise<TransactionChart>} The transaction chart.
 */
export const fetchTransactionChart = async filter => {
	const type = transactionChartFilterToType(filter);

	if (TRANSACTION_CHART_TYPE.DAILY === type) {
		const startDate = new Date();
		startDate.setDate(startDate.getDate() - 90);
		const statistics = await fetchTransactionStatisticsRange(startDate, 'day');

		return statistics.data.map(item => [item.period, item.totalTransactions]);
	}

	if (TRANSACTION_CHART_TYPE.MONTHLY === type) {
		const startDate = new Date();
		startDate.setMonth(startDate.getMonth() - 48);
		const statistics = await fetchTransactionStatisticsRange(startDate, 'month');

		return statistics.data.map(item => [`${item.period}-01`, item.totalTransactions]);
	}

	// The chart counts top-level transactions, like the REST average, so it reads the block DTO directly.
	const searchCriteria = createSearchCriteria({ pageSize: TRANSACTION_CHART_BLOCK_COUNT });
	const blocks = await makeRequest(createCursorURL(createApiUrl('blocks'), searchCriteria));

	return blocks.map(block => [block.height, block.topLevelTransactions]).reverse();
};

/**
 * Fetches the transaction statistics.
 * @returns {Promise<TransactionStatistics>} The transaction statistics.
 */
export const fetchTransactionStats = async () => {
	const statistics = await makeRequest(createApiUrl('transaction/statistics'));

	return transactionStatisticsFromDTO(statistics);
};

/**
 * Fetches the block statistics.
 * @returns {Promise<BlockStatistics>} The block statistics.
 */
export const fetchBlockStats = async () => {
	const blockStatisticsDTO = await makeRequest(createApiUrl('block/statistics'));

	return blockStatisticsFromDTO(blockStatisticsDTO);
};

/**
 * Fetches the node statistics.
 * @returns {Promise<NodeStatistics>} The node statistics.
 */
export const fetchNodeStats = async () => {
	const nodeStatisticsDTO = await makeRequest(createApiUrl('node/statistics'));

	return nodeStatisticsFromDTO(nodeStatisticsDTO);
};

/**
 * Fetches the current XYM market data from CoinGecko.
 * @returns {Promise<MarketData>} The market data.
 */
export const fetchMarketData = async () => {
	const response = await makeRequest(config.PUBLIC_SYMBOL_MARKET_DATA_URL);

	return marketDataFromDTO(response[0]);
};

/**
 * Fetches the daily XYM price from CoinGecko.
 * @param {string|number} timestamp - The time whose local calendar date selects the daily price.
 * @param {string} currency - The fiat currency ticker, in any case.
 * @returns {Promise<number|null>} The price in that currency, or null when unavailable or zero.
 */
export const fetchPriceByDate = async (timestamp, currency) => {
	const date = new Date(timestamp);
	const yyyy = date.getFullYear();
	let mm = date.getMonth() + 1;
	let dd = date.getDate();

	if (dd < 10)
		dd = '0' + dd;
	if (mm < 10)
		mm = '0' + mm;

	const formattedDate = dd + '-' + mm + '-' + yyyy;
	const response = await makeRequest(`${config.PUBLIC_SYMBOL_HISTORICAL_PRICE_URL}?date=${formattedDate}`);

	return response?.market_data?.current_price[currency.toLowerCase()] || null;
};

/**
 * Maps the block statistics from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {BlockStatistics} The mapped block statistics.
 */
const blockStatisticsFromDTO = data => ({
	blockTimeChart: data.blockTimeChart,
	blockFeeChart: data.blockFeeChart,
	blockDifficultyChart: data.blockDifficultyChart,
	blockTime: data.blockTime,
	blockFee: data.blockFee,
	blockDifficulty: data.blockDifficulty
});

/**
 * Maps the market data from the CoinGecko DTO.
 * @param {object} data - Raw data from the response.
 * @returns {MarketData} The mapped market data.
 */
const marketDataFromDTO = data => ({
	price: data.current_price,
	priceChange: data.price_change_percentage_24h,
	volume: data.total_volume,
	circulatingSupply: data.circulating_supply,
	marketCap: data.market_cap,
	treasury: 0
});

const fetchTransactionStatisticsRange = (startDate, periodType) => {
	const startDateString = startDate.toISOString().slice(0, 10);
	const endDateString = new Date().toISOString().slice(0, 10);

	return makeRequest(createApiUrl('transaction/statistics/range'
		+ `?startDate=${startDateString}&endDate=${endDateString}&periodType=${periodType}`));
};

/**
 * Maps the transaction statistics from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {TransactionStatistics} The mapped transaction statistics.
 */
const transactionStatisticsFromDTO = data => ({
	averagePerBlock: formatTransactionsPerBlock(data.averagePerBlock),
	total: data.total,
	last30Days: data.last30Days,
	last24Hours: data.last24Hours
});

/**
 * Maps the node statistics from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {NodeStatistics} The mapped node statistics.
 */
const nodeStatisticsFromDTO = data => ({
	total: data.total,
	supernodes: null
});
