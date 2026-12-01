import { mosaicListResponse } from '../../../../__fixtures__/api/symbol/mosaic-list';
import { mosaicList } from '../../../../__fixtures__/local/symbol/mosaic-list';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import config from '@/app/config';
import * as server from '@/app/utils/server';
import { fetchMosaicPage } from '@/app/variants/symbol/api/mosaics';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const symbolApiBaseURL = 'https://explorer.backend/api/symbol';
const mosaicsURL = `${symbolApiBaseURL}/mosaics`;
const emptyPageResponse = [];

// Tests

describe('variants/symbol/api/mosaics', () => {
	beforeEach(() => {
		config.PUBLIC_API_BASE_URL = symbolApiBaseURL;
	});

	describe('fetchMosaicPage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the first page with the default page size',
					config: { params: {} },
					expected: { url: `${mosaicsURL}?limit=10&offset=0` }
				},
				{
					description: 'requests the given page when "pageNumber" and "pageSize" are provided',
					config: {
						params: {
							pageNumber: 2,
							pageSize: 123
						}
					},
					expected: { url: `${mosaicsURL}?limit=123&offset=123` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchMosaicPage,
				response: emptyPageResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the mosaics',
					config: { response: mosaicListResponse },
					expected: {
						result: {
							data: mosaicList,
							pageNumber: 1
						}
					}
				},
				{
					description: 'returns an empty page when there are no mosaics',
					config: { response: emptyPageResponse },
					expected: {
						result: {
							data: [],
							pageNumber: 1
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchMosaicPage, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 400 } } };
			jest.spyOn(server, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchMosaicPage();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});
});
