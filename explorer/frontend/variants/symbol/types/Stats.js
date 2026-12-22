/**
 * @typedef {object} BlockStatistics
 * @property {Array<Array<number>>} blockTimeChart - The [height, seconds] pairs of the time between adjacent blocks,
 * in ascending height order.
 * @property {Array<Array<number>>} blockFeeChart - The [height, fee] pairs of the block total fees in native mosaic units,
 * in ascending height order.
 * @property {Array<Array<(number|string)>>} blockDifficultyChart - The [height, difficulty] pairs,
 * with the difficulty as a two-decimal percent string, in ascending height order.
 * @property {number|null} blockTime - The average block generation time in seconds, null when only the first block exists.
 * @property {number} blockFee - The average block fee in native mosaic units.
 * @property {string} blockDifficulty - The latest block difficulty as a two-decimal percent string.
 */

/**
 * @typedef {Array<Array<(string|number)>>} TransactionChart
 * The [date or height, top-level transaction count] pairs in ascending order.
 * Daily dates are YYYY-MM-DD. Monthly dates are the first of the month.
 */

/**
 * @typedef {object} TransactionStatistics
 * @property {number} averagePerBlock - The average number of top-level transactions over the latest 240 blocks, formatted for display.
 * @property {number} total - The total number of transactions, including embedded transactions.
 * @property {number} last30Days - The number of transactions in the last 30 days, including embedded transactions.
 * @property {number} last24Hours - The number of transactions in the last 24 hours, including embedded transactions.
 */

/**
 * @typedef {object} NodeStatistics
 * @property {number} total - The number of nodes in the explorer's node list.
 * @property {null} supernodes - Always null: the Symbol variant has no supernode count source.
 */

export {};
