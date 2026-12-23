import config from '@/app/config';
import {
	createApiUrl,
	createCursorURL,
	createSearchCriteria,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

/** @typedef {import('../types/Block').BlockInfo} BlockInfo */
/** @typedef {import('../types/Block').BlockListItem} BlockListItem */
/** @typedef {import('../types/Block').ChainStatus} ChainStatus */
/** @typedef {import('../types/Block').Page} Page */

/**
 * Fetches the block page. Cursor - "fromHeight".
 * @param {object} [searchParams] - search parameters.
 * @returns {Promise<Page>} block page.
 */
export const fetchBlockPage = async searchParams => {
	const searchCriteria = createSearchCriteria(searchParams);
	const url = createCursorURL(createApiUrl('blocks'), searchCriteria);
	const blocks = await makeRequest(url);

	return createBlockPage(blocks);
};

/**
 * Fetches the chain height from Nodewatch.
 * @returns {Promise<number>} the chain height.
 */
export const fetchChainHight = async () => {
	const { height } = await fetchChainStatus();

	return height;
};

/**
 * Fetches the chain status from Nodewatch.
 * @returns {Promise<ChainStatus>} the chain status.
 */
export const fetchChainStatus = async () => {
	const { height, finalizedHeight } = await makeRequest(`${config.PUBLIC_NODEWATCH_URL}/api/symbol/height`);

	return { height: Number(height), finalizedHeight: Number(finalizedHeight) };
};

/**
 * Fetches the block info.
 * @param {number|string} height - requested block height.
 * @returns {Promise<BlockInfo|null>} the block info, null when the block is not found.
 */
export const fetchBlockInfo = createTryFetchInfoFunction(async height => {
	const block = await makeRequest(createApiUrl(`block/${height}`));

	return blockInfoFromDTO(block);
});

/**
 * Creates the block page with the params for the next page.
 * @param {Array} blocks - block list DTO from the response.
 * @returns {Page} block page.
 */
const createBlockPage = blocks => {
	const firstBlockHeight = 1;
	const lastBlock = blocks[blocks.length - 1];
	const hasNextPage = !!lastBlock && lastBlock.height > firstBlockHeight;
	const nextPageParams = hasNextPage ? { fromHeight: lastBlock.height - 1 } : null;

	return {
		data: blocks.map(blockListItemFromDTO),
		nextPageParams
	};
};

/**
 * Maps the block list item from the DTO.
 * @param {object} data - raw data from response.
 * @returns {BlockListItem} mapped block list item.
 */
const blockListItemFromDTO = data => ({
	height: data.height,
	timestamp: data.timestamp,
	hash: data.hash,
	harvester: data.harvester,
	difficulty: ((data.difficulty / Math.pow(10, 14)) * 100).toFixed(2),
	totalFee: data.totalFees,
	transactionCount: data.totalTransactions,
	statementCount: data.statementCount,
	blockReward: data.blockReward ?? 0
});

/**
 * Maps the block info from the DTO.
 * @param {object} data - raw data from response.
 * @returns {BlockInfo} mapped block info.
 */
const blockInfoFromDTO = data => ({
	...blockListItemFromDTO(data),
	signature: data.signature,
	size: data.size
});
