/**
 * @typedef {object} BlockListItem
 * @property {number} height - The block height.
 * @property {string} timestamp - The block time.
 * @property {string} hash - The block hash.
 * @property {string} harvester - The block harvester address.
 * @property {string} difficulty - The block difficulty in percent.
 * @property {number} totalFee - The total fee for transactions in the block.
 * @property {number} transactionCount - The number of transactions in the block.
 */

/**
 * @typedef {object} BlockInfo
 * @property {number} height - The block height.
 * @property {string} timestamp - The block time.
 * @property {string} hash - The block hash.
 * @property {string} signature - The block signature.
 * @property {string} harvester - The block harvester address.
 * @property {number} size - The block size in bytes.
 * @property {string} difficulty - The block difficulty in percent.
 * @property {number} totalFee - The total fee for transactions in the block.
 * @property {number} transactionCount - The number of transactions in the block.
 */

/**
 * @typedef {object} ChainStatus
 * @property {number} height - The current chain height.
 * @property {number|null} finalizedHeight - The latest finalized block height, null when the chain has no finalization.
 */

export {};
