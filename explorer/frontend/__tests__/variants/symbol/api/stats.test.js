import { blockStatisticsResponse } from '../../../../__fixtures__/api/symbol/block-statistics';
import { nodeStatisticsResponse } from '../../../../__fixtures__/api/symbol/node-statistics';
import { blockStatistics } from '../../../../__fixtures__/local/symbol/block-statistics';
import { nodeStatistics } from '../../../../__fixtures__/local/symbol/node-statistics';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as serverUtils from '@/app/utils/server';
import { fetchBlockStats, fetchNodeStats } from '@/app/variants/symbol/api/stats';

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
