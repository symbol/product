import { accountStatisticsResponse } from '../../../../__fixtures__/api/symbol/account-statistics';
import { blockStatisticsResponse } from '../../../../__fixtures__/api/symbol/block-statistics';
import { marketDataResponse, priceByDateResponse } from '../../../../__fixtures__/api/symbol/market-data';
import { nodeStatisticsResponse } from '../../../../__fixtures__/api/symbol/node-statistics';
import {
	blockTransactionChartResponse,
	dailyTransactionChartResponse,
	monthlyTransactionChartResponse,
	transactionStatisticsResponse
} from '../../../../__fixtures__/api/symbol/transaction-statistics';
import { blockStatistics } from '../../../../__fixtures__/local/symbol/block-statistics';
import { marketData } from '../../../../__fixtures__/local/symbol/market-data';
import { nodeStatistics } from '../../../../__fixtures__/local/symbol/node-statistics';
import {
	blockTransactionChart,
	dailyTransactionChart,
	monthlyTransactionChart,
	transactionStatistics
} from '../../../../__fixtures__/local/symbol/transaction-statistics';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import * as serverUtils from '@/app/utils/server';
import {
	fetchAccountStats,
	fetchBlockStats,
	fetchMarketData,
	fetchNodeStats,
	fetchPriceByDate,
	fetchTransactionChart,
	fetchTransactionStats
} from '@/app/variants/symbol/api/stats';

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
const dailyTransactionChartURL = 'https://explorer.backend/transaction/statistics/range'
	+ '?startDate=2026-09-11&endDate=2026-12-10&periodType=day';
const monthlyTransactionChartURL = 'https://explorer.backend/transaction/statistics/range'
	+ '?startDate=2022-12-10&endDate=2026-12-10&periodType=month';
const blockTransactionChartURL = 'https://explorer.backend/blocks?limit=240';
const transactionStatisticsURL = 'https://explorer.backend/transaction/statistics';
const nodeStatisticsURL = 'https://explorer.backend/node/statistics';

// Tests

describe('variants/symbol/api/stats', () => {
	describe('fetchAccountStats', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests account statistics',
					config: {},
					expected: { url: 'https://explorer.backend/account/statistics' }
				}
			];

			runApiRequestTests({
				functionToTest: fetchAccountStats,
				response: accountStatisticsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'formats the importance label while preserving server harvesting and chart data',
					config: { response: accountStatisticsResponse },
					expected: {
						result: {
							total: 321308,
							harvesting: 13,
							eligibleForHarvesting: 631,
							top10AccountsImportance: 94.95,
							harvestingAccountsPercentage: 0.31,
							importanceBreakdown: [
								[94.95226994005633, 'TA2FRULNSAM4LRIT5UIX56VGDJP5OZ56Y4F6FPQ'],
								[5.047730059943678, 'Rest']
							],
							harvestingAccountsChart: [
								[0.31, 'Harvesting'],
								[99.69, 'Not harvesting']
							]
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchAccountStats, cases: resultCases });
		});

		it('propagates a service unavailable error instead of returning stub statistics', async () => {
			// Arrange:
			const error = { response: { status: 503 } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act + Assert:
			await expect(fetchAccountStats()).rejects.toBe(error);
		});
	});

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

	describe('fetchTransactionChart', () => {
		beforeAll(() => {
			jest.useFakeTimers('modern');
			jest.setSystemTime(new Date('2026-12-10T10:20:30Z'));
		});

		afterAll(() => {
			jest.useRealTimers();
		});

		describe('request', () => {
			runApiRequestTests({
				functionToTest: fetchTransactionChart,
				response: dailyTransactionChartResponse,
				cases: [{
					description: 'requests the daily range for the last 90 days',
					config: { params: { isPerDay: true } },
					expected: { url: dailyTransactionChartURL }
				}]
			});

			runApiRequestTests({
				functionToTest: fetchTransactionChart,
				response: monthlyTransactionChartResponse,
				cases: [{
					description: 'requests the monthly range for the last 48 months',
					config: { params: { isPerMonth: true } },
					expected: { url: monthlyTransactionChartURL }
				}]
			});

			runApiRequestTests({
				functionToTest: fetchTransactionChart,
				response: blockTransactionChartResponse,
				cases: [{
					description: 'requests the latest 240 blocks',
					config: { params: {} },
					expected: { url: blockTransactionChartURL }
				}]
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the daily chart',
					config: { params: { isPerDay: true }, response: dailyTransactionChartResponse },
					expected: { result: dailyTransactionChart }
				},
				{
					description: 'maps the monthly chart to the first day of each month',
					config: { params: { isPerMonth: true }, response: monthlyTransactionChartResponse },
					expected: { result: monthlyTransactionChart }
				},
				{
					description: 'maps the block chart to top-level counts in ascending height',
					config: { params: {}, response: blockTransactionChartResponse },
					expected: { result: blockTransactionChart }
				},
				{
					description: 'returns an empty chart when the range has no data',
					config: { params: { isPerDay: true }, response: { data: [], periodType: 'day' } },
					expected: { result: [] }
				}
			];

			runApiResultTests({ functionToTest: fetchTransactionChart, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchTransactionChart({ isPerDay: true });

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});

	describe('fetchTransactionStats', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the transaction statistics',
					config: {},
					expected: { url: transactionStatisticsURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchTransactionStats,
				response: transactionStatisticsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the transaction statistics',
					config: { response: transactionStatisticsResponse },
					expected: { result: transactionStatistics }
				},
				{
					description: 'formats the average per block',
					config: { response: { ...transactionStatisticsResponse, averagePerBlock: 2.37 } },
					expected: { result: { ...transactionStatistics, averagePerBlock: 2.3 } }
				}
			];

			runApiResultTests({ functionToTest: fetchTransactionStats, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchTransactionStats();

			// Assert:
			await expect(result).rejects.toBe(error);
		});
	});

	describe('fetchNodeStats', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the node statistics',
					config: {},
					expected: { url: nodeStatisticsURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchNodeStats,
				response: nodeStatisticsResponse,
				cases: requestCases
			});
		});

		describe('result', () => {
			const resultCases = [
				{
					description: 'maps the node statistics',
					config: { response: nodeStatisticsResponse },
					expected: { result: nodeStatistics }
				}
			];

			runApiResultTests({ functionToTest: fetchNodeStats, cases: resultCases });
		});

		it('rejects when the request fails', async () => {
			// Arrange:
			const error = { response: { data: { status: 503 } } };
			jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(error);

			// Act:
			const result = fetchNodeStats();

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
