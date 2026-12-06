import {
	accountInfoResponse,
	mainAccountInfoResponse,
	remoteAccountInfoResponse
} from '../../../../__fixtures__/api/symbol/account-info';
import { accountListResponse } from '../../../../__fixtures__/api/symbol/account-list';
import { accountInfo, mainAccountInfo, remoteAccountInfo } from '../../../../__fixtures__/local/symbol/account-info';
import { accountList } from '../../../../__fixtures__/local/symbol/account-list';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as utils from '@/app/utils/server';
import { fetchAccountInfo, fetchAccountInfoByPublicKey, fetchAccountPage } from '@/app/variants/symbol/api/accounts';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const accountsURL = 'https://explorer.backend/accounts';
const firstPageURL = `${accountsURL}?limit=10&offset=0`;
const emptyPageResponse = [];
const mosaicId = '3B1EE79644348F2A';

// Tests

describe('variants/symbol/api/accounts', () => {
	describe.each([
		['fetchAccountInfo', fetchAccountInfo, 'address'],
		['fetchAccountInfoByPublicKey', fetchAccountInfoByPublicKey, 'publicKey']
	])('%s', (name, fetchInfo, parameter) => {
		describe('request', () => {
			const requestCases = [
				{
					description: `requests the account using only the ${parameter} parameter`,
					config: { params: accountInfoResponse[parameter] },
					expected: { url: `https://explorer.backend/account?${parameter}=${accountInfoResponse[parameter]}` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchInfo,
				response: accountInfoResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps an unlinked account with no linked or main address',
					config: { params: accountInfoResponse[parameter], response: accountInfoResponse },
					expected: { result: accountInfo }
				},
				{
					description: 'maps a main account linked key to its linked address',
					config: { params: mainAccountInfoResponse[parameter], response: mainAccountInfoResponse },
					expected: { result: mainAccountInfo }
				},
				{
					description: 'maps a remote account linked key to its main address',
					config: { params: remoteAccountInfoResponse[parameter], response: remoteAccountInfoResponse },
					expected: { result: remoteAccountInfo }
				},
				{
					description: 'converts nonzero importance to a percentage',
					config: {
						params: accountInfoResponse[parameter],
						response: { ...accountInfoResponse, importance: 0.0125 }
					},
					expected: { result: { ...accountInfo, importance: 1.25 } }
				},
				{
					description: 'returns null when REST responds with 400',
					config: { params: accountInfoResponse[parameter], error: { response: { data: { status: 400 } } } },
					expected: { result: null }
				},
				{
					description: 'returns null when REST responds with 404',
					config: { params: accountInfoResponse[parameter], error: { response: { data: { status: 404 } } } },
					expected: { result: null }
				}
			];

			runApiResultTests({ functionToTest: fetchInfo, cases: resultCases });
		});
	});

	describe('fetchAccountPage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the first page with the default page size when no parameters are provided',
					config: {},
					expected: { url: firstPageURL }
				},
				{
					description: 'requests the given page when "pageNumber" and "pageSize" are provided',
					config: { params: { pageNumber: 3, pageSize: 25 } },
					expected: { url: `${accountsURL}?limit=25&offset=50` }
				},
				{
					description: 'requests the accounts sorted by height when "isLatest" is provided',
					config: { params: { isLatest: true } },
					expected: { url: `${firstPageURL}&sort_field=height` }
				},
				{
					description: 'requests only the harvesting accounts when "isActiveHarvesting" is provided',
					config: { params: { isActiveHarvesting: true } },
					expected: { url: `${firstPageURL}&is_harvesting=true` }
				},
				{
					description: 'requests the latest harvesting accounts when both filters are enabled',
					config: { params: { isLatest: true, isActiveHarvesting: true } },
					expected: { url: `${firstPageURL}&sort_field=height&is_harvesting=true` }
				},
				{
					description: 'requests the mosaic rich list from the accounts endpoint when "mosaic" is provided',
					config: { params: { mosaic: mosaicId } },
					expected: { url: `${firstPageURL}&mosaic_id=${mosaicId}&sort_field=balance` }
				},
				{
					description: 'keeps the harvesting filter when requesting the mosaic rich list',
					config: { params: { mosaic: mosaicId, isActiveHarvesting: true } },
					expected: { url: `${firstPageURL}&is_harvesting=true&mosaic_id=${mosaicId}&sort_field=balance` }
				},
				{
					description: 'sorts the mosaic rich list by balance when the latest filter is also enabled',
					config: { params: { mosaic: mosaicId, isLatest: true } },
					expected: { url: `${firstPageURL}&sort_field=balance&mosaic_id=${mosaicId}` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchAccountPage,
				response: emptyPageResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps an account and converts fractional importance into a percentage',
					config: { response: accountListResponse },
					expected: {
						result: {
							data: accountList,
							pageNumber: 1
						}
					}
				},
				{
					description: 'returns an empty page with the requested page number when there are no accounts',
					config: {
						params: { pageNumber: 3 },
						response: emptyPageResponse
					},
					expected: {
						result: {
							data: [],
							pageNumber: 3
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchAccountPage, cases: resultCases });

			it('propagates a service unavailable error instead of returning an empty page', async () => {
				// Arrange:
				const error = { response: { status: 503 } };
				jest.spyOn(utils, 'makeRequest').mockRejectedValue(error);

				// Act + Assert:
				await expect(fetchAccountPage()).rejects.toBe(error);
			});
		});
	});
});
