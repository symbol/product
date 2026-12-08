import { blockStatisticsResponse } from '../../../../__fixtures__/api/symbol/block-statistics';
import { apiNodeListResponse, peerNodeListResponse } from '../../../../__fixtures__/api/symbol/node-list';
import { blockStatistics } from '../../../../__fixtures__/local/symbol/block-statistics';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import appConfig from '@/app/config';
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
const peerURL = `${appConfig.PUBLIC_NODEWATCH_URL}/api/symbol/nodes/peer`;
const apiURL = `${appConfig.PUBLIC_NODEWATCH_URL}/api/symbol/nodes/api`;
const responseMap = {
	[peerURL]: peerNodeListResponse,
	[apiURL]: apiNodeListResponse
};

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
		it('returns node statistics', async () => {
			// Arrange:
			jest.spyOn(serverUtils, 'makeRequest').mockImplementation(url => Promise.resolve(responseMap[url]));

			// Act:
			const result = await fetchNodeStats();

			// Assert:
			expect(result).toStrictEqual({ total: 3, supernodes: null });
		});

		it('rejects when the node list request fails', async () => {
			// Arrange:
			const error = new Error('Nodewatch request failed');
			jest.spyOn(serverUtils, 'makeRequest').mockImplementation(url =>
				(url === peerURL ? Promise.reject(error) : Promise.resolve(responseMap[url])));

			// Act:
			const result = fetchNodeStats();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});
});
