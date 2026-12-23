/**
 * @typedef {object} BlockPageParams
 * @property {number} fromHeight - The height the next page starts from.
 */

/**
 * @typedef {object} Page
 * @property {BlockListItem[]} data - The block list items on the page.
 * @property {BlockPageParams|null} nextPageParams - The parameters for the next page, or null for the last page.
 */

/**
 * @typedef {object} ChainStatus
 * @property {number} height - The current chain height.
 * @property {number} finalizedHeight - The latest finalized block height.
 */

/**
 * @typedef {object} BlockListItem
 * @property {number} height - The block height.
 * @property {string} timestamp - The block time.
 * @property {string} hash - The block hash.
 * @property {string} harvester - The block harvester address.
 * @property {string} difficulty - The block difficulty in percent.
 * @property {number} totalFee - The total fee for transactions in the block.
 * @property {number} transactionCount - The number of transactions in the block.
 * @property {number} statementCount - The number of statements in the block.
 * @property {number} blockReward - The harvesting reward.
 */

/**
 * @typedef {object} BlockInfoFields
 * @property {string} signature - The block signature.
 * @property {number} size - The block size in bytes.
 */

/** @typedef {BlockListItem & BlockInfoFields} BlockInfo */

export {};
