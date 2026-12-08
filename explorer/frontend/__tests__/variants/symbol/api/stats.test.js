import { accountStatisticsResponse } from '../../../../__fixtures__/api/symbol/account-statistics';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as utils from '@/app/utils/server';
import { fetchAccountStats } from '@/app/variants/symbol/api/stats';

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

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
			jest.spyOn(utils, 'makeRequest').mockRejectedValue(error);

			// Act + Assert:
			await expect(fetchAccountStats()).rejects.toBe(error);
		});
	});
});
