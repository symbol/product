import { formatBlockDifficulty } from '@/app/utils/common';
import {
	createApiUrl,
	createPage,
	createSearchCriteria,
	createSearchURL,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

/** @typedef {import('@/app/types/Block').BlockInfo} BlockInfo */
/** @typedef {import('@/app/types/Block').BlockListItem} BlockListItem */
/** @typedef {import('@/app/types/Block').ChainStatus} ChainStatus */
/**
 * @template T
 * @typedef {import('@/app/types/Page').Page<T>} Page
 */

/**
 * Fetches the block page.
 * @param {object} [searchParams] - Search parameters.
 * @returns {Promise<Page<BlockListItem>>} The page of blocks.
 */
export const fetchBlockPage = async searchParams => {
	const searchCriteria = createSearchCriteria(searchParams);
	const url = createSearchURL(createApiUrl('blocks'), searchCriteria);
	const blockDTOs = await makeRequest(url);

	return createPage(blockDTOs, searchCriteria.pageNumber, blockListItemFromDTO);
};

/**
 * Fetches the chain height.
 * @returns {Promise<number>} The chain height.
 */
export const fetchChainHight = async () => {
	const blockPage = await fetchBlockPage({ pageSize: 1 });

	return blockPage.data[0].height;
};

/**
 * Fetches the chain status.
 * @returns {Promise<ChainStatus>} The chain status.
 */
export const fetchChainStatus = async () => {
	const height = await fetchChainHight();

	return { height, finalizedHeight: null };
};

/**
 * Fetches block info by height.
 * @param {number|string} height - Requested block height.
 * @returns {Promise<BlockInfo|null>} The block info, null when the block is not found.
 */
export const fetchBlockInfo = createTryFetchInfoFunction(async height => {
	const blockDTO = await makeRequest(createApiUrl(`block/${height}`));

	return blockInfoFromDTO(blockDTO);
});

/**
 * Converts a block DTO to a block list item.
 * @param {object} blockDTO - The block DTO to convert.
 * @returns {BlockListItem} The block list item.
 */
const blockListItemFromDTO = blockDTO => ({
	height: blockDTO.height,
	timestamp: blockDTO.timestamp,
	hash: blockDTO.hash,
	harvester: blockDTO.beneficiary,
	difficulty: formatBlockDifficulty(blockDTO.difficulty),
	totalFee: blockDTO.totalFees,
	transactionCount: blockDTO.totalTransactions
});

/**
 * Converts a block DTO to a block info object.
 * @param {object} blockDTO - The block DTO to convert.
 * @returns {BlockInfo} The block info object.
 */
const blockInfoFromDTO = blockDTO => ({
	height: blockDTO.height,
	timestamp: blockDTO.timestamp,
	hash: blockDTO.hash,
	signature: blockDTO.signature,
	harvester: blockDTO.beneficiary,
	size: blockDTO.size,
	difficulty: formatBlockDifficulty(blockDTO.difficulty),
	totalFee: blockDTO.totalFees,
	transactionCount: blockDTO.totalTransactions
});
