import {
	blockWithTransactionsResponse,
	firstBlockResponse,
	previousBlockResponse
} from '../../../../__fixtures__/api/symbol/block-info';
import { blockListResponse, firstBlockListItemResponse } from '../../../../__fixtures__/api/symbol/block-list';
import { chainStatusResponse } from '../../../../__fixtures__/api/symbol/chain-status';
import { blockWithTransactions, firstBlock } from '../../../../__fixtures__/local/symbol/block-info';
import { blockList, blockWithTransactionsListItem, firstBlockListItem } from '../../../../__fixtures__/local/symbol/block-list';
import { chainStatus } from '../../../../__fixtures__/local/symbol/chain-status';
import { error404Response, runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import { fetchBlockInfo, fetchBlockPage, fetchChainHight, fetchChainStatus } from '@/app/variants/symbol/api/blocks';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const blocksURL = 'https://explorer.backend/blocks';
const blockURL = 'https://explorer.backend/block';
const nodewatchHeightURL = 'https://node.list/api/symbol/height';
const emptyPageResponse = [];
const nextPageFromHeight = blockWithTransactionsListItem.height - 1;
const firstBlockListResponse = [firstBlockListItemResponse];
const firstBlockList = [firstBlockListItem];

// Tests

describe('variants/symbol/api/blocks', () => {
	describe('fetchBlockPage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the first page with the default page size',
					config: { params: {} },
					expected: { url: `${blocksURL}?limit=10` }
				},
				{
					description: 'requests the given page when "fromHeight" and "pageSize" are provided',
					config: {
						params: {
							fromHeight: 100,
							pageSize: 123
						}
					},
					expected: { url: `${blocksURL}?limit=123&fromHeight=100` }
				}
			];

			runApiRequestTests({
				functionToTest: fetchBlockPage,
				response: emptyPageResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the blocks with the next page params',
					config: { response: blockListResponse },
					expected: {
						result: {
							data: blockList,
							nextPageParams: { fromHeight: nextPageFromHeight }
						}
					}
				},
				{
					description: 'maps the first block without the next page params',
					config: { response: firstBlockListResponse },
					expected: {
						result: {
							data: firstBlockList,
							nextPageParams: null
						}
					}
				},
				{
					description: 'returns an empty page when there are no blocks',
					config: { response: emptyPageResponse },
					expected: {
						result: {
							data: [],
							nextPageParams: null
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchBlockPage, cases: resultCases });
		});
	});

	describe('fetchChainHight', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the chain height',
					config: {},
					expected: { url: nodewatchHeightURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchChainHight,
				response: chainStatusResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'returns the chain height',
					config: { response: chainStatusResponse },
					expected: { result: chainStatus.height }
				}
			];

			runApiResultTests({ functionToTest: fetchChainHight, cases: resultCases });
		});
	});

	describe('fetchChainStatus', () => {
		describe('result', () => {
			const resultCases = [
				{
					description: 'returns the chain height with the finalized height',
					config: { response: chainStatusResponse },
					expected: { result: chainStatus }
				}
			];

			runApiResultTests({ functionToTest: fetchChainStatus, cases: resultCases });
		});
	});

	describe('fetchBlockInfo', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the block and the previous block by height',
					config: { params: blockWithTransactionsResponse.height },
					expected: {
						urls: [
							`${blockURL}/${blockWithTransactionsResponse.height}`,
							`${blockURL}/${previousBlockResponse.height}`
						]
					}
				},
				{
					description: 'requests only the first block by height',
					config: { params: firstBlockResponse.height },
					expected: {
						urls: [`${blockURL}/${firstBlockResponse.height}`]
					}
				}
			];

			runApiRequestTests({
				functionToTest: fetchBlockInfo,
				response: blockWithTransactionsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps a block with changed and unchanged state hashes',
					config: {
						params: blockWithTransactionsResponse.height,
						responses: [
							blockWithTransactionsResponse,
							previousBlockResponse
						]
					},
					expected: { result: blockWithTransactions }
				},
				{
					description: 'maps the first block with every state hash changed',
					config: {
						params: firstBlockResponse.height,
						response: firstBlockResponse
					},
					expected: { result: firstBlock }
				},
				{
					description: 'returns null when the block does not exist',
					config: { error: error404Response },
					expected: { result: null }
				}
			];

			runApiResultTests({ functionToTest: fetchBlockInfo, cases: resultCases });
		});
	});
});
