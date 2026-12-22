import {
	namespaceResponse,
	namespaceWithMosaicsResponse,
	nativeNamespaceResponse
} from '../../../../__fixtures__/api/symbol/namespace-info';
import { namespaceListResponse } from '../../../../__fixtures__/api/symbol/namespace-list';
import { namespace, namespaceWithMosaics, nativeNamespace } from '../../../../__fixtures__/local/symbol/namespace-info';
import { namespaceList } from '../../../../__fixtures__/local/symbol/namespace-list';
import { error404Response, runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import config from '@/app/config';
import * as server from '@/app/utils/server';
import { fetchNamespaceInfo, fetchNamespacePage } from '@/app/variants/symbol/api/namespaces';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const symbolApiBaseURL = 'https://explorer.backend/api/symbol';
const namespacesURL = `${symbolApiBaseURL}/namespaces`;
const namespaceURL = `${symbolApiBaseURL}/namespace`;
const emptyPageResponse = [];
const error400Response = {
	response: {
		data: {
			status: 400
		}
	}
};

// Tests

describe('variants/symbol/api/namespaces', () => {
	beforeEach(() => {
		config.PUBLIC_API_BASE_URL = symbolApiBaseURL;
	});

	describe('fetchNamespacePage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the first page with the default page size',
					config: { params: {} },
					expected: { url: `${namespacesURL}?limit=10&offset=0` }
				},
				{
					description: 'requests the given page when "pageNumber" and "pageSize" are provided',
					config: {
						params: {
							pageNumber: 2,
							pageSize: 123
						}
					},
					expected: { url: `${namespacesURL}?limit=123&offset=123` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchNamespacePage,
				response: emptyPageResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the namespaces',
					config: { response: namespaceListResponse },
					expected: {
						result: {
							data: namespaceList,
							pageNumber: 1
						}
					}
				},
				{
					description: 'returns an empty page when there are no namespaces',
					config: { response: emptyPageResponse },
					expected: {
						result: {
							data: [],
							pageNumber: 1
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchNamespacePage, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 400 } } };
			jest.spyOn(server, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchNamespacePage();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});

	describe('fetchNamespaceInfo', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the namespace by id',
					config: { params: namespaceWithMosaicsResponse.id },
					expected: { url: `${namespaceURL}/C440B80BCE158950` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchNamespaceInfo,
				response: namespaceWithMosaicsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the native namespace',
					config: { response: nativeNamespaceResponse },
					expected: { result: nativeNamespace }
				},
				{
					description: 'maps a namespace with sub-namespaces',
					config: { response: namespaceWithMosaicsResponse },
					expected: { result: namespaceWithMosaics }
				},
				{
					description: 'maps a namespace without mosaics',
					config: { response: namespaceResponse },
					expected: { result: namespace }
				},
				{
					description: 'returns null when the namespace does not exist',
					config: { error: error404Response },
					expected: { result: null }
				},
				{
					description: 'returns null when the namespace is invalid',
					config: { error: error400Response },
					expected: { result: null }
				}
			];

			runApiResultTests({ functionToTest: fetchNamespaceInfo, cases: resultCases });
		});
	});
});
