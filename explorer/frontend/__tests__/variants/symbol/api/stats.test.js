import { blockStatisticsResponse } from '../../../../__fixtures__/api/symbol/block-statistics';
import { marketDataResponse, priceByDateResponse } from '../../../../__fixtures__/api/symbol/market-data';
import { blockStatistics } from '../../../../__fixtures__/local/symbol/block-statistics';
import { marketData } from '../../../../__fixtures__/local/symbol/market-data';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as serverUtils from '@/app/utils/server';
import { fetchBlockStats, fetchMarketData, fetchPriceByDate } from '@/app/variants/symbol/api/stats';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const blockStatisticsURL = 'https://explorer.backend/block/statistics';
const marketDataURL = 'https://symbol.market.data';
const historicalPriceURL = 'https://symbol.historical.price';

// Tests

describe('variants/symbol/api/stats', () => {
	describe('fetchBlockStats', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the block statistics',
					config: {},
					expected: { url: blockStatisticsURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchBlockStats,
				response: blockStatisticsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the block statistics',
					config: { response: blockStatisticsResponse },
					expected: { result: blockStatistics }
				}
			];

			runApiResultTests({ functionToTest: fetchBlockStats, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchBlockStats();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});

	describe('fetchMarketData', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the market data',
					config: {},
					expected: { url: marketDataURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchMarketData,
				response: marketDataResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the market data',
					config: { response: marketDataResponse },
					expected: { result: marketData }
				},
				{
					description: 'maps a reported supply and market cap',
					config: { response: [{ ...marketDataResponse[0], circulating_supply: 5842928625.0, market_cap: 12528000 }] },
					expected: { result: { ...marketData, circulatingSupply: 5842928625, marketCap: 12528000 } }
				}
			];

			runApiResultTests({ functionToTest: fetchMarketData, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchMarketData();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});

	describe('fetchPriceByDate', () => {
		it('requests the price for the local calendar date', async () => {
			// Arrange:
			const spy = jest.spyOn(serverUtils, 'makeRequest').mockResolvedValue(priceByDateResponse);

			// Act:
			const result = await fetchPriceByDate('2026-12-13 20:56:08', 'USD');

			// Assert:
			expect(spy).toHaveBeenCalledTimes(1);
			expect(spy).toHaveBeenCalledWith(`${historicalPriceURL}?date=13-12-2026`);
			expect(result).toBe(0.002215229872838333);
		});

		it('pads a single-digit day and month', async () => {
			// Arrange:
			const spy = jest.spyOn(serverUtils, 'makeRequest').mockResolvedValue(priceByDateResponse);

			// Act:
			const result = await fetchPriceByDate('2026-01-05 10:00:00', 'JPY');

			// Assert:
			expect(spy).toHaveBeenCalledTimes(1);
			expect(spy).toHaveBeenCalledWith(`${historicalPriceURL}?date=05-01-2026`);
			expect(result).toBe(0.3575048730280143);
		});

		it('returns null when the currency is not supported', async () => {
			// Arrange:
			jest.spyOn(serverUtils, 'makeRequest').mockResolvedValue(priceByDateResponse);

			// Act:
			const result = await fetchPriceByDate('2026-12-13 20:56:08', 'UNKNOWN_FIAT_TICKER');

			// Assert:
			expect(result).toBeNull();
		});

		it('returns null when the price is zero', async () => {
			// Arrange:
			jest.spyOn(serverUtils, 'makeRequest').mockResolvedValue({
				...priceByDateResponse,
				market_data: { ...priceByDateResponse.market_data, current_price: { usd: 0 } }
			});

			// Act:
			const result = await fetchPriceByDate('2026-12-13 20:56:08', 'USD');

			// Assert:
			expect(result).toBeNull();
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchPriceByDate('2026-12-13 20:56:08', 'USD');

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});
});
