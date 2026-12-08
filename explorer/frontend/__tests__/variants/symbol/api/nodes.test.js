import { nodeListResponse } from '../../../../__fixtures__/api/symbol/node-list';
import { nodeList } from '../../../../__fixtures__/local/symbol/node-list';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as serverUtils from '@/app/utils/server';
import { fetchNodeList } from '@/app/variants/symbol/api/nodes';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const nodeListURL = 'https://explorer.backend/nodes';

// Tests

describe('variants/symbol/api/nodes', () => {
	describe('fetchNodeList', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the node list',
					config: {},
					expected: { url: nodeListURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchNodeList,
				response: nodeListResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the node list in response order',
					config: { response: nodeListResponse },
					expected: { result: nodeList }
				},
				{
					description: 'returns an empty list when there are no nodes',
					config: { response: [] },
					expected: { result: [] }
				}
			];

			runApiResultTests({ functionToTest: fetchNodeList, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchNodeList();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});
});
