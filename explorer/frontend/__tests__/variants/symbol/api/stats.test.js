import { accountStatisticsResponse } from '../../../../__fixtures__/api/symbol/account-statistics';
import { blockStatisticsResponse } from '../../../../__fixtures__/api/symbol/block-statistics';
import { nodeStatisticsResponse } from '../../../../__fixtures__/api/symbol/node-statistics';
import { blockStatistics } from '../../../../__fixtures__/local/symbol/block-statistics';
import { nodeStatistics } from '../../../../__fixtures__/local/symbol/node-statistics';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as serverUtils from '@/app/utils/server';
import { fetchAccountStats, fetchBlockStats, fetchNodeStats } from '@/app/variants/symbol/api/stats';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const blockStatisticsURL = 'https://explorer.backend/block/statistics';
const nodeStatisticsURL = 'https://explorer.backend/node/statistics';

// Tests

describe('variants/symbol/api/stats', () => {
	describe('fetchAccountStats', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests account statistics',
					config: {},
					expected: { url: 'https://explorer.backend/account/statistics' }
				}
			];

			runApiRequestTests({
				functionToTest: fetchAccountStats,
				response: accountStatisticsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'formats the importance label while preserving server harvesting and chart data',
					config: { response: accountStatisticsResponse },
					expected: {
						result: {
							total: 321308,
							harvesting: 13,
							eligibleForHarvesting: 631,
							top10AccountsImportance: 94.95,
							harvestingAccountsPercentage: 0.31,
							importanceBreakdown: [
								[94.95226994005633, 'TA2FRULNSAM4LRIT5UIX56VGDJP5OZ56Y4F6FPQ'],
								[5.047730059943678, 'Rest']
							],
							harvestingAccountsChart: [
								[0.31, 'Harvesting'],
								[99.69, 'Not harvesting']
							]
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchAccountStats, cases: resultCases });
		});

		it('propagates a service unavailable error instead of returning stub statistics', async () => {
			// Arrange:
			const error = { response: { status: 503 } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act + Assert:
			await expect(fetchAccountStats()).rejects.toBe(error);
		});
	});

	describe('fetchBlockStats', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the block statistics',
					config: {},
					expected: { url: blockStatisticsURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchBlockStats,
				response: blockStatisticsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the block statistics',
					config: { response: blockStatisticsResponse },
					expected: { result: blockStatistics }
				}
			];

			runApiResultTests({ functionToTest: fetchBlockStats, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchBlockStats();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});

	describe('fetchNodeStats', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the node statistics',
					config: {},
					expected: { url: nodeStatisticsURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchNodeStats,
				response: nodeStatisticsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the node statistics',
					config: { response: nodeStatisticsResponse },
					expected: { result: nodeStatistics }
				}
			];

			runApiResultTests({ functionToTest: fetchNodeStats, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchNodeStats();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});
});
