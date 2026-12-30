import { useTransactionFees } from '@/app/hooks/useTransactionFees';
import { AccountInfoFixtureBuilder } from '__fixtures__/local/AccountInfoFixtureBuilder';
import { NetworkPropertiesFixtureBuilder } from '__fixtures__/local/NetworkPropertiesFixtureBuilder';
import { TransactionFeeFixtureBuilder } from '__fixtures__/local/TransactionFeeFixtureBuilder';
import { HookTester } from '__tests__/HookTester';
import { runHookContractTest } from '__tests__/hook-tests';
import { act } from '@testing-library/react-native';

// Constants

const CHAIN_NAME = 'symbol';
const NETWORK_IDENTIFIER = 'testnet';
const CALCULATION_INTERVAL = 1000;
const TRANSACTION_FEE_TIER_LEVEL = 'medium';

// Fixtures

const senderAccountInfo = AccountInfoFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
	.build();

const otherSenderAccountInfo = AccountInfoFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 1)
	.build();

const networkProperties = NetworkPropertiesFixtureBuilder
	.createWithType(CHAIN_NAME, NETWORK_IDENTIFIER)
	.build();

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

const transactionBundle = { transactions: [{ type: 'transfer', signerAddress: senderAccountInfo.address }] };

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

	return {
		chainName: CHAIN_NAME,
		networkProperties,
		modules: { transfer: { calculateTransactionFees } }
	};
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
			reservedAmounts: 'object',
			isReady: 'boolean'
		}
	});

	describe('initial state', () => {
		it('returns no fees and is not ready before the first calculation', () => {
			// Arrange:
			const params = createHookParams();
			const expectedResult = { data: null, reservedAmounts: null, isReady: false };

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
			const expectedResult = { data: feeTiers, reservedAmounts: null, isReady: true };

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

	describe('reserved amounts', () => {
		it('returns the reserved amounts for the fee tier level', async () => {
			// Arrange:
			const params = createHookParams({
				transactionFeeTierLevel: TRANSACTION_FEE_TIER_LEVEL,
				senderAccountInfo
			});
			const expectedResult = {
				data: feeTiers,
				reservedAmounts: { [senderAccountInfo.address]: '0.2' },
				isReady: true
			};

			// Act:
			const hookTester = new HookTester(useTransactionFees, [params]);
			await hookTester.waitForTimer(CALCULATION_INTERVAL); // fee calculation

			// Assert:
			hookTester.expectResult(expectedResult);
		});

		it('returns no amounts after the sender is changed until the new fees are calculated', async () => {
			// Arrange:
			const params = createHookParams({
				transactionFeeTierLevel: TRANSACTION_FEE_TIER_LEVEL,
				senderAccountInfo: otherSenderAccountInfo
			});
			const expectedResultBeforeCalculation = { data: feeTiers, reservedAmounts: null, isReady: true };
			const expectedResultAfterCalculation = {
				data: updatedFeeTiers,
				reservedAmounts: { [senderAccountInfo.address]: '0.5' },
				isReady: true
			};
			const hookTester = new HookTester(useTransactionFees, [params]);
			await hookTester.waitForTimer(CALCULATION_INTERVAL); // fee calculation for the first sender

			// Act:
			hookTester.updateProps([{ ...params, senderAccountInfo }]);
			const resultBeforeCalculation = hookTester.currentResult;
			await hookTester.waitForTimer(CALCULATION_INTERVAL); // fee calculation for the new sender
			const resultAfterCalculation = hookTester.currentResult;

			// Assert:
			expect(resultBeforeCalculation).toStrictEqual(expectedResultBeforeCalculation);
			expect(resultAfterCalculation).toStrictEqual(expectedResultAfterCalculation);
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
				config: {
					timeBeforeChanges: 400,
					dependencyChanges: [['20']],
					timeAfterChanges: 500
				},
				expected: {
					result: { data: feeTiers, reservedAmounts: null, isReady: false },
					calculationCount: 1
				}
			},
			{
				description: 'calculates once for several changes within the interval',
				config: {
					timeBeforeChanges: 400,
					dependencyChanges: [['20'], ['30']],
					timeAfterChanges: 700
				},
				expected: {
					result: { data: updatedFeeTiers, reservedAmounts: null, isReady: true },
					calculationCount: 2
				}
			},
			{
				description: 'calculates at once when the interval has already passed',
				config: {
					timeBeforeChanges: 1500,
					dependencyChanges: [['20']],
					timeAfterChanges: 100
				},
				expected: {
					result: { data: updatedFeeTiers, reservedAmounts: null, isReady: true },
					calculationCount: 2
				}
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
			const expectedResult = { data: feeTiers, reservedAmounts: null, isReady: false };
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
				expected: { result: { data: feeTiers, reservedAmounts: null, isReady: false } }
			},
			{
				description: 'is ready with the new fees when the calculation after a failure succeeds',
				config: { calculationResults: [feeTiers, calculationError, updatedFeeTiers], dependencyChanges: [['20'], ['30']] },
				expected: { result: { data: updatedFeeTiers, reservedAmounts: null, isReady: true } }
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
				expected: { result: { data: null, reservedAmounts: null, isReady: false } }
			},
			{
				description: 'keeps the fees and is not ready when it becomes inactive',
				config: { isActive: true, isActiveChanges: [false] },
				expected: { result: { data: feeTiers, reservedAmounts: null, isReady: false } }
			},
			{
				description: 'is ready at once when it becomes active again',
				config: { isActive: true, isActiveChanges: [false, true] },
				expected: { result: { data: feeTiers, reservedAmounts: null, isReady: true } }
			}
		];

		activityTests.forEach(test => {
			runActivityTest(test.description, test.config, test.expected);
		});

		it('cancels the waiting calculation when it becomes inactive', async () => {
			// Arrange:
			const params = createHookParams();
			const { calculateTransactionFees } = params.walletController.modules.transfer;
			const expectedResult = { data: feeTiers, reservedAmounts: null, isReady: false };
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
