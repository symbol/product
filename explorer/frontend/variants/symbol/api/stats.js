// Symbol variant — stats API. Block and transaction statistics come from Explorer REST.
import { stubAccountStats, stubMarketData, stubNodes } from './fixtures';
import { stubValue } from './stub';
import { TRANSACTION_CHART_TYPE } from '@/app/constants';
import { formatTransactionsPerBlock, transactionChartFilterToType } from '@/app/utils/common';
import { createApiUrl, createCursorURL, createSearchCriteria, makeRequest } from '@/app/utils/server';

/** @typedef {import('../types/Stats').BlockStatistics} BlockStatistics */
/** @typedef {import('../types/Stats').TransactionChart} TransactionChart */
/** @typedef {import('../types/Stats').TransactionStatistics} TransactionStatistics */

const TRANSACTION_CHART_BLOCK_COUNT = 240;

export const fetchAccountStats = stubValue(stubAccountStats);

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

export const fetchNodeStats = () => Promise.resolve({ total: stubNodes.length, supernodes: 2 });
export const fetchMarketData = stubValue(stubMarketData);
export const fetchPriceByDate = () => Promise.resolve(0.031);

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
