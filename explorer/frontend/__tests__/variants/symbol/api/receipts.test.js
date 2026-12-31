import {
	blockReceiptListResponse,
	harvestFeeReceiptListItemResponse
} from '../../../../__fixtures__/api/symbol/block-receipt-list';
import { blockReceiptList } from '../../../../__fixtures__/local/symbol/block-receipt-list';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import { fetchBlockReceiptPage } from '@/app/variants/symbol/api/receipts';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const blockHeight = harvestFeeReceiptListItemResponse.height;
const blockReceiptsURL = `https://explorer.backend/block/${blockHeight}/receipts`;
const emptyPageResponse = [];

// Tests

describe('variants/symbol/api/receipts', () => {
	describe('fetchBlockReceiptPage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the first page with the default page size by block height',
					config: {
						params: { height: blockHeight }
					},
					expected: { url: `${blockReceiptsURL}?limit=10&offset=0` }
				},
				{
					description: 'requests the given page when "pageNumber" and "pageSize" are provided',
					config: {
						params: {
							height: blockHeight,
							pageNumber: 2,
							pageSize: 123
						}
					},
					expected: { url: `${blockReceiptsURL}?limit=123&offset=123` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchBlockReceiptPage,
				response: emptyPageResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the receipts',
					config: {
						params: { height: blockHeight },
						response: blockReceiptListResponse
					},
					expected: {
						result: {
							data: blockReceiptList,
							pageNumber: 1
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchBlockReceiptPage, cases: resultCases });
		});
	});
});
