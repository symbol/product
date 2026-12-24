import { accountHarvestListResponse } from '../../../../__fixtures__/api/symbol/account-harvest-list';
import {
	accountInfoResponse,
	cosignatoryAccountInfoResponse,
	mainAccountInfoResponse,
	multisigAccountInfoResponse,
	remoteAccountInfoResponse
} from '../../../../__fixtures__/api/symbol/account-info';
import { accountListResponse } from '../../../../__fixtures__/api/symbol/account-list';
import { accountHarvestedBlockList } from '../../../../__fixtures__/local/symbol/account-harvested-block-list';
import {
	accountInfo,
	cosignatoryAccountInfo,
	mainAccountInfo,
	multisigAccountInfo,
	remoteAccountInfo
} from '../../../../__fixtures__/local/symbol/account-info';
import { accountList } from '../../../../__fixtures__/local/symbol/account-list';
import { error404Response, runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as utils from '@/app/utils/server';
import {
	fetchAccountHarvestedBlockPage,
	fetchAccountInfo,
	fetchAccountInfoByPublicKey,
	fetchAccountPage
} from '@/app/variants/symbol/api/accounts';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const accountURL = 'https://explorer.backend/account';
const accountHarvestsURL = 'https://explorer.backend/account/harvests';
const accountsURL = 'https://explorer.backend/accounts';
const firstPageURL = `${accountsURL}?limit=10&offset=0`;
const emptyPageResponse = [];
const mosaicId = '3B1EE79644348F2A';
const harvesterAddress = 'TBQLP7SU7WMUK3XYMIJZPWIT2HJ3PTVJPWFJNJQ';

// Tests

describe('variants/symbol/api/accounts', () => {
	describe('fetchAccountPage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the first page with the default page size',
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
					description: 'requests the harvesting accounts sorted by height when "isLatest" and "isActiveHarvesting" are provided',
					config: { params: { isLatest: true, isActiveHarvesting: true } },
					expected: { url: `${firstPageURL}&sort_field=height&is_harvesting=true` }
				},
				{
					description: 'requests the mosaic rich list when "mosaic" is provided',
					config: { params: { mosaic: mosaicId } },
					expected: { url: `${firstPageURL}&mosaic_id=${mosaicId}&sort_field=balance` }
				},
				{
					description: 'requests the harvesting mosaic rich list when "mosaic" and "isActiveHarvesting" are provided',
					config: { params: { mosaic: mosaicId, isActiveHarvesting: true } },
					expected: { url: `${firstPageURL}&is_harvesting=true&mosaic_id=${mosaicId}&sort_field=balance` }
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
					description: 'maps the accounts',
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

	describe('fetchAccountInfo', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the account by address',
					config: { params: accountInfoResponse.address },
					expected: { url: `${accountURL}?address=${accountInfoResponse.address}` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchAccountInfo,
				response: accountInfoResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps a cosignatory account',
					config: { response: cosignatoryAccountInfoResponse },
					expected: { result: cosignatoryAccountInfo }
				},
				{
					description: 'maps a multisig account',
					config: { response: multisigAccountInfoResponse },
					expected: { result: multisigAccountInfo }
				},
				{
					description: 'maps a main account linked key',
					config: { response: mainAccountInfoResponse },
					expected: { result: mainAccountInfo }
				},
				{
					description: 'maps a remote account linked key',
					config: { response: remoteAccountInfoResponse },
					expected: { result: remoteAccountInfo }
				},
				{
					description: 'returns null when the account does not exist',
					config: { error: error404Response },
					expected: { result: null }
				}
			];

			runApiResultTests({ functionToTest: fetchAccountInfo, cases: resultCases });
		});
	});

	describe('fetchAccountInfoByPublicKey', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the account by public key',
					config: { params: accountInfoResponse.publicKey },
					expected: { url: `${accountURL}?publicKey=${accountInfoResponse.publicKey}` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchAccountInfoByPublicKey,
				response: accountInfoResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the account',
					config: { response: accountInfoResponse },
					expected: { result: accountInfo }
				},
				{
					description: 'returns null when the account does not exist',
					config: { error: error404Response },
					expected: { result: null }
				}
			];

			runApiResultTests({ functionToTest: fetchAccountInfoByPublicKey, cases: resultCases });
		});
	});

	describe('fetchAccountHarvestedBlockPage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the account harvests by address',
					config: { params: { address: harvesterAddress } },
					expected: { url: `${accountHarvestsURL}?limit=10&offset=0&address=${harvesterAddress}` }
				},
				{
					description: 'requests the given page when "pageNumber" and "pageSize" are provided',
					config: { params: { address: harvesterAddress, pageNumber: 3, pageSize: 25 } },
					expected: { url: `${accountHarvestsURL}?limit=25&offset=50&address=${harvesterAddress}` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchAccountHarvestedBlockPage,
				response: emptyPageResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the harvested blocks',
					config: { params: { address: harvesterAddress }, response: accountHarvestListResponse },
					expected: {
						result: {
							data: accountHarvestedBlockList,
							pageNumber: 1
						}
					}
				},
				{
					description: 'returns an empty page when there are no harvested blocks',
					config: { params: { address: harvesterAddress }, response: emptyPageResponse },
					expected: {
						result: {
							data: [],
							pageNumber: 1
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchAccountHarvestedBlockPage, cases: resultCases });

			it('propagates a bad request error', async () => {
				// Arrange:
				const error = { response: { status: 400 } };
				jest.spyOn(utils, 'makeRequest').mockRejectedValue(error);

				// Act + Assert:
				await expect(fetchAccountHarvestedBlockPage({ address: harvesterAddress })).rejects.toBe(error);
			});
		});
	});
});
