import { apiNodeListResponse, peerNodeListResponse } from '../../../../__fixtures__/api/symbol/node-list';
import { nodeList } from '../../../../__fixtures__/local/symbol/node-list';
import appConfig from '@/app/config';
import * as serverUtils from '@/app/utils/server';
import { fetchNodeList } from '@/app/variants/symbol/api/nodes';

jest.mock('@/app/utils/server', () => ({
	__esModule: true,
	...jest.requireActual('@/app/utils/server')
}));

const peerURL = `${appConfig.PUBLIC_NODEWATCH_URL}/api/symbol/nodes/peer`;
const apiURL = `${appConfig.PUBLIC_NODEWATCH_URL}/api/symbol/nodes/api`;

const mockNodewatchResponses = (peerResponse, apiResponse) => {
	const responseMap = {
		[peerURL]: peerResponse,
		[apiURL]: apiResponse
	};

	return jest.spyOn(serverUtils, 'makeRequest').mockImplementation(url => Promise.resolve(responseMap[url]));
};

describe('variants/symbol/api/nodes', () => {
	afterEach(() => {
		jest.restoreAllMocks();
	});

	describe('fetchNodeList', () => {
		it('requests the peer and API node lists', async () => {
			// Arrange:
			const makeRequest = mockNodewatchResponses([], []);

			// Act:
			await fetchNodeList();

			// Assert:
			expect(makeRequest.mock.calls).toEqual([[peerURL], [apiURL]]);
		});

		it('maps peer nodes followed by API-only nodes', async () => {
			// Arrange:
			mockNodewatchResponses(peerNodeListResponse, apiNodeListResponse);

			// Act:
			const result = await fetchNodeList();

			// Assert:
			expect(result).toStrictEqual(nodeList);
		});

		it('returns an empty list when there are no nodes', async () => {
			// Arrange:
			mockNodewatchResponses([], []);

			// Act:
			const result = await fetchNodeList();

			// Assert:
			expect(result).toStrictEqual([]);
		});

		it.each([peerURL, apiURL])('rejects when a request fails (%s)', async failingURL => {
			// Arrange:
			const error = new Error('Nodewatch request failed');
			const responseMap = {
				[peerURL]: peerNodeListResponse,
				[apiURL]: apiNodeListResponse
			};
			jest.spyOn(serverUtils, 'makeRequest').mockImplementation(url =>
				(url === failingURL ? Promise.reject(error) : Promise.resolve(responseMap[url])));

			// Act:
			const result = fetchNodeList();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});
});
