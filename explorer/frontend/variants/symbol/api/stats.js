// Symbol variant — stats API. Block statistics come from Explorer REST and market data from CoinGecko; the rest are static stubs.
import { stubAccountStats, stubNodes, stubTransactionChart, stubTransactionStats } from './fixtures';
import { stubValue } from './stub';
import config from '@/app/config';
import { createApiUrl, makeRequest } from '@/app/utils/server';

/** @typedef {import('../types/Stats').BlockStatistics} BlockStatistics */
/** @typedef {import('../types/Stats').MarketData} MarketData */

export const fetchAccountStats = stubValue(stubAccountStats);
export const fetchTransactionChart = stubValue(stubTransactionChart);
export const fetchTransactionStats = stubValue(stubTransactionStats);

/**
 * Fetches the block statistics.
 * @returns {Promise<BlockStatistics>} The block statistics.
 */
export const fetchBlockStats = async () => {
	const blockStatisticsDTO = await makeRequest(createApiUrl('block/statistics'));

	return blockStatisticsFromDTO(blockStatisticsDTO);
};

export const fetchNodeStats = () => Promise.resolve({ total: stubNodes.length, supernodes: 2 });

/**
 * Fetches the current XYM market data from CoinGecko.
 * @returns {Promise<MarketData>} The market data.
 */
export const fetchMarketData = async () => {
	const response = await makeRequest(config.PUBLIC_SYMBOL_MARKET_DATA_URL);

	return marketDataFromDTO(response[0]);
};

/**
 * Fetches the daily XYM price from CoinGecko.
 * @param {string|number} timestamp - The time whose local calendar date selects the daily price.
 * @param {string} currency - The fiat currency ticker, in any case.
 * @returns {Promise<number|null>} The price in that currency, or null when unavailable or zero.
 */
export const fetchPriceByDate = async (timestamp, currency) => {
	const date = new Date(timestamp);
	const yyyy = date.getFullYear();
	let mm = date.getMonth() + 1;
	let dd = date.getDate();

	if (dd < 10)
		dd = '0' + dd;
	if (mm < 10)
		mm = '0' + mm;

	const formattedDate = dd + '-' + mm + '-' + yyyy;
	const response = await makeRequest(`${config.PUBLIC_SYMBOL_HISTORICAL_PRICE_URL}?date=${formattedDate}`);

	return response?.market_data?.current_price[currency.toLowerCase()] || null;
};

/**
 * Maps the block statistics from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {BlockStatistics} The mapped block statistics.
 */
const blockStatisticsFromDTO = data => ({
	blockTimeChart: data.blockTimeChart,
	blockFeeChart: data.blockFeeChart,
	blockDifficultyChart: data.blockDifficultyChart,
	blockTime: data.blockTime,
	blockFee: data.blockFee,
	blockDifficulty: data.blockDifficulty
});

/**
 * Maps the market data from the CoinGecko DTO.
 * @param {object} data - Raw data from the response.
 * @returns {MarketData} The mapped market data.
 */
const marketDataFromDTO = data => ({
	price: data.current_price,
	priceChange: data.price_change_percentage_24h,
	volume: data.total_volume,
	circulatingSupply: data.circulating_supply,
	marketCap: data.market_cap,
	treasury: 0
});
