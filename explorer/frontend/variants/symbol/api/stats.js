// Symbol variant — account statistics use the REST API; other statistics still use stub fixtures.
import { stubMarketData, stubNodes, stubTransactionChart, stubTransactionStats } from './fixtures';
import { stubValue } from './stub';
import { truncateDecimals } from '@/app/utils/common';
import { createApiUrl, makeRequest } from '@/app/utils/server';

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

export const fetchTransactionChart = stubValue(stubTransactionChart);
export const fetchTransactionStats = stubValue(stubTransactionStats);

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
