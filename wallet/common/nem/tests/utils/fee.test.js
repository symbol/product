import { TransactionType } from '../../src/constants';
import {
	calculateCosignatureFee,
	calculateReservedAmounts,
	calculateTransactionFee,
	createTransactionFee,
	createTransactionFeeTiers
} from '../../src/utils';
import {
	cosignature,
	importanceTransfer,
	mosaicDefinition,
	mosaicSupplyChange,
	multisigModification,
	multisigTransfer,
	namespaceRoot
} from '../__fixtures__/local/nem-transactions';
import { networkProperties } from '../__fixtures__/local/network';
import { accounts, currentAccount } from '../__fixtures__/local/wallet';

// Fixtures

const { id: tokenId, name, divisibility } = networkProperties.networkCurrency;
const recipientAddress = accounts.bob.address;

const nativeToken = amount => ({ id: tokenId, name, amount, divisibility });
const createTransfer = props => ({ type: TransactionType.TRANSFER, recipientAddress, ...props });
const createMessage = byteLength => ({ payload: '00'.repeat(byteLength), type: 1 });

// Mosaics exercising the per-mosaic fee branches: a flat-priced small-business mosaic, a supply-bearing
// mosaic priced with the full formula, one transferring (near) the whole XEM range to hit the cap, and one
// without supply metadata that cannot be priced.
const smallBusinessToken = { id: 'biz.token', amount: '5', divisibility: 0, supply: 10000 };
const supplyBearingToken = { id: 'test.token', amount: '5', divisibility: 2, supply: 10000 };
const subNamespaceToken = { id: 'makoto.metals.silver', amount: '5', divisibility: 2, supply: 10000 };
const maxSupplyToken = { id: 'test.token', amount: '8999999999', divisibility: 6, supply: 8999999999 };
const unpriceableToken = { id: 'test.token', amount: '5', divisibility: 2 };

const multiMosaicTransfer = createTransfer({
	tokens: [
		{ id: 'a.token', amount: '5', divisibility: 0, supply: 1000 },
		{ id: 'b.token', amount: '3', divisibility: 0, supply: 1000 }
	]
});

describe('utils/fee', () => {
	describe('createTransactionFee', () => {
		const runCreateTransactionFeeTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = createTransactionFee(networkProperties, config.transactionFee, config.innerTransactionFee);

				// Assert:
				expect(result).toStrictEqual(expected.fee);
			});
		};

		const createTransactionFeeTests = [
			{
				description: 'creates transaction fee object without inner transaction',
				config: { transactionFee: '0.15' },
				expected: {
					fee: {
						token: { amount: '0.15', divisibility, id: tokenId, name },
						transactionFee: '0.15',
						innerTransactionFee: null
					}
				}
			},
			{
				description: 'creates transaction fee object with inner transaction',
				config: { transactionFee: '0.15', innerTransactionFee: '0.05' },
				expected: {
					fee: {
						token: { amount: '0.2', divisibility, id: tokenId, name },
						transactionFee: '0.15',
						innerTransactionFee: '0.05'
					}
				}
			}
		];

		createTransactionFeeTests.forEach(test =>
			runCreateTransactionFeeTest(test.description, test.config, test.expected));
	});

	describe('createTransactionFeeTiers', () => {
		it('builds equal fast, medium and slow tiers since NEM fees are deterministic', () => {
			// Arrange:
			const amount = '0.15';
			const tier = createTransactionFee(networkProperties, amount);
			const expectedTiers = { fast: tier, medium: tier, slow: tier };

			// Act:
			const result = createTransactionFeeTiers(networkProperties, amount);

			// Assert:
			expect(result).toStrictEqual(expectedTiers);
		});
	});

	describe('calculateTransactionFee', () => {
		const runCalculateTransactionFeeTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = calculateTransactionFee(config.transaction, networkProperties);

				// Assert:
				expect(result).toBe(expected.fee);
			});
		};

		// A transfer is priced as the XEM-amount fee (0.05 XEM per commenced 10,000 XEM, capped at 1.25) plus a
		// message fee (0.05 per commenced 32-byte chunk) plus a per-mosaic fee. Every other type pays a flat
		// base fee of 0.15 XEM, except aggregate (multisig account) modification, which is 0.5 XEM.
		const calculateTransactionFeeTests = [
			{
				description: 'prices a small XEM transfer at a single fee unit',
				config: { transaction: createTransfer({ tokens: [nativeToken('10')] }) },
				expected: { fee: '0.05' }
			},
			{
				description: 'prices a 45,000 XEM transfer across several fee steps',
				config: { transaction: createTransfer({ tokens: [nativeToken('45000')] }) },
				expected: { fee: '0.2' }
			},
			{
				description: 'caps the XEM-amount fee at 1.25 XEM',
				config: { transaction: createTransfer({ tokens: [nativeToken('500000')] }) },
				expected: { fee: '1.25' }
			},
			{
				description: 'charges the minimum fee unit for a transfer carrying no native XEM',
				config: { transaction: createTransfer({ tokens: [] }) },
				expected: { fee: '0.05' }
			},
			{
				description: 'adds a one-chunk message fee for a short message',
				config: { transaction: createTransfer({ tokens: [nativeToken('10')], message: createMessage(10) }) },
				expected: { fee: '0.1' }
			},
			{
				description: 'adds a two-chunk message fee for a 33-byte message',
				config: { transaction: createTransfer({ tokens: [nativeToken('10')], message: createMessage(33) }) },
				expected: { fee: '0.15' }
			},
			{
				description: 'charges a flat per-mosaic fee for a small-business mosaic',
				config: { transaction: createTransfer({ tokens: [smallBusinessToken] }) },
				expected: { fee: '0.05' }
			},
			{
				description: 'prices a transferred mosaic with the full per-mosaic fee formula',
				config: { transaction: createTransfer({ tokens: [supplyBearingToken] }) },
				expected: { fee: '0.35' }
			},
			{
				description: 'prices a transferred sub-namespace mosaic with the full per-mosaic fee formula',
				config: { transaction: createTransfer({ tokens: [subNamespaceToken] }) },
				expected: { fee: '0.35' }
			},
			{
				description: 'caps a high-value mosaic transfer at the per-mosaic maximum',
				config: { transaction: createTransfer({ tokens: [maxSupplyToken] }) },
				expected: { fee: '1.25' }
			},
			{
				description: 'sums the per-mosaic fee across multiple non-native mosaics',
				config: { transaction: multiMosaicTransfer },
				expected: { fee: '0.1' }
			},
			{
				description: 'prices a multisig wrapper at the wrapper fee only',
				config: { transaction: multisigTransfer },
				expected: { fee: '0.15' }
			},
			{
				description: 'prices a multisig account modification at the flat aggregate fee',
				config: { transaction: multisigModification },
				expected: { fee: '0.5' }
			},
			{
				description: 'prices an importance transfer (account key link) at the base fee',
				config: { transaction: importanceTransfer },
				expected: { fee: '0.15' }
			},
			{
				description: 'prices a multisig cosignature at the base fee',
				config: { transaction: cosignature },
				expected: { fee: '0.15' }
			},
			{
				description: 'prices a namespace registration at the base fee, with rental paid separately',
				config: { transaction: namespaceRoot },
				expected: { fee: '0.15' }
			},
			{
				description: 'prices a mosaic definition at the base fee, with creation paid separately',
				config: { transaction: mosaicDefinition },
				expected: { fee: '0.15' }
			},
			{
				description: 'prices a mosaic supply change at the base fee',
				config: { transaction: mosaicSupplyChange },
				expected: { fee: '0.15' }
			}
		];

		calculateTransactionFeeTests.forEach(test => runCalculateTransactionFeeTest(test.description, test.config, test.expected));

		it('throws when a transferred mosaic has no resolvable supply', () => {
			// Arrange:
			const transaction = createTransfer({ tokens: [unpriceableToken] });

			// Act & Assert:
			expect(() => calculateTransactionFee(transaction, networkProperties)).toThrow('unable to find fee information for test:token');
		});
	});

	describe('calculateCosignatureFee', () => {
		const runCalculateCosignatureFeeTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = calculateCosignatureFee(config.cosignatureCount, networkProperties);

				// Assert:
				expect(result).toBe(expected.fee);
			});
		};

		const calculateCosignatureFeeTests = [
			{
				description: 'prices one cosignature at the flat base fee',
				config: { cosignatureCount: 1 },
				expected: { fee: '0.15' }
			},
			{
				description: 'multiplies the fee by the number of cosignatures',
				config: { cosignatureCount: 2 },
				expected: { fee: '0.3' }
			}
		];

		calculateCosignatureFeeTests.forEach(test =>
			runCalculateCosignatureFeeTest(test.description, test.config, test.expected));
	});

	describe('calculateReservedAmounts', () => {
		const otherAccount = accounts.carol;
		const multisigAccount = accounts.bob;
		const multisigTransaction = {
			type: TransactionType.MULTISIG,
			signerAddress: currentAccount.address,
			innerTransaction: { type: TransactionType.TRANSFER, signerAddress: multisigAccount.address }
		};

		const runCalculateReservedAmountsTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = calculateReservedAmounts(
					config.transactions,
					config.fees,
					networkProperties,
					config.senderAccountInfo
				);

				// Assert:
				expect(result).toStrictEqual(expected.reservedAmounts);
			});
		};

		const calculateReservedAmountsTests = [
			{
				description: 'returns the sum of the fees for the signer of several transactions',
				config: {
					transactions: [
						{ type: TransactionType.TRANSFER, signerAddress: currentAccount.address },
						{ type: TransactionType.TRANSFER, signerAddress: currentAccount.address }
					],
					fees: [
						createTransactionFee(networkProperties, '0.1'),
						createTransactionFee(networkProperties, '0.2')
					],
					senderAccountInfo: { isMultisig: false }
				},
				expected: { reservedAmounts: { [currentAccount.address]: '0.3' } }
			},
			{
				description: 'returns a separate amount for each signer',
				config: {
					transactions: [
						{ type: TransactionType.TRANSFER, signerAddress: currentAccount.address },
						{ type: TransactionType.TRANSFER, signerAddress: otherAccount.address }
					],
					fees: [
						createTransactionFee(networkProperties, '0.1'),
						createTransactionFee(networkProperties, '0.2')
					],
					senderAccountInfo: { isMultisig: false }
				},
				expected: { reservedAmounts: { [currentAccount.address]: '0.1', [otherAccount.address]: '0.2' } }
			},
			{
				description: 'returns the wrapper and inner fees for a multisig account with one required approval',
				config: {
					transactions: [multisigTransaction],
					fees: [createTransactionFee(networkProperties, '0.15', '0.05')],
					senderAccountInfo: { isMultisig: true, minApproval: 1 }
				},
				expected: { reservedAmounts: { [multisigAccount.address]: '0.2' } }
			},
			{
				description: 'adds one cosignature fee for a multisig account with two required approvals',
				config: {
					transactions: [multisigTransaction],
					fees: [createTransactionFee(networkProperties, '0.15', '0.05')],
					senderAccountInfo: { isMultisig: true, minApproval: 2 }
				},
				expected: { reservedAmounts: { [multisigAccount.address]: '0.35' } }
			}
		];

		calculateReservedAmountsTests.forEach(test =>
			runCalculateReservedAmountsTest(test.description, test.config, test.expected));
	});
});
