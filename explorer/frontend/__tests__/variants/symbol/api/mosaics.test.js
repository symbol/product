import {
	customMosaicResponse,
	mosaicWithoutAliasResponse,
	nativeMosaicResponse
} from '../../../../__fixtures__/api/symbol/mosaic-info';
import { mosaicListResponse } from '../../../../__fixtures__/api/symbol/mosaic-list';
import { customMosaic, mosaicWithoutAlias, nativeMosaic } from '../../../../__fixtures__/local/symbol/mosaic-info';
import { mosaicList } from '../../../../__fixtures__/local/symbol/mosaic-list';
import { error404Response, runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import config from '@/app/config';
import * as server from '@/app/utils/server';
import { fetchMosaicInfo, fetchMosaicPage } from '@/app/variants/symbol/api/mosaics';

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
const mosaicURL = `${symbolApiBaseURL}/mosaic`;
const emptyPageResponse = [];
const error400Response = {
	response: {
		data: {
			status: 400
		}
	}
};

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

	describe('fetchMosaicInfo', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the mosaic by id',
					config: { params: customMosaicResponse.id },
					expected: { url: `${mosaicURL}/7722C27C8C9ADABA` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchMosaicInfo,
				response: customMosaicResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the native mosaic',
					config: { response: nativeMosaicResponse },
					expected: { result: nativeMosaic }
				},
				{
					description: 'maps a mosaic with an alias',
					config: { response: customMosaicResponse },
					expected: { result: customMosaic }
				},
				{
					description: 'maps a mosaic without an alias',
					config: { response: mosaicWithoutAliasResponse },
					expected: { result: mosaicWithoutAlias }
				},
				{
					description: 'returns null when the mosaic does not exist',
					config: { error: error404Response },
					expected: { result: null }
				},
				{
					description: 'returns null when the mosaic is invalid',
					config: { error: error400Response },
					expected: { result: null }
				}
			];

			runApiResultTests({ functionToTest: fetchMosaicInfo, cases: resultCases });
		});
	});
});
