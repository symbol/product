import { apiNodeListResponse, peerNodeListResponse } from '../../../../__fixtures__/api/symbol/node-list';
import appConfig from '@/app/config';
import * as serverUtils from '@/app/utils/server';
import { fetchNodeStats } from '@/app/variants/symbol/api/stats';

jest.mock('@/app/utils/server', () => ({
	__esModule: true,
	...jest.requireActual('@/app/utils/server')
}));

const peerURL = `${appConfig.PUBLIC_NODEWATCH_URL}/api/symbol/nodes/peer`;
const apiURL = `${appConfig.PUBLIC_NODEWATCH_URL}/api/symbol/nodes/api`;
const responseMap = {
	[peerURL]: peerNodeListResponse,
	[apiURL]: apiNodeListResponse
};

describe('variants/symbol/api/stats', () => {
	afterEach(() => {
		jest.restoreAllMocks();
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
