// Symbol variant — account statistics use the REST API; other statistics still use stub fixtures.
import { stubBlockStats, stubMarketData, stubNodes, stubTransactionChart, stubTransactionStats } from './fixtures';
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
export const fetchBlockStats = stubValue(stubBlockStats);
export const fetchNodeStats = () => Promise.resolve({ total: stubNodes.length, supernodes: 2 });
export const fetchMarketData = stubValue(stubMarketData);
export const fetchPriceByDate = () => Promise.resolve(0.031);
