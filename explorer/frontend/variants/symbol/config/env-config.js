// Symbol variant env config. Merged into @/app/config (config/index.js).
// PUBLIC_SYMBOL_HISTORICAL_PRICE_URL and PUBLIC_SYMBOL_MARKET_DATA_URL reach the client at runtime.
export const envConfig = {
	PUBLIC_SYMBOL_HISTORICAL_PRICE_URL: process.env.PUBLIC_SYMBOL_HISTORICAL_PRICE_URL,
	PUBLIC_SYMBOL_MARKET_DATA_URL: process.env.PUBLIC_SYMBOL_MARKET_DATA_URL
};
