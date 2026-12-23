import config from '@/app/config';
import { formatBlockDifficulty } from '@/app/utils/common';
import {
	createApiUrl,
	createCursorURL,
	createSearchCriteria,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

/** @typedef {import('../types/Block').BlockPageParams} BlockPageParams */
/** @typedef {import('@/app/types/Block').ChainStatus} ChainStatus */
/** @typedef {import('../types/Block').SymbolBlockInfo} SymbolBlockInfo */
/** @typedef {import('../types/Block').SymbolBlockListItem} SymbolBlockListItem */
/**
 * @template T
 * @template P
 * @typedef {import('@/app/types/Page').CursorPage<T, P>} CursorPage
 */

const FIRST_BLOCK_HEIGHT = 1;

const stateHashNames = [
	'accountState',
	'namespace',
	'mosaic',
	'multisig',
	'hashLockInfo',
	'secretLockInfo',
	'accountRestriction',
	'mosaicRestriction',
	'metadata'
];

/**
 * Fetches the block page.
 * @param {object} [searchParams] - Search parameters.
 * @returns {Promise<CursorPage<SymbolBlockListItem, BlockPageParams>>} The page of blocks.
 */
export const fetchBlockPage = async searchParams => {
	const searchCriteria = createSearchCriteria(searchParams);
	const url = createCursorURL(createApiUrl('blocks'), searchCriteria);
	const blockDTOs = await makeRequest(url);
	const lastBlockDTO = blockDTOs[blockDTOs.length - 1];
	const hasNextPage = !!lastBlockDTO && lastBlockDTO.height > FIRST_BLOCK_HEIGHT;
	const nextPageParams = hasNextPage ? { fromHeight: lastBlockDTO.height - 1 } : null;

	return {
		data: blockDTOs.map(blockListItemFromDTO),
		nextPageParams
	};
};

/**
 * Fetches the chain height.
 * @returns {Promise<number>} The chain height.
 */
export const fetchChainHight = async () => {
	const { height } = await fetchChainStatus();

	return height;
};

/**
 * Fetches the chain status.
 * @returns {Promise<ChainStatus>} The chain status.
 */
export const fetchChainStatus = async () => {
	const chainStatusDTO = await makeRequest(`${config.PUBLIC_NODEWATCH_URL}/api/symbol/height`);

	return {
		height: Number(chainStatusDTO.height),
		finalizedHeight: Number(chainStatusDTO.finalizedHeight)
	};
};

/**
 * Fetches block info by height.
 * @param {number|string} height - Requested block height.
 * @returns {Promise<SymbolBlockInfo|null>} The block info, null when the block is not found.
 */
export const fetchBlockInfo = createTryFetchInfoFunction(async height => {
	const previousHeight = Number(height) - 1;
	const [blockDTO, previousBlockDTO] = await Promise.all([
		makeRequest(createApiUrl(`block/${height}`)),
		previousHeight >= FIRST_BLOCK_HEIGHT ? makeRequest(createApiUrl(`block/${previousHeight}`)) : null
	]);

	return blockInfoFromDTO(blockDTO, previousBlockDTO);
});

/**
 * Converts a block DTO to a block list item.
 * @param {object} blockDTO - The block DTO to convert.
 * @returns {SymbolBlockListItem} The block list item.
 */
const blockListItemFromDTO = blockDTO => ({
	height: blockDTO.height,
	timestamp: blockDTO.timestamp,
	hash: blockDTO.hash,
	harvester: blockDTO.harvester,
	difficulty: formatBlockDifficulty(blockDTO.difficulty),
	totalFee: blockDTO.totalFees,
	transactionCount: blockDTO.totalTransactions,
	statementCount: blockDTO.statementCount,
	blockReward: blockDTO.blockReward ?? 0
});

/**
 * Converts a block DTO to a block info object.
 * @param {object} blockDTO - The block DTO to convert.
 * @param {object|null} previousBlockDTO - The previous block DTO, null when there is no previous block.
 * @returns {SymbolBlockInfo} The block info object.
 */
const blockInfoFromDTO = (blockDTO, previousBlockDTO) => ({
	height: blockDTO.height,
	timestamp: blockDTO.timestamp,
	hash: blockDTO.hash,
	signature: blockDTO.signature,
	harvester: blockDTO.harvester,
	size: blockDTO.size,
	difficulty: formatBlockDifficulty(blockDTO.difficulty),
	totalFee: blockDTO.totalFees,
	transactionCount: blockDTO.totalTransactions,
	transactionsHash: blockDTO.transactionsHash,
	receiptsHash: blockDTO.receiptsHash,
	stateHash: blockDTO.stateHash,
	stateHashes: blockDTO.stateHashSubCacheMerkleRoots.map((hash, index) => ({
		name: stateHashNames[index],
		hash,
		isChanged: hash !== previousBlockDTO?.stateHashSubCacheMerkleRoots[index]
	}))
});
