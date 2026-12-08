import { runTestCases } from '../test-utils/page';
import {
	createApiUrl,
	createCursorURL,
	createPage,
	createSearchCriteria,
	createSearchURL,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';
import mockAxios from 'jest-mock-axios';

afterEach(() => {
	mockAxios.reset();
});

describe('utils/server', () => {
	describe('createTryFetchInfoFunction', () => {
		const runCreateTryFetchInfoFunctionTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const functionArguments = ['a', 1, null, () => {}];
				const fetchFunction = jest.fn();

				if (config.errorStatus)
					fetchFunction.mockRejectedValue({ response: { data: { status: config.errorStatus } } });
				else
					fetchFunction.mockResolvedValue(config.result);

				const wrappedFetchFunction = createTryFetchInfoFunction(fetchFunction);

				// Act:
				const outcome = await wrappedFetchFunction(...functionArguments)
					.then(result => ({ result }), error => ({ errorStatus: error.response.data.status }));

				// Assert:
				expect(outcome).toStrictEqual(expected);
				expect(fetchFunction).toHaveBeenCalledWith(...functionArguments);
			});
		};

		const createTryFetchInfoFunctionCases = [
			{
				description: 'returns the result of the fetch function',
				config: { result: 45 },
				expected: { result: 45 }
			},
			{
				description: 'returns null when the fetch function throws a 404 error',
				config: { errorStatus: 404 },
				expected: { result: null }
			},
			{
				description: 'returns null when the fetch function throws a 400 error',
				config: { errorStatus: 400 },
				expected: { result: null }
			},
			{
				description: 'throws the error when the fetch function throws another error',
				config: { errorStatus: 502 },
				expected: { errorStatus: 502 }
			}
		];

		runTestCases(runCreateTryFetchInfoFunctionTest, createTryFetchInfoFunctionCases);
	});

	describe('createPage', () => {
		const runCreatePageTest = (data, formatter, expectedResult) => {
			// Act:
			const result = createPage(data, 1, formatter);

			//Assert:
			expect(result).toEqual(expectedResult);
		};

		it('returns page with formatted items', () => {
			// Arrange:
			const data = [1, 2, 3];
			const formatter = item => item * 2;
			const expectedResult = {
				data: [2, 4, 6],
				pageNumber: 1
			};

			// Act + Assert:
			runCreatePageTest(data, formatter, expectedResult);
		});

		it('returns page with original items if no formatter provided', () => {
			// Arrange:
			const data = [1, 2, 3];
			const formatter = null;
			const expectedResult = {
				data: [1, 2, 3],
				pageNumber: 1
			};

			// Act + Assert:
			runCreatePageTest(data, formatter, expectedResult);
		});

		it('returns page with empty data', () => {
			// Arrange:
			const data = [];
			const formatter = item => item * 2;
			const expectedResult = {
				data: [],
				pageNumber: 1
			};

			// Act + Assert:
			runCreatePageTest(data, formatter, expectedResult);
		});
	});

	describe('createSearchCriteria', () => {
		const runCreateSearchCriteriaTest = (searchParams, expectedResult) => {
			// Act:
			const result = createSearchCriteria(searchParams);

			//Assert:
			expect(result).toEqual(expectedResult);
		};

		it('returns default searchCriteria if searchParams is empty or invalid', () => {
			// Arrange:
			const searchParams1 = undefined;
			const searchParams2 = {};
			const searchParams3 = {
				pageNumber: 'one',
				pageSize: 'ten'
			};
			const expectedResult = {
				pageNumber: 1,
				pageSize: 10,
				filter: {}
			};

			// Act + Assert:
			runCreateSearchCriteriaTest(searchParams1, expectedResult);
			runCreateSearchCriteriaTest(searchParams2, expectedResult);
			runCreateSearchCriteriaTest(searchParams3, expectedResult);
		});

		it('returns searchCriteria from specified searchParams', () => {
			// Arrange:
			const searchParams = {
				pageNumber: 2,
				pageSize: 100
			};
			const expectedResult = {
				pageNumber: 2,
				pageSize: 100,
				filter: {}
			};

			// Act + Assert:
			runCreateSearchCriteriaTest(searchParams, expectedResult);
		});

		it('returns searchCriteria from specified searchParams with filter', () => {
			// Arrange:
			const searchParams = {
				pageNumber: 2,
				pageSize: 100,
				address: 'foo',
				direction: 'incoming'
			};
			const expectedResult = {
				pageNumber: 2,
				pageSize: 100,
				filter: {
					address: 'foo',
					direction: 'incoming'
				}
			};

			// Act + Assert:
			runCreateSearchCriteriaTest(searchParams, expectedResult);
		});
	});

	describe('createApiUrl', () => {
		it('returns API URL from path', () => {
			// Arrange:
			const path = 'blocks';
			const expectedResult = 'https://explorer.backend/blocks';

			// Act:
			const result = createApiUrl(path);

			// Assert:
			expect(result).toBe(expectedResult);
		});
	});

	describe('createSearchURL', () => {
		const baseURL = 'http://foo.bar';

		const runCreateSearchURLTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = createSearchURL(baseURL, config.searchCriteria);

				// Assert:
				expect(result).toBe(expected.result);
			});
		};

		const createSearchURLCases = [
			{
				description: 'returns the search URL with the limit, the offset and the filters',
				config: {
					searchCriteria: {
						pageNumber: 3,
						pageSize: 100,
						filter: {
							address: 'foo',
							direction: 'incoming'
						}
					}
				},
				expected: { result: `${baseURL}?limit=100&offset=200&address=foo&direction=incoming` }
			},
			{
				description: 'returns the search URL without the filters that have no value',
				config: {
					searchCriteria: {
						pageNumber: 3,
						pageSize: 100,
						filter: {
							address: 'foo',
							from: undefined,
							to: null,
							mosaic: '',
							isLatest: false
						}
					}
				},
				expected: { result: `${baseURL}?limit=100&offset=200&address=foo&isLatest=false` }
			}
		];

		runTestCases(runCreateSearchURLTest, createSearchURLCases);
	});

	describe('createCursorURL', () => {
		const runCreateCursorURLTest = (filter, expectedResult) => {
			// Arrange:
			const baseURL = 'http://foo.bar';
			const searchCriteria = {
				pageNumber: 3,
				pageSize: 100,
				filter
			};

			// Act:
			const result = createCursorURL(baseURL, searchCriteria);

			// Assert:
			expect(result).toBe(expectedResult);
		};

		it('returns cursor URL without cursor params when filter is empty', () => {
			// Arrange:
			const filter = {};
			const expectedResult = 'http://foo.bar?limit=100';

			// Act + Assert:
			runCreateCursorURLTest(filter, expectedResult);
		});

		it('returns cursor URL with cursor params from filter', () => {
			// Arrange:
			const filter = { fromHeight: 200 };
			const expectedResult = 'http://foo.bar?limit=100&fromHeight=200';

			// Act + Assert:
			runCreateCursorURLTest(filter, expectedResult);
		});
	});

	describe('makeRequest', () => {
		// Arrange:
		const url = 'http://foo.bar';
		const axiosReturnValue = {
			data: 12
		};

		it('calls axios with default options', async () => {
			// Arrange:
			mockAxios.mockResolvedValue(axiosReturnValue);
			const expectedResult = axiosReturnValue.data;
			const expectedOptions = {
				method: 'get',
				url,
				data: undefined,
				timeout: 5000
			};

			// Act:
			const result = await makeRequest(url);

			// Assert:
			expect(result).toBe(expectedResult);
			expect(mockAxios).toHaveBeenCalledWith(expectedOptions);
		});

		it('calls axios with custom options', async () => {
			// Arrange:
			mockAxios.mockResolvedValue(axiosReturnValue);
			const options = {
				method: 'post',
				timeout: 200,
				data: {
					a: 'foo'
				}
			};
			const expectedResult = axiosReturnValue.data;
			const expectedOptions = {
				method: options.method,
				url,
				data: options.data,
				timeout: options.timeout
			};

			// Act:
			const result = await makeRequest(url, options);

			// Assert:
			expect(result).toBe(expectedResult);
			expect(mockAxios).toHaveBeenCalledWith(expectedOptions);
		});
	});
});
