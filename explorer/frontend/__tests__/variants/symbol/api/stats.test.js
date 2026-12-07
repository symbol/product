import { blockStatisticsResponse } from '../../../../__fixtures__/api/symbol/block-statistics';
import { blockStatistics } from '../../../../__fixtures__/local/symbol/block-statistics';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as serverUtils from '@/app/utils/server';
import { fetchBlockStats } from '@/app/variants/symbol/api/stats';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const blockStatisticsURL = 'https://explorer.backend/block/statistics';

// Tests

describe('variants/symbol/api/stats', () => {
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
});
