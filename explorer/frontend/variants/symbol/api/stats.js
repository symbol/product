// Symbol variant — stats API. Block statistics come from Explorer REST; the rest are static stubs.
import { stubAccountStats, stubMarketData, stubNodes, stubTransactionChart, stubTransactionStats } from './fixtures';
import { stubValue } from './stub';
import { createApiUrl, makeRequest } from '@/app/utils/server';

/** @typedef {import('../types/Stats').BlockStatistics} BlockStatistics */

export const fetchAccountStats = stubValue(stubAccountStats);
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
