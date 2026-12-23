import { SymbolTransactionType } from '@/app/constants';
import { calculateReservedAmounts, getReservedAmountsInfo } from '@/app/utils';
import { AccountFixtureBuilder } from '__fixtures__/local/AccountFixtureBuilder';
import { AccountInfoFixtureBuilder } from '__fixtures__/local/AccountInfoFixtureBuilder';
import { NetworkPropertiesFixtureBuilder } from '__fixtures__/local/NetworkPropertiesFixtureBuilder';
import { TransactionFeeFixtureBuilder } from '__fixtures__/local/TransactionFeeFixtureBuilder';

// Mocks

const mockCalculateSymbolReservedAmounts = jest.fn();
const mockCalculateEthereumReservedAmounts = jest.fn();
const mockCalculateNemReservedAmounts = jest.fn();

jest.mock('wallet-common-symbol/src/utils/transaction', () => ({
	...jest.requireActual('wallet-common-symbol/src/utils/transaction'),
	calculateReservedAmounts: (...args) => mockCalculateSymbolReservedAmounts(...args)
}));

jest.mock('wallet-common-ethereum/src/utils/fee', () => ({
	...jest.requireActual('wallet-common-ethereum/src/utils/fee'),
	calculateReservedAmounts: (...args) => mockCalculateEthereumReservedAmounts(...args)
}));

jest.mock('wallet-common-nem/src/utils/fee', () => ({
	...jest.requireActual('wallet-common-nem/src/utils/fee'),
	calculateReservedAmounts: (...args) => mockCalculateNemReservedAmounts(...args)
}));

// Constants

const CHAIN_NAME_SYMBOL = 'symbol';
const CHAIN_NAME_ETHEREUM = 'ethereum';
const CHAIN_NAME_NEM = 'nem';
const NETWORK_IDENTIFIER = 'testnet';
const TRANSACTION_SPEED = 'medium';

// Reserved Amounts Fixtures

const signerAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME_SYMBOL, NETWORK_IDENTIFIER, 0)
	.build();

const multisigAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME_SYMBOL, NETWORK_IDENTIFIER, 1)
	.build();

const senderAccountInfo = AccountInfoFixtureBuilder
	.createWithAccount(CHAIN_NAME_SYMBOL, NETWORK_IDENTIFIER, 1)
	.build();

const transactions = [{ type: SymbolTransactionType.TRANSFER, signerAddress: signerAccount.address }];

const networkProperties = NetworkPropertiesFixtureBuilder
	.createWithType(CHAIN_NAME_SYMBOL, NETWORK_IDENTIFIER)
	.build();

const transactionFeeTiers = [
	TransactionFeeFixtureBuilder
		.createWithAmounts('0.1', '0.2', '0.3')
		.build()
];

const mediumFees = [transactionFeeTiers[0].medium];

const reservedAmounts = { [signerAccount.address]: '0.2' };

// Account Info Helpers

const createAccountInfo = (account, balance) => AccountInfoFixtureBuilder
	.createEmpty()
	.override({ address: account.address, balance })
	.build();

describe('utils/fee', () => {
	describe('calculateReservedAmounts()', () => {
		const runCalculateReservedAmountsTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				expected.packageFunction.mockReturnValue(reservedAmounts);

				// Act:
				const result = calculateReservedAmounts({
					chainName: config.chainName,
					transactions,
					transactionFeeTiers,
					speed: TRANSACTION_SPEED,
					networkProperties,
					senderAccountInfo
				});

				// Assert:
				expect(result).toBe(reservedAmounts);
				expect(expected.packageFunction).toHaveBeenCalledWith(...expected.packageFunctionArguments);
			});
		};

		const calculateReservedAmountsTests = [
			{
				description: 'calls the package function for symbol',
				config: { chainName: CHAIN_NAME_SYMBOL },
				expected: {
					packageFunction: mockCalculateSymbolReservedAmounts,
					packageFunctionArguments: [transactions, mediumFees]
				}
			},
			{
				description: 'calls the package function for ethereum',
				config: { chainName: CHAIN_NAME_ETHEREUM },
				expected: {
					packageFunction: mockCalculateEthereumReservedAmounts,
					packageFunctionArguments: [transactions, mediumFees]
				}
			},
			{
				description: 'calls the package function for nem',
				config: { chainName: CHAIN_NAME_NEM },
				expected: {
					packageFunction: mockCalculateNemReservedAmounts,
					packageFunctionArguments: [transactions, mediumFees, networkProperties, senderAccountInfo]
				}
			}
		];

		calculateReservedAmountsTests.forEach(test => {
			runCalculateReservedAmountsTest(test.description, test.config, test.expected);
		});

		it('throws error for unsupported chain', () => {
			// Act & Assert:
			expect(() => calculateReservedAmounts({
				chainName: 'unsupported',
				transactions,
				transactionFeeTiers,
				speed: TRANSACTION_SPEED,
				networkProperties,
				senderAccountInfo
			})).toThrow('Unsupported chain name: unsupported');
		});
	});

	describe('getReservedAmountsInfo()', () => {
		const runGetReservedAmountsInfoTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = getReservedAmountsInfo({
					reservedAmounts: config.reservedAmounts,
					signerAccountInfo: config.signerAccountInfo,
					senderAccountInfo: config.senderAccountInfo,
					networkProperties: networkProperties
				});

				// Assert:
				expect(result).toStrictEqual(expected.reservedAmountsInfo);
			});
		};

		const getReservedAmountsInfoTests = [
			{
				description: 'returns sufficient balance when the account balance equals the amount',
				config: {
					reservedAmounts: { [signerAccount.address]: '0.2' },
					signerAccountInfo: createAccountInfo(signerAccount, '0.2'),
					senderAccountInfo: createAccountInfo(signerAccount, '0.2')
				},
				expected: {
					reservedAmountsInfo: {
						isMultisigTransaction: false,
						isBalanceSufficient: true,
						signer: { reservedAmount: '0.2', balance: '0.2', isBalanceSufficient: true },
						sender: { reservedAmount: '0.2', balance: '0.2', isBalanceSufficient: true }
					}
				}
			},
			{
				description: 'returns insufficient balance when the account balance is below the amount',
				config: {
					reservedAmounts: { [signerAccount.address]: '0.2' },
					signerAccountInfo: createAccountInfo(signerAccount, '0.19'),
					senderAccountInfo: createAccountInfo(signerAccount, '0.19')
				},
				expected: {
					reservedAmountsInfo: {
						isMultisigTransaction: false,
						isBalanceSufficient: false,
						signer: { reservedAmount: '0.2', balance: '0.19', isBalanceSufficient: false },
						sender: { reservedAmount: '0.2', balance: '0.19', isBalanceSufficient: false }
					}
				}
			},
			{
				description: 'returns sufficient balance when the signer of a multisig transaction can pay',
				config: {
					reservedAmounts: { [signerAccount.address]: '10.4' },
					signerAccountInfo: createAccountInfo(signerAccount, '10.4'),
					senderAccountInfo: createAccountInfo(multisigAccount, '0')
				},
				expected: {
					reservedAmountsInfo: {
						isMultisigTransaction: true,
						isBalanceSufficient: true,
						signer: { reservedAmount: '10.4', balance: '10.4', isBalanceSufficient: true },
						sender: { reservedAmount: '0', balance: '0', isBalanceSufficient: true }
					}
				}
			},
			{
				description: 'returns insufficient balance when the signer of a multisig transaction cannot pay',
				config: {
					reservedAmounts: { [signerAccount.address]: '10.4' },
					signerAccountInfo: createAccountInfo(signerAccount, '10.39'),
					senderAccountInfo: createAccountInfo(multisigAccount, '500')
				},
				expected: {
					reservedAmountsInfo: {
						isMultisigTransaction: true,
						isBalanceSufficient: false,
						signer: { reservedAmount: '10.4', balance: '10.39', isBalanceSufficient: false },
						sender: { reservedAmount: '0', balance: '500', isBalanceSufficient: true }
					}
				}
			},
			{
				description: 'returns insufficient balance when the sender of a multisig transaction cannot pay',
				config: {
					reservedAmounts: { [multisigAccount.address]: '0.35' },
					signerAccountInfo: createAccountInfo(signerAccount, '5'),
					senderAccountInfo: createAccountInfo(multisigAccount, '0.34')
				},
				expected: {
					reservedAmountsInfo: {
						isMultisigTransaction: true,
						isBalanceSufficient: false,
						signer: { reservedAmount: '0', balance: '5', isBalanceSufficient: true },
						sender: { reservedAmount: '0.35', balance: '0.34', isBalanceSufficient: false }
					}
				}
			},
			{
				description: 'returns null when the reserved amounts are not calculated',
				config: {
					reservedAmounts: null,
					signerAccountInfo: createAccountInfo(signerAccount, '0.2'),
					senderAccountInfo: createAccountInfo(signerAccount, '0.2')
				},
				expected: { reservedAmountsInfo: null }
			},
			{
				description: 'returns null when the signer balance is not loaded',
				config: {
					reservedAmounts: { [signerAccount.address]: '10.4' },
					signerAccountInfo: { address: signerAccount.address },
					senderAccountInfo: createAccountInfo(multisigAccount, '500')
				},
				expected: { reservedAmountsInfo: null }
			},
			{
				description: 'returns null when the sender is not loaded',
				config: {
					reservedAmounts: { [signerAccount.address]: '10.4' },
					signerAccountInfo: createAccountInfo(signerAccount, '10.4'),
					senderAccountInfo: null
				},
				expected: { reservedAmountsInfo: null }
			}
		];

		getReservedAmountsInfoTests.forEach(test => {
			runGetReservedAmountsInfoTest(test.description, test.config, test.expected);
		});
	});
});
