// CoinGecko responses captured on 2026-12-14. The historical request was for 13-12-2026.
// Each market_data object retains only usd, eur, jpy and uah from the 62 currencies in the response.
export const marketDataResponse = [
	{
		id: 'symbol',
		symbol: 'xym',
		name: 'Symbol',
		image: 'https://coin-images.coingecko.com/coins/images/14411/large/xym.png?1696514103',
		current_price: 0.00214416,
		market_cap: 0.0,
		market_cap_rank: null,
		fully_diluted_valuation: 19297437,
		total_volume: 6405.81,
		high_24h: 0.00220295,
		low_24h: 0.00213199,
		price_change_24h: -4.5573581324717e-05,
		price_change_percentage_24h: -2.08124,
		market_cap_change_24h: null,
		market_cap_change_percentage_24h: null,
		circulating_supply: 0.0,
		total_supply: 8999999999.0,
		max_supply: 8999999999.0,
		ath: 0.726222,
		ath_change_percentage: -99.70475,
		ath_date: '2021-03-24T03:04:28.000Z',
		atl: 0.00187737,
		atl_change_percentage: 14.21073,
		atl_date: '2026-12-05T17:25:00.000Z',
		roi: null,
		last_updated: '2026-12-14T03:01:53.000Z'
	}
];

export const priceByDateResponse = {
	id: 'symbol',
	symbol: 'xym',
	name: 'Symbol',
	market_data: {
		current_price: {
			usd: 0.002215229872838333,
			eur: 0.0020545636806211143,
			jpy: 0.3575048730280143,
			uah: 0.10053682990578683
		},
		market_cap: {
			usd: 0,
			eur: 0,
			jpy: 0,
			uah: 0
		},
		total_volume: {
			usd: 6729.341417917773,
			eur: 6241.275743559032,
			jpy: 1086014.7647306598,
			uah: 305406.9746018362
		}
	}
};
