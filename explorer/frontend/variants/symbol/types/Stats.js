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
 * @typedef {object} NodeStatistics
 * @property {number} total - The number of nodes in the explorer's node list.
 * @property {null} supernodes - Always null: the Symbol variant has no supernode count source.
 */

export {};
