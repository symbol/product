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
 * @typedef {object} MarketData
 * @property {number} price - The XYM price in USD.
 * @property {number} priceChange - The 24-hour price change in percent.
 * @property {number} volume - The 24-hour trading volume in USD.
 * @property {number} circulatingSupply - The circulating supply in XYM, as reported by CoinGecko.
 * @property {number} marketCap - The market capitalization in USD, as reported by CoinGecko.
 * @property {number} treasury - Always 0, as in the NEM market data.
 */

export {};
