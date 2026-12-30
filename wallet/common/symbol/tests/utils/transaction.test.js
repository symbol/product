import {
	EMPTY_AGGREGATE_HASH,
	HASH_LOCK_AMOUNT,
	HASH_LOCK_DURATION,
	MessageKind,
	MessageType,
	TransactionBundleType,
	TransactionType
} from '../../src/constants';
import {
	calculateEffectiveFee,
	calculateReservedAmounts,
	calculateTransactionFees,
	calculateTransactionSize,
	cosignTransaction,
	createTransactionFee,
	decodePlainMessage,
	decryptMessage,
	encodeDelegatedHarvestingMessage,
	encodePlainMessage,
	encryptMessage,
	getMessageKind,
	getUnresolvedIdsFromTransactions,
	isAggregateTransaction,
	isHarvestingServiceTransaction,
	isIncomingTransaction,
	isOutgoingTransaction,
	isTransactionAwaitingSignatureByAccount,
	normalizeTransactionHash,
	removeAllowedTransactions,
	removeBlockedTransactions,
	signTransaction,
	signTransactionBundle,
	transactionToPayload
} from '../../src/utils';
import { networkProperties } from '../__fixtures__/local/network';
import { payloads } from '../__fixtures__/local/payloads';
import { walletTransactions } from '../__fixtures__/local/transactions';
import { currentAccount, walletStorageAccounts } from '../__fixtures__/local/wallet';
import { models } from 'symbol-sdk/symbol';
import { TransactionBundle } from 'wallet-common-core';

const DELEGATED_HARVESTING_MESSAGE_TYPE = 254;
const UNKNOWN_MESSAGE_TYPE = 3;
const ACCOUNT_KEY_LINK_TRANSACTION_TYPE = 16716;
const VRF_KEY_LINK_TRANSACTION_TYPE = 16963;
const NODE_KEY_LINK_TRANSACTION_TYPE = 16972;
const TRANSFER_TRANSACTION_TYPE = 16724;
const AGGREGATE_COMPLETE_TRANSACTION_TYPE = 16705;
const AGGREGATE_BONDED_TRANSACTION_TYPE = 16961;
const MULTISIG_ACCOUNT_TRANSACTION_TYPE = 16725;

const runIsAggregateTransactionTest = (transaction, expectedResult) => {
	// Act:
	const result = isAggregateTransaction(transaction);

	// Assert:
	expect(result).toBe(expectedResult);
};

describe('utils/transaction', () => {
	describe('isAggregateTransaction', () => {
		it('returns true for AGGREGATE_BONDED transaction', () => {
			// Arrange:
			const transaction = { type: TransactionType.AGGREGATE_BONDED };
			const expectedResult = true;

			// Act & Assert:
			runIsAggregateTransactionTest(transaction, expectedResult);
		});

		it('returns true for AGGREGATE_COMPLETE transaction', () => {
			// Arrange:
			const transaction = { type: AGGREGATE_COMPLETE_TRANSACTION_TYPE };
			const expectedResult = true;

			// Act & Assert:
			runIsAggregateTransactionTest(transaction, expectedResult);
		});

		it('returns true for aggregate Symbol transaction object', () => {
			// Arrange:
			const transaction = { type: models.TransactionType.AGGREGATE_COMPLETE };
			const expectedResult = true;

			// Act & Assert:
			runIsAggregateTransactionTest(transaction, expectedResult);
		});

		it('returns false for non-aggregate transactions', () => {
			// Arrange:
			const transaction = { type: TransactionType.TRANSFER };
			const expectedResult = false;

			// Act & Assert:
			runIsAggregateTransactionTest(transaction, expectedResult);
		});
	});

	describe('isHarvestingServiceTransaction', () => {
		const runIsHarvestingServiceTransactionTest = (transaction, expectedResult) => {
			// Act:
			const result = isHarvestingServiceTransaction(transaction);

			// Assert:
			expect(result).toBe(expectedResult);
		};
		const createAggregateTransactionMock = (type, innerTransactions) => ({
			type,
			innerTransactions
		});
		const createKeyLinkTransactionMock = type => ({ type });
		const createHarvestingRequestTransactionMock = () => ({
			type: TRANSFER_TRANSACTION_TYPE,
			message: { type: DELEGATED_HARVESTING_MESSAGE_TYPE }
		});
		const createTransferTransactionMock = () => ({
			type: TRANSFER_TRANSACTION_TYPE,
			message: { type: 0 }
		});
		const createMultisigAccountTransactionMock = () => ({
			type: MULTISIG_ACCOUNT_TRANSACTION_TYPE
		});

		const keyLinkTransactionsTypes = [ACCOUNT_KEY_LINK_TRANSACTION_TYPE, VRF_KEY_LINK_TRANSACTION_TYPE, NODE_KEY_LINK_TRANSACTION_TYPE];

		it('returns true when aggregate has all key link and harvesting request inner transactions', () => {
			// Arrange:
			const transaction = createAggregateTransactionMock(AGGREGATE_COMPLETE_TRANSACTION_TYPE, [
				...keyLinkTransactionsTypes.map(createKeyLinkTransactionMock),
				createHarvestingRequestTransactionMock()
			]);
			const expectedResult = true;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});

		it('returns true aggregate has a key link inner transaction', () => {
			// Arrange:
			const transaction = createAggregateTransactionMock(AGGREGATE_COMPLETE_TRANSACTION_TYPE, [
				createKeyLinkTransactionMock(ACCOUNT_KEY_LINK_TRANSACTION_TYPE)
			]);
			const expectedResult = true;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});

		it('returns true aggregate has a harvesting request inner transaction', () => {
			// Arrange:
			const transaction = createAggregateTransactionMock(AGGREGATE_COMPLETE_TRANSACTION_TYPE, [
				createHarvestingRequestTransactionMock()
			]);
			const expectedResult = true;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});

		it('return true when aggregate transaction is bonded', () => {
			// Arrange:
			const transaction = createAggregateTransactionMock(AGGREGATE_BONDED_TRANSACTION_TYPE, [
				createKeyLinkTransactionMock(ACCOUNT_KEY_LINK_TRANSACTION_TYPE)
			]);
			const expectedResult = true;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});

		it('returns false when aggregate has no key link or harvesting request inner transactions', () => {
			// Arrange:
			const transaction = createAggregateTransactionMock(AGGREGATE_COMPLETE_TRANSACTION_TYPE, []);
			const expectedResult = false;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});

		it('returns false when transfer transaction does not contain request message', () => {
			// Arrange:
			const transaction = createAggregateTransactionMock(AGGREGATE_COMPLETE_TRANSACTION_TYPE, [
				createKeyLinkTransactionMock(ACCOUNT_KEY_LINK_TRANSACTION_TYPE),
				createTransferTransactionMock()
			]);
			const expectedResult = false;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});

		it('returns false when unrelated inner transaction is present', () => {
			// Arrange:
			const transaction = createAggregateTransactionMock(AGGREGATE_COMPLETE_TRANSACTION_TYPE, [
				createKeyLinkTransactionMock(ACCOUNT_KEY_LINK_TRANSACTION_TYPE),
				createMultisigAccountTransactionMock()
			]);
			const expectedResult = false;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});

		it('returns false when transaction is not an aggregate', () => {
			// Arrange:
			const transaction = createTransferTransactionMock();
			const expectedResult = false;

			// Act & Assert:
			runIsHarvestingServiceTransactionTest(transaction, expectedResult);
		});
	});

	describe('isTransactionAwaitingSignatureByAccount', () => {
		const runIsTransactionAwaitingSignatureByAccountTest = (transaction, options, expectedResult) => {
			// Act:
			const result = isTransactionAwaitingSignatureByAccount(transaction, currentAccount, options);

			// Assert:
			expect(result).toBe(expectedResult);
		};

		it('returns true when transaction does not contain current account public key', () => {
			// Arrange:
			const transaction = {
				type: AGGREGATE_BONDED_TRANSACTION_TYPE,
				signerPublicKey: 'another-public-key',
				cosignatures: []
			};
			const options = {};
			const expectedResult = true;

			// Act & Assert:
			runIsTransactionAwaitingSignatureByAccountTest(transaction, options, expectedResult);
		});

		it('returns false when transaction signed by account public key', () => {
			// Arrange:
			const transaction = {
				type: AGGREGATE_BONDED_TRANSACTION_TYPE,
				signerPublicKey: currentAccount.publicKey,
				cosignatures: []
			};
			const options = {};
			const expectedResult = false;

			// Act & Assert:
			runIsTransactionAwaitingSignatureByAccountTest(transaction, options, expectedResult);
		});

		it('returns false when transaction cosigned by account public key', () => {
			// Arrange:
			const transaction = {
				type: AGGREGATE_BONDED_TRANSACTION_TYPE,
				signerPublicKey: 'another-public-key',
				cosignatures: [{ signerPublicKey: currentAccount.publicKey }]
			};
			const options = {};
			const expectedResult = false;

			// Act & Assert:
			runIsTransactionAwaitingSignatureByAccountTest(transaction, options, expectedResult);
		});

		it('returns false when current account is multisig', () => {
			// Arrange: not signed by the current account, but a multisig account never signs
			const transaction = {
				type: AGGREGATE_BONDED_TRANSACTION_TYPE,
				signerPublicKey: 'another-public-key',
				cosignatures: []
			};
			const options = { isCurrentAccountMultisig: true };
			const expectedResult = false;

			// Act & Assert:
			runIsTransactionAwaitingSignatureByAccountTest(transaction, options, expectedResult);
		});

		it('returns true when current account is explicitly not multisig', () => {
			// Arrange:
			const transaction = {
				type: AGGREGATE_BONDED_TRANSACTION_TYPE,
				signerPublicKey: 'another-public-key',
				cosignatures: []
			};
			const options = { isCurrentAccountMultisig: false };
			const expectedResult = true;

			// Act & Assert:
			runIsTransactionAwaitingSignatureByAccountTest(transaction, options, expectedResult);
		});
	});

	describe('transactionToPayload', () => {
		it('returns the transaction payload', () => {
			// Arrange:
			const transaction = walletTransactions[0];
			const expectedResult = payloads[0].payload;

			// Act:
			const result = transactionToPayload(transaction, networkProperties.networkIdentifier);

			// Assert:
			expect(result).toBe(expectedResult);
		});
	});

	describe('isOutgoingTransaction', () => {
		it('returns true when signerAddress matches current account address', () => {
			// Arrange:
			const transaction = { signerAddress: currentAccount.address };
			const expectedResult = true;

			// Act:
			const result = isOutgoingTransaction(transaction, currentAccount);

			// Assert:
			expect(result).toBe(expectedResult);
		});

		it('returns false when signerAddress does not match current account address', () => {
			// Arrange:
			const transaction = { signerAddress: 'another-address' };
			const expectedResult = false;

			// Act:
			const result = isOutgoingTransaction(transaction, currentAccount);

			// Assert:
			expect(result).toBe(expectedResult);
		});
	});

	describe('isIncomingTransaction', () => {
		it('returns true when recipientAddress matches current account address', () => {
			// Arrange:
			const transaction = { recipientAddress: currentAccount.address };
			const expectedResult = true;

			// Act:
			const result = isIncomingTransaction(transaction, currentAccount);

			// Assert:
			expect(result).toBe(expectedResult);
		});

		it('returns false when recipientAddress does not match current account address', () => {
			// Arrange:
			const transaction = { recipientAddress: 'another-address' };
			const expectedResult = false;

			// Act:
			const result = isIncomingTransaction(transaction, currentAccount);

			// Assert:
			expect(result).toBe(expectedResult);
		});
	});

	describe('encodePlainMessage', () => {
		it('returns the encoded message', () => {
			// Arrange:
			const message = 'hello';
			const expectedResult = '0068656c6c6f';

			// Act:
			const result = encodePlainMessage(message);

			// Assert:
			expect(result).toBe(expectedResult);
		});
	});

	describe('decodePlainMessage', () => {
		it('returns the decoded message', () => {
			// Arrange:
			const message = '0068656c6c6f';
			const expectedResult = 'hello';

			// Act:
			const result = decodePlainMessage(message);

			// Assert:
			expect(result).toBe(expectedResult);
		});
	});

	describe('getMessageKind', () => {
		const runGetMessageKindTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = getMessageKind(config.type);

				// Assert:
				expect(result).toBe(expected.kind);
			});
		};

		const getMessageKindTests = [
			{
				description: 'returns plain for the plain text type',
				config: { type: MessageType.PlainText },
				expected: { kind: MessageKind.PLAIN }
			},
			{
				description: 'returns encrypted for the encrypted text type',
				config: { type: MessageType.EncryptedText },
				expected: { kind: MessageKind.ENCRYPTED }
			},
			{
				description: 'returns raw for the delegated harvesting type',
				config: { type: DELEGATED_HARVESTING_MESSAGE_TYPE },
				expected: { kind: MessageKind.RAW }
			},
			{
				description: 'returns raw for an unknown type',
				config: { type: UNKNOWN_MESSAGE_TYPE },
				expected: { kind: MessageKind.RAW }
			}
		];

		getMessageKindTests.forEach(test => runGetMessageKindTest(test.description, test.config, test.expected));
	});

	describe('encodeDelegatedHarvestingMessage', () => {
		it('returns message with delegation marker and correct size', () => {
			// Arrange:
			const remoteAccount = walletStorageAccounts.testnet[1];
			const vrfAccount = walletStorageAccounts.testnet[2];
			const nodeAccount = walletStorageAccounts.testnet[3];
			const expectedStringLength = 264;
			const expectedDelegationMarker = 'fe2a8061577301e2';

			// Act:
			const result = encodeDelegatedHarvestingMessage(
				nodeAccount.publicKey,
				remoteAccount.privateKey,
				vrfAccount.privateKey
			);

			// Assert:
			expect(result.length).toBe(expectedStringLength);
			expect(result).toContain(expectedDelegationMarker);
		});
	});

	describe('encryptMessage', () => {
		it('returns the encrypted message which can be decrypted', () => {
			// Arrange:
			const initialMessage = 'hello';
			const { privateKey } = walletStorageAccounts.testnet[0];
			const recipientPublicKey = walletStorageAccounts.testnet[1].publicKey;
			const expectedEncryptedMessageLength = 134;

			// Act:
			const encryptedMessage = encryptMessage(initialMessage, recipientPublicKey, privateKey);
			const decryptedMessage = decryptMessage(encryptedMessage, recipientPublicKey, privateKey);

			// Assert:
			expect(decryptedMessage).toBe(initialMessage);
			expect(encryptedMessage.length).toBe(expectedEncryptedMessageLength);
		});
	});

	describe('decryptMessage', () => {
		it('returns the decrypted message', () => {
			// Arrange:
			// eslint-disable-next-line max-len
			const message = '01413938394435433444434445383237343344313644384332443537383033443235383443363738394434423232323332394445424435464439424238353034354531';
			const { privateKey } = walletStorageAccounts.testnet[1];
			const senderPublicKey = walletStorageAccounts.testnet[0].publicKey;
			const expectedResult = 'hello';

			// Act:
			const result = decryptMessage(message, senderPublicKey, privateKey);

			// Assert:
			expect(result).toBe(expectedResult);
		});
	});

	describe('removeBlockedTransactions', () => {
		it('returns the transactions without blocked signers', () => {
			// Arrange:
			const transactions = [
				{ signerAddress: walletStorageAccounts.testnet[0].address },
				{ signerAddress: walletStorageAccounts.testnet[1].address },
				{ signerAddress: walletStorageAccounts.testnet[2].address }
			];
			const blacklist = [
				{ address: walletStorageAccounts.testnet[0].address },
				{ address: walletStorageAccounts.testnet[2].address }
			];
			const expectedResult = [{ signerAddress: walletStorageAccounts.testnet[1].address }];

			// Act:
			const result = removeBlockedTransactions(transactions, blacklist);

			// Assert:
			expect(result).toStrictEqual(expectedResult);
		});
	});

	describe('removeAllowedTransactions', () => {
		it('returns the transactions with only blocked signers', () => {
			// Arrange:
			const transactions = [
				{ signerAddress: walletStorageAccounts.testnet[0].address },
				{ signerAddress: walletStorageAccounts.testnet[1].address },
				{ signerAddress: walletStorageAccounts.testnet[2].address }
			];
			const blacklist = [
				{ address: walletStorageAccounts.testnet[0].address },
				{ address: walletStorageAccounts.testnet[2].address }
			];
			const expectedResult = [
				{ signerAddress: walletStorageAccounts.testnet[0].address },
				{ signerAddress: walletStorageAccounts.testnet[2].address }
			];

			// Act:
			const result = removeAllowedTransactions(transactions, blacklist);

			// Assert:
			expect(result).toStrictEqual(expectedResult);
		});
	});

	describe('signTransaction', () => {
		it('returns the signed transaction', () => {
			// Arrange:
			const transaction = walletTransactions[0];
			const { privateKey } = walletStorageAccounts.testnet[0];
			const expectedResult = {
				hash: 'ABAFE8D420F27E5A585F56FCFD8D6EF9A59880048A9231DCEDAFD4C7668AAEBC',
				dto: {
					// eslint-disable-next-line max-len
					payload: '9800000000000000A85FB6F06D6C7ADAE83E4B7CFAB3C854BC70CA377E84C7C0F241CFD269C1EF0F59C4A40C94AEE2B1F3294AC06D5EF00B0A0E2A80A4E597DDB12106D19CA0E900F9214C919AB21E14385107FE17E1BE6B95D8598C8BD1413B951D65D76ABA1A6C0000000001984E41603B000000000000856F97F603000000805101000000000020E8450346A9269B0006746573742D2D'
				}
			};

			// Act:
			const result = signTransaction(networkProperties.networkIdentifier, transaction, privateKey);

			// Assert:
			expect(result).toStrictEqual(expectedResult);
		});

	});

	describe('cosignTransaction', () => {
		it('returns the signed transaction', () => {
			// Arrange:
			const transaction = walletTransactions[0];
			const currentAccount = walletStorageAccounts.testnet[0];
			const { privateKey } = currentAccount;
			const expectedResult = {
				hash: '038702AB2048D560E5379A55C89DB48E08841FF1CB84DC2C51FFBC5D79ECBC2A',
				dto: {
					// eslint-disable-next-line max-len
					signature: '4F756FD677032110A73F8E02E165F52AF2F5D8E4F208668C6A215D561C7EEF8F02CC703BBFA6C3F9454665E4BB0F3AA5FD8AE8958DD034CFB9EF6F9732B2FE0A',
					signerPublicKey: currentAccount.publicKey,
					parentHash: transaction.hash,
					version: '0'
				}
			};

			// Act:
			const result = cosignTransaction(networkProperties, transaction, privateKey);

			// Assert:
			expect(result).toStrictEqual(expectedResult);
		});
	});

	describe('signTransactionBundle', () => {
		const signerAccount = walletStorageAccounts.testnet[0];
		const cosignerAccount = walletStorageAccounts.testnet[1];

		// Fixed deadlines (computed for a known reference point, independent of system time)
		const HASH_LOCK_DEADLINE = { timestamp: 1_700_007_200_000, adjusted: 32_756_733_000 };
		const AGGREGATE_BONDED_DEADLINE = { timestamp: 1_700_172_800_000, adjusted: 32_922_333_000 };

		const createMultisigBundle = bundleType => {
			const innerTransfer = {
				type: TransactionType.TRANSFER,
				signerPublicKey: signerAccount.publicKey,
				recipientAddress: cosignerAccount.address,
				tokens: []
			};
			const hashLockTx = {
				type: TransactionType.HASH_LOCK,
				signerPublicKey: signerAccount.publicKey,
				signerAddress: signerAccount.address,
				token: {
					id: networkProperties.networkCurrency.id,
					amount: HASH_LOCK_AMOUNT,
					divisibility: networkProperties.networkCurrency.divisibility
				},
				lockedAmount: HASH_LOCK_AMOUNT,
				duration: HASH_LOCK_DURATION,
				fee: createTransactionFee(networkProperties, '0'),
				deadline: HASH_LOCK_DEADLINE,
				aggregateHash: EMPTY_AGGREGATE_HASH
			};
			const aggregateBondedTx = {
				type: TransactionType.AGGREGATE_BONDED,
				innerTransactions: [innerTransfer],
				signerPublicKey: signerAccount.publicKey,
				signerAddress: signerAccount.address,
				fee: createTransactionFee(networkProperties, '0'),
				deadline: AGGREGATE_BONDED_DEADLINE
			};

			return new TransactionBundle([hashLockTx, aggregateBondedTx], { type: bundleType });
		};

		it('signs each transaction for non-multisig bundle', () => {
			// Arrange:
			const metadata = { type: TransactionBundleType.DEFAULT };
			const bundle = new TransactionBundle([walletTransactions[0]], metadata);

			// Act:
			const result = signTransactionBundle(networkProperties.networkIdentifier, bundle, signerAccount.privateKey);

			// Assert:
			expect(result).toBeInstanceOf(TransactionBundle);
			expect(result.metadata).toStrictEqual(metadata);
			expect(result.transactions).toHaveLength(1);
			expect(result.transactions[0]).toHaveProperty('hash');
			expect(result.transactions[0]).toHaveProperty('dto.payload');
		});

		const multisigBundleCases = [
			{
				description: 'signs hashLock and aggregateBonded transactions for MULTISIG_TRANSFER bundle',
				bundleType: TransactionBundleType.MULTISIG_TRANSFER
			},
			{
				description: 'signs hashLock and aggregateBonded transactions for MULTISIG_ACCOUNT_MODIFICATION bundle',
				bundleType: TransactionBundleType.MULTISIG_ACCOUNT_MODIFICATION
			},
			{
				description: 'signs hashLock and aggregateBonded transactions for MULTISIG_DELEGATED_HARVESTING bundle',
				bundleType: TransactionBundleType.MULTISIG_DELEGATED_HARVESTING
			}
		];

		const runSignTransactionBundleMultisigTest = (description, config) => {
			it(description, () => {
				// Arrange:
				const { bundleType } = config;
				const bundle = createMultisigBundle(bundleType);

				// Act:
				const result = signTransactionBundle(
					networkProperties.networkIdentifier,
					bundle,
					signerAccount.privateKey
				);

				// Assert:
				expect(result).toBeInstanceOf(TransactionBundle);
				expect(result.metadata).toStrictEqual({ type: bundleType });
				expect(result.transactions).toHaveLength(2);
				const [signedHashLock, signedAggregateBonded] = result.transactions;
				expect(signedHashLock).toHaveProperty('hash');
				expect(signedHashLock).toHaveProperty('dto.payload');
				expect(signedAggregateBonded).toHaveProperty('hash');
				expect(signedAggregateBonded).toHaveProperty('dto.payload');
				expect(signedHashLock.dto.payload).toContain(signedAggregateBonded.hash);
			});
		};

		multisigBundleCases.forEach(({ description, ...config }) => runSignTransactionBundleMultisigTest(description, config));
	});

	describe('calculateTransactionSize', () => {
		it('returns Symbol transaction size for a mapped transaction', () => {
			// Arrange:
			const transaction = walletTransactions[0];
			const { networkIdentifier } = networkProperties;
			const expectedSize = 152;

			// Act:
			const result = calculateTransactionSize(networkIdentifier, transaction);

			// Assert:
			expect(result).toBe(expectedSize);
		});
	});

	describe('calculateTransactionFees', () => {
		it('computes fast, medium, and slow fees from size and network properties', () => {
			// Arrange:
			const expectedFees = {
				fast: '0.0304',
				medium: '0.02508',
				slow: '0.02052'
			};
			const transactionSize = 152;

			// Act:
			const result = calculateTransactionFees(networkProperties, transactionSize);

			// Assert:
			expect(result).toEqual(expectedFees);
		});
	});

	describe('calculateEffectiveFee', () => {
		const runCalculateEffectiveFeeTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = calculateEffectiveFee(config.size, config.feeMultiplier);

				// Assert:
				expect(result).toBe(expected.fee);
			});
		};

		const calculateEffectiveFeeTests = [
			{
				description: 'returns the transaction size multiplied by the block fee multiplier',
				config: { size: 176, feeMultiplier: 166 },
				expected: { fee: '29216' }
			},
			{
				description: 'returns zero when the block fee multiplier is zero',
				config: { size: 176, feeMultiplier: 0 },
				expected: { fee: '0' }
			},
			{
				description: 'keeps precision when the charged fee exceeds the safe integer range',
				config: { size: 4294967295, feeMultiplier: 4294967295 },
				expected: { fee: '18446744065119617025' }
			}
		];

		calculateEffectiveFeeTests.forEach(({ description, config, expected }) =>
			runCalculateEffectiveFeeTest(description, config, expected));
	});

	describe('calculateReservedAmounts', () => {
		const otherAccount = walletStorageAccounts.testnet[1];

		const runCalculateReservedAmountsTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = calculateReservedAmounts(config.transactions, config.fees);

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
					]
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
					]
				},
				expected: { reservedAmounts: { [currentAccount.address]: '0.1', [otherAccount.address]: '0.2' } }
			},
			{
				description: 'adds the locked amount for the signer of a hash lock transaction',
				config: {
					transactions: [
						{ type: TransactionType.HASH_LOCK, signerAddress: currentAccount.address, token: { amount: '10' } }
					],
					fees: [createTransactionFee(networkProperties, '0.1')]
				},
				expected: { reservedAmounts: { [currentAccount.address]: '10.1' } }
			}
		];

		calculateReservedAmountsTests.forEach(test =>
			runCalculateReservedAmountsTest(test.description, test.config, test.expected));
	});

	describe('getUnresolvedIdsFromTransactions', () => {
		const createBaseConfig = (overrides = {}) => ({
			mapNamespaceId: id => `ns:${id}`,
			mapAddressAlias: alias => `ns:${alias}`,
			mapTokenId: id => `mosaic:${id}`,
			mapTransactionType: type => type,
			getBodyFromTransaction: tx => tx.transaction,
			getTransactionLocation: tx =>
				tx.meta?.height !== undefined
					? { 
						height: tx.meta.height, 
						primaryId: (tx.meta.index ?? 0) + 1, 
						secondaryId: 0 
					}
					: undefined,
			isAddressAlias: address => address.startsWith('alias.'),
			isTokenAlias: id => id.startsWith('alias.'),
			fieldsMap: {},
			...overrides
		});
		
		const runUnresolvedIdsExtractionTests = (transactions, config, expected) => {
			// Act:
			const result = getUnresolvedIdsFromTransactions(transactions, config);

			// Assert:
			expect(result).toStrictEqual(expected);
		};

		it('extracts tokenIds and avoids duplications', () => {
			// Arrange:
			const transactions = [
				{
					meta: { height: '10', index: 0 },
					transaction: {
						type: 16724,
						fee: { mosaicId: 'AAA' },
						mosaics: ['BBB', { id: 'CCC' }]
					}
				},
				{
					meta: { height: '11', index: 0 },
					transaction: {
						type: 16724,
						fee: { mosaicId: 'AAA' },
						mosaics: [{ mosaicId: 'BBB' }, 'DDD'] 
					}
				},
				{
					meta: { height: '12', index: 0 },
					transaction: {
						type: 16724,
						mosaics: ['DDD']
					}
				}
			];
			const config = createBaseConfig({
				fieldsMap: {
					16724: { 
						mosaic: ['fee'], 
						mosaicArray: ['mosaics'] 
					}
				}
			});
			const expected = {
				tokenIds: ['mosaic:AAA', 'mosaic:BBB', 'mosaic:CCC', 'mosaic:DDD'],
				namespaceIds: [],
				addressAliasLocators: [],
				tokenAliasLocators: []
			};

			// Act & Assert:
			runUnresolvedIdsExtractionTests(transactions, config, expected);
		});

		it('extracts namespaceIds and avoids duplications', () => {
			// Arrange:
			const transactions = [
				{
					meta: { height: '20', index: 0 },
					transaction: {
						type: 16724,
						recipientNamespaceId: 'ns1',
						anotherNamespace: 'ns2'
					}
				},
				{
					meta: { height: '21', index: 0 },
					transaction: {
						type: 16724,
						recipientNamespaceId: 'ns1',
						anotherNamespace: 'ns3'
					}
				}
			];
			const config = createBaseConfig({
				fieldsMap: {
					16724: { namespace: ['recipientNamespaceId', 'anotherNamespace'] }
				}
			});
			const expected = {
				tokenIds: [],
				namespaceIds: ['ns:ns1', 'ns:ns2', 'ns:ns3'],
				addressAliasLocators: [],
				tokenAliasLocators: []
			};

			// Act & Assert:
			runUnresolvedIdsExtractionTests(transactions, config, expected);
		});

		it('extracts unresolved addresses without location and avoids duplications', () => {
			// Arrange:
			const transactions = [
				{
					transaction: {
						type: 16724,
						recipientAddress: 'alias.one',
						cosigners: ['ADDR-REAL-1', 'alias.two', 'alias.two'] 
					}
				},
				{
					transaction: {
						type: 16724,
						recipientAddress: 'alias.one',
						cosigners: ['alias.two'] 
					}
				}
			];
			const config = createBaseConfig({
				getTransactionLocation: () => undefined,
				fieldsMap: {
					16724: { 
						address: ['recipientAddress'], 
						addressArray: ['cosigners'] 
					}
				}
			});
			const expected = {
				tokenIds: [],
				namespaceIds: [],
				addressAliasLocators: [
					{ 
						namespaceId: 'ns:alias.one' 
					},
					{ 
						namespaceId: 'ns:alias.two' 
					}
				],
				tokenAliasLocators: []
			};

			// Act & Assert:
			runUnresolvedIdsExtractionTests(transactions, config, expected);
		});

		it('extracts unresolved addresses with location and avoids duplications (different and same height/ids)', () => {
			// Arrange:
			const aggregateWithDuplicates = {
				meta: { height: '100', index: 5 },
				transaction: {
					type: 16705,
					transactions: [
						{
							meta: { height: '100', index: 1 },
							transaction: { 
								type: 16724, 
								recipientAddress: 'alias.loc' 
							}
						},
						{
							meta: { height: '100', index: 1 },
							transaction: { 
								type: 16724, 
								recipientAddress: 'alias.loc' 
							}
						},
						{
							meta: { height: '100', index: 2 },
							transaction: { 
								type: 16724, 
								recipientAddress: 'alias.loc' 
							}
						}
					]
				}
			};
			const sameComboDuplicate = {
				meta: { height: '100', index: 5 },
				transaction: { 
					type: 16724, 
					recipientAddress: 'alias.simple' 
				}
			};
			const sameComboDuplicate2 = {
				meta: { height: '100', index: 5 },
				transaction: { 
					type: 16724, 
					recipientAddress: 'alias.simple' 
				}
			};
			const differentHeight = {
				meta: { height: '101', index: 5 },
				transaction: { 
					type: 16724, 
					recipientAddress: 'alias.simple' 
				}
			};
			const transactions = [aggregateWithDuplicates, sameComboDuplicate, sameComboDuplicate2, differentHeight];

			const config = createBaseConfig({
				fieldsMap: {
					16724: { address: ['recipientAddress'] }
				}
			});
			const expected = {
				tokenIds: [],
				namespaceIds: [],
				addressAliasLocators: [
					{ 
						namespaceId: 'ns:alias.loc', 
						location: { height: '100', primaryId: 6, secondaryId: 2 } 
					},
					{ 
						namespaceId: 'ns:alias.loc', 
						location: { height: '100', primaryId: 6, secondaryId: 3 } 
					},
					{ 
						namespaceId: 'ns:alias.simple', 
						location: { height: '100', primaryId: 6, secondaryId: 0 } 
					},
					{ 
						namespaceId: 'ns:alias.simple', 
						location: { height: '101', primaryId: 6, secondaryId: 0 } 
					}
				],
				tokenAliasLocators: []
			};

			// Act & Assert:
			runUnresolvedIdsExtractionTests(transactions, config, expected);
		});
	});

	describe('normalizeTransactionHash', () => {
		it('converts lowercase hash to uppercase', () => {
			// Arrange:
			const hash = 'a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2';
			const expectedResult = 'A1B2C3D4E5F6A1B2C3D4E5F6A1B2C3D4E5F6A1B2C3D4E5F6A1B2C3D4E5F6A1B2';

			// Act:
			const result = normalizeTransactionHash(hash);

			// Assert:
			expect(result).toBe(expectedResult);
		});

		it('returns already uppercase hash unchanged', () => {
			// Arrange:
			const hash = 'A1B2C3D4E5F6A1B2C3D4E5F6A1B2C3D4E5F6A1B2C3D4E5F6A1B2C3D4E5F6A1B2';

			// Act:
			const result = normalizeTransactionHash(hash);

			// Assert:
			expect(result).toBe(hash);
		});

		it('throws TypeError when hash is not a string', () => {
			// Act & Assert:
			expect(() => normalizeTransactionHash(123)).toThrow(TypeError);
			expect(() => normalizeTransactionHash(null)).toThrow(TypeError);
			expect(() => normalizeTransactionHash(undefined)).toThrow(TypeError);
		});
	});
});
