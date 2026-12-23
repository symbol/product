import { BLOCK_STATUS } from '@/app/constants';

/** @typedef {import('@/app/types/Block').ChainStatus} ChainStatus */

/**
 * Resolves a block's finality status. A Symbol block is finalized once its height is at or below the
 * network's finalized height.
 * @param {object} block - The block to evaluate.
 * @param {ChainStatus} [chainStatus] - The current chain status.
 * @returns {string} The block status token (see BLOCK_STATUS).
 */
export const getBlockStatus = (block, chainStatus) => {
	const finalizedHeight = chainStatus?.finalizedHeight || 0;
	const isFinalized = finalizedHeight > 0 && block.height <= finalizedHeight;

	return isFinalized ? BLOCK_STATUS.FINALIZED : BLOCK_STATUS.CREATED;
};
