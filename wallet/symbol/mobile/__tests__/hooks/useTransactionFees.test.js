import { useTransactionFees } from '@/app/hooks/useTransactionFees';
import { TransactionFeeFixtureBuilder } from '__fixtures__/local/TransactionFeeFixtureBuilder';
import { HookTester } from '__tests__/HookTester';
import { runHookContractTest } from '__tests__/hook-tests';
import { act } from '@testing-library/react-native';

// Constants

const CALCULATION_INTERVAL = 1000;

// Fixtures

const feeTiers = [
	TransactionFeeFixtureBuilder
		.createWithAmounts('0.1', '0.2', '0.3')
		.build()
];

const updatedFeeTiers = [
	TransactionFeeFixtureBuilder
		.createWithAmounts('0.4', '0.5', '0.6')
		.build()
];

const transactionBundle = { transactions: [{ type: 'transfer' }] };

const calculationError = new Error('Node is unreachable');

// Stubs

const createWalletControllerStub = (calculationResults = [feeTiers, updatedFeeTiers]) => {
	const calculateTransactionFees = jest.fn();

	calculationResults.forEach(result => {
		if (result instanceof Error)
			calculateTransactionFees.mockRejectedValueOnce(result);
		else
			calculateTransactionFees.mockResolvedValueOnce(result);
	});

	return { modules: { transfer: { calculateTransactionFees } } };
};

// Hook Helpers

const createHookParams = overrides => ({
	createTransaction: jest.fn().mockResolvedValue(transactionBundle),
	walletController: createWalletControllerStub(),
	isActive: true,
	dependencies: ['10'],
	...overrides
});

describe('hooks/useTransactionFees', () => {
	beforeEach(() => {
		jest.useFakeTimers();
	});

	afterEach(() => {
		jest.useRealTimers();
	});

	runHookContractTest(useTransactionFees, {
		props: [createHookParams()],
		contract: {
			data: 'object',
			isReady: 'boolean'
		}
	});

	describe('initial state', () => {
		it('returns no fees and is not ready before the first calculation', () => {
			// Arrange:
			const params = createHookParams();
			const expectedResult = { data: null, isReady: false };

			// Act:
			const hookTester = new HookTester(useTransactionFees, [params]);

			// Assert:
			hookTester.expectResult(expectedResult);
		});
	});

	describe('calculation', () => {
		it('calculates the fees of the created transaction', async () => {
			// Arrange:
			const params = createHookParams();
			const { calculateTransactionFees } = params.walletController.modules.transfer;
			const expectedResult = { data: feeTiers, isReady: true };

			// Act:
			const hookTester = new HookTester(useTransactionFees, [params]);
			await hookTester.waitForTimer(CALCULATION_INTERVAL); // fee calculation

			// Assert:
			expect(params.createTransaction).toHaveBeenCalledTimes(1);
			expect(calculateTransactionFees).toHaveBeenCalledTimes(1);
			expect(calculateTransactionFees).toHaveBeenCalledWith(transactionBundle);
			hookTester.expectResult(expectedResult);
		});
	});

	describe('dependency change', () => {
		const runDependencyChangeTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const params = createHookParams();
				const { calculateTransactionFees } = params.walletController.modules.transfer;
				const hookTester = new HookTester(useTransactionFees, [params]);
				await hookTester.waitForTimer(config.timeBeforeChanges); // first fee calculation

				// Act:
				config.dependencyChanges.forEach(dependencies => {
					hookTester.updateProps([{ ...params, dependencies }]);
				});
				await hookTester.waitForTimer(config.timeAfterChanges); // time after the changes

				// Assert:
				hookTester.expectResult(expected.result);
				expect(calculateTransactionFees).toHaveBeenCalledTimes(expected.calculationCount);
			});
		};

		const dependencyChangeTests = [
			{
				description: 'is not ready and does not calculate before the interval passes',
				config: { timeBeforeChanges: 400, dependencyChanges: [['20']], timeAfterChanges: 500 },
				expected: { result: { data: feeTiers, isReady: false }, calculationCount: 1 }
			},
			{
				description: 'calculates once for several changes within the interval',
				config: { timeBeforeChanges: 400, dependencyChanges: [['20'], ['30']], timeAfterChanges: 700 },
				expected: { result: { data: updatedFeeTiers, isReady: true }, calculationCount: 2 }
			},
			{
				description: 'calculates at once when the interval has already passed',
				config: { timeBeforeChanges: 1500, dependencyChanges: [['20']], timeAfterChanges: 100 },
				expected: { result: { data: updatedFeeTiers, isReady: true }, calculationCount: 2 }
			}
		];

		dependencyChangeTests.forEach(test => {
			runDependencyChangeTest(test.description, test.config, test.expected);
		});

		it('is not ready when the fees of the previous dependencies arrive', async () => {
			// Arrange:
			let resolveCalculation;
			const pendingCalculation = new Promise(resolve => {
				resolveCalculation = resolve;
			});
			const params = createHookParams({ walletController: createWalletControllerStub([pendingCalculation]) });
			const expectedResult = { data: feeTiers, isReady: false };
			const hookTester = new HookTester(useTransactionFees, [params]);
			await hookTester.waitForTimer(CALCULATION_INTERVAL); // start the first fee calculation

			// Act:
			hookTester.updateProps([{ ...params, dependencies: ['20'] }]);
			await act(async () => {
				resolveCalculation(feeTiers);
			});

			// Assert:
			hookTester.expectResult(expectedResult);
		});
	});

	describe('calculation failure', () => {
		const runCalculationFailureTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const params = createHookParams({ walletController: createWalletControllerStub(config.calculationResults) });
				const hookTester = new HookTester(useTransactionFees, [params]);
				await hookTester.waitForTimer(CALCULATION_INTERVAL); // first fee calculation

				// Act:
				for (const dependencies of config.dependencyChanges) {
					hookTester.updateProps([{ ...params, dependencies }]);
					await hookTester.waitForTimer(CALCULATION_INTERVAL); // next fee calculation
				}

				// Assert:
				hookTester.expectResult(expected.result);
			});
		};

		const calculationFailureTests = [
			{
				description: 'keeps the last fees and is not ready when a later calculation fails',
				config: { calculationResults: [feeTiers, calculationError], dependencyChanges: [['20']] },
				expected: { result: { data: feeTiers, isReady: false } }
			},
			{
				description: 'is ready with the new fees when the calculation after a failure succeeds',
				config: { calculationResults: [feeTiers, calculationError, updatedFeeTiers], dependencyChanges: [['20'], ['30']] },
				expected: { result: { data: updatedFeeTiers, isReady: true } }
			}
		];

		calculationFailureTests.forEach(test => {
			runCalculationFailureTest(test.description, test.config, test.expected);
		});
	});

	describe('activity', () => {
		const runActivityTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const params = createHookParams({ isActive: config.isActive });
				const hookTester = new HookTester(useTransactionFees, [params]);
				await hookTester.waitForTimer(CALCULATION_INTERVAL); // time for the first fee calculation

				// Act:
				config.isActiveChanges.forEach(isActive => {
					hookTester.updateProps([{ ...params, isActive }]);
				});

				// Assert:
				hookTester.expectResult(expected.result);
			});
		};

		const activityTests = [
			{
				description: 'does not calculate while inactive',
				config: { isActive: false, isActiveChanges: [] },
				expected: { result: { data: null, isReady: false } }
			},
			{
				description: 'keeps the fees and is not ready when it becomes inactive',
				config: { isActive: true, isActiveChanges: [false] },
				expected: { result: { data: feeTiers, isReady: false } }
			},
			{
				description: 'is ready at once when it becomes active again',
				config: { isActive: true, isActiveChanges: [false, true] },
				expected: { result: { data: feeTiers, isReady: true } }
			}
		];

		activityTests.forEach(test => {
			runActivityTest(test.description, test.config, test.expected);
		});

		it('cancels the waiting calculation when it becomes inactive', async () => {
			// Arrange:
			const params = createHookParams();
			const { calculateTransactionFees } = params.walletController.modules.transfer;
			const expectedResult = { data: feeTiers, isReady: false };
			const hookTester = new HookTester(useTransactionFees, [params]);
			await hookTester.waitForTimer(CALCULATION_INTERVAL / 2); // first fee calculation
			hookTester.updateProps([{ ...params, dependencies: ['20'] }]);

			// Act:
			hookTester.updateProps([{ ...params, dependencies: ['20'], isActive: false }]);
			await hookTester.waitForTimer(CALCULATION_INTERVAL); // cancelled fee calculation

			// Assert:
			hookTester.expectResult(expectedResult);
			expect(calculateTransactionFees).toHaveBeenCalledTimes(1);
		});
	});

	describe('unmount', () => {
		it('cancels the waiting calculation', async () => {
			// Arrange:
			const params = createHookParams();
			const hookTester = new HookTester(useTransactionFees, [params]);

			// Act:
			hookTester.unmount();
			await hookTester.waitForTimer(CALCULATION_INTERVAL); // cancelled fee calculation

			// Assert:
			expect(params.createTransaction).not.toHaveBeenCalled();
		});
	});
});
