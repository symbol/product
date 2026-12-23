import {
	EMPTY_AGGREGATE_HASH,
	HASH_LOCK_AMOUNT,
	HASH_LOCK_DURATION,
	MULTISIG_TRANSACTION_DEADLINE_HOURS,
	MosaicSupplyChangeAction,
	MosaicSupplyChangeActionMessage,
	SINGLE_TRANSACTION_DEADLINE_HOURS,
	TransactionBundleType,
	TransactionType
} from '../../src/constants';
import { MosaicModule } from '../../src/modules/MosaicModule';
import {
	addressFromPublicKey,
	calculateTransactionSize,
	createDeadline,
	createTransactionFee,
	createTransactionFeeTiers,
	mosaicIdFromNonce
} from '../../src/utils';
import { networkProperties } from '../__fixtures__/local/network';
import { supplyMutableToken, tokenInfos, tokenOwners } from '../__fixtures__/local/token';
import { currentAccount, walletStorageAccounts } from '../__fixtures__/local/wallet';
import { expect, jest } from '@jest/globals';
import { TransactionBundle, relativeToAbsoluteAmount } from 'wallet-common-core';

const multisigAccount = walletStorageAccounts.testnet[1];
const holderAccount = walletStorageAccounts.testnet[2];
const token = supplyMutableToken;
const fixedNowMilliseconds = 1_700_000_000_000;

// A mosaic action is performed on behalf of a multisig account when the sender public key differs from the current account.
const sender = {
	currentAccount: { publicKey: currentAccount.publicKey, isMultisig: false },
	multisigAccount: { publicKey: multisigAccount.publicKey, isMultisig: true }
};

const defaultFee = createTransactionFee(networkProperties, '0');
const singleDeadline = () => createDeadline(SINGLE_TRANSACTION_DEADLINE_HOURS, networkProperties.epochAdjustment);
const multisigDeadline = () => createDeadline(MULTISIG_TRANSACTION_DEADLINE_HOURS, networkProperties.epochAdjustment);
const resolveSenderAddress = publicKey => addressFromPublicKey(publicKey, networkProperties.networkIdentifier);

const withSender = (options, senderContext) =>
	(senderContext.isMultisig ? { ...options, senderPublicKey: senderContext.publicKey } : options);

const expectBundlesEqual = (result, expectedResult) => expect(result.toJSON()).toStrictEqual(expectedResult.toJSON());

const buildMultisigBundle = (innerTransactions, bundleType) => {
	const hashLock = {
		type: TransactionType.HASH_LOCK,
		signerPublicKey: currentAccount.publicKey,
		signerAddress: currentAccount.address,
		token: {
			id: networkProperties.networkCurrency.id,
			amount: HASH_LOCK_AMOUNT,
			divisibility: networkProperties.networkCurrency.divisibility
		},
		lockedAmount: HASH_LOCK_AMOUNT,
		duration: HASH_LOCK_DURATION,
		fee: defaultFee,
		deadline: singleDeadline(),
		aggregateHash: EMPTY_AGGREGATE_HASH
	};
	const aggregateBonded = {
		type: TransactionType.AGGREGATE_BONDED,
		innerTransactions,
		signerPublicKey: currentAccount.publicKey,
		signerAddress: currentAccount.address,
		fee: defaultFee,
		deadline: multisigDeadline()
	};

	return new TransactionBundle([hashLock, aggregateBonded], { type: bundleType });
};

const buildSingleAccountBundle = (transaction, bundleType) =>
	new TransactionBundle([{ ...transaction, deadline: singleDeadline(), fee: defaultFee }], { type: bundleType });

const buildAggregateCompleteBundle = (innerTransactions, bundleType) =>
	new TransactionBundle(
		[{
			type: TransactionType.AGGREGATE_COMPLETE,
			innerTransactions,
			signerPublicKey: currentAccount.publicKey,
			signerAddress: currentAccount.address,
			fee: defaultFee,
			deadline: singleDeadline()
		}],
		{ type: bundleType }
	);

// Reads the inner transactions from a result bundle: index 0 for aggregate complete, index 1 for aggregate bonded.
const extractInnerTransactions = (bundle, isMultisig) => bundle.transactions[isMultisig ? 1 : 0].innerTransactions;

describe('MosaicModule', () => {
	let mosaicModule;
	let api;
	let walletController;

	beforeEach(() => {
		jest.clearAllMocks();

		api = {
			token: {
				fetchCreatedTokens: jest.fn(),
				fetchTokenBalance: jest.fn(),
				fetchTokenOwners: jest.fn()
			}
		};

		walletController = {
			currentAccount,
			networkProperties,
			networkIdentifier: networkProperties.networkIdentifier
		};

		mosaicModule = new MosaicModule();
		mosaicModule.init({ walletController, api });

		// The transaction deadlines are derived from the current time, which is frozen to keep them predictable.
		jest.spyOn(Date, 'now').mockReturnValue(fixedNowMilliseconds);
	});

	afterEach(() => {
		jest.restoreAllMocks();
	});

	it('has correct static name', () => {
		// Assert:
		expect(MosaicModule.name).toBe('mosaic');
	});

	describe('createTransaction()', () => {
		const createOptions = {
			initialSupply: '1000',
			divisibility: 2,
			duration: 0,
			isSupplyMutable: true,
			isTransferable: true,
			isRestrictable: false,
			isRevokable: true
		};

		// The mosaic definition and the initial supply change, both signed by the sender and referencing the derived mosaic id.
		const buildExpectedInnerTransactions = (senderPublicKey, nonce) => {
			const signerAddress = resolveSenderAddress(senderPublicKey);
			const mosaicId = mosaicIdFromNonce(signerAddress, nonce);

			return [
				{
					type: TransactionType.MOSAIC_DEFINITION,
					signerPublicKey: senderPublicKey,
					signerAddress,
					tokenId: mosaicId,
					nonce,
					divisibility: createOptions.divisibility,
					duration: createOptions.duration,
					isSupplyMutable: createOptions.isSupplyMutable,
					isTransferable: createOptions.isTransferable,
					isRestrictable: createOptions.isRestrictable,
					isRevokable: createOptions.isRevokable
				},
				{
					type: TransactionType.MOSAIC_SUPPLY_CHANGE,
					signerPublicKey: senderPublicKey,
					signerAddress,
					tokenId: mosaicId,
					action: MosaicSupplyChangeActionMessage[MosaicSupplyChangeAction.Increase],
					delta: relativeToAbsoluteAmount(createOptions.initialSupply, createOptions.divisibility)
				}
			];
		};

		const runCreateTransactionTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				const options = withSender({ ...createOptions, nonce: config.nonce }, config.sender);

				// Act:
				const result = mosaicModule.createTransaction(options);

				// Assert: an omitted nonce is generated internally, so it is read back from the result.
				const innerTransactions = extractInnerTransactions(result, config.sender.isMultisig);
				const { nonce } = innerTransactions[0];
				expect(nonce).toStrictEqual(expected.nonce ?? expect.any(Number));

				const expectedInnerTransactions = buildExpectedInnerTransactions(config.sender.publicKey, nonce);
				const expectedResult = config.sender.isMultisig
					? buildMultisigBundle(expectedInnerTransactions, TransactionBundleType.MULTISIG_MOSAIC_CREATION)
					: buildAggregateCompleteBundle(expectedInnerTransactions, TransactionBundleType.MOSAIC_CREATION);
				expectBundlesEqual(result, expectedResult);
			});
		};

		const createTransactionTests = [
			{
				description: 'creates an aggregate complete bundle with definition and initial supply for the current account',
				config: { sender: sender.currentAccount },
				expected: {}
			},
			{
				description: 'creates an aggregate bonded and hash lock bundle for a multisig account',
				config: { sender: sender.multisigAccount },
				expected: {}
			},
			{
				description: 'uses the provided nonce instead of the generated fallback',
				config: { sender: sender.currentAccount, nonce: 1234567 },
				expected: { nonce: 1234567 }
			}
		];

		createTransactionTests.forEach(test => {
			runCreateTransactionTest(test.description, test.config, test.expected);
		});
	});

	describe('createSupplyChangeTransaction()', () => {
		const supplyChangeOptions = {
			mosaicId: token.id,
			divisibility: token.divisibility,
			delta: '5'
		};

		const runSupplyChangeTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				const options = withSender({ ...supplyChangeOptions, action: config.action }, config.sender);

				// Act:
				const result = mosaicModule.createSupplyChangeTransaction(options);

				// Assert:
				const expectedTransaction = {
					type: TransactionType.MOSAIC_SUPPLY_CHANGE,
					signerPublicKey: config.sender.publicKey,
					signerAddress: resolveSenderAddress(config.sender.publicKey),
					tokenId: supplyChangeOptions.mosaicId,
					action: expected.action,
					delta: relativeToAbsoluteAmount(supplyChangeOptions.delta, supplyChangeOptions.divisibility)
				};
				const expectedResult = config.sender.isMultisig
					? buildMultisigBundle([expectedTransaction], TransactionBundleType.MULTISIG_MOSAIC_SUPPLY_CHANGE)
					: buildSingleAccountBundle(expectedTransaction, TransactionBundleType.MOSAIC_SUPPLY_CHANGE);
				expectBundlesEqual(result, expectedResult);
			});
		};

		const supplyChangeTests = [
			{
				description: 'creates a supply increase transaction for the current account',
				config: { sender: sender.currentAccount, action: MosaicSupplyChangeAction.Increase },
				expected: { action: MosaicSupplyChangeActionMessage[MosaicSupplyChangeAction.Increase] }
			},
			{
				description: 'creates a supply decrease transaction for the current account',
				config: { sender: sender.currentAccount, action: MosaicSupplyChangeAction.Decrease },
				expected: { action: MosaicSupplyChangeActionMessage[MosaicSupplyChangeAction.Decrease] }
			},
			{
				description: 'creates an aggregate bonded and hash lock bundle for a multisig account',
				config: { sender: sender.multisigAccount, action: MosaicSupplyChangeAction.Decrease },
				expected: { action: MosaicSupplyChangeActionMessage[MosaicSupplyChangeAction.Decrease] }
			}
		];

		supplyChangeTests.forEach(test => {
			runSupplyChangeTest(test.description, test.config, test.expected);
		});
	});

	describe('createRevocationTransaction()', () => {
		const revocationOptions = {
			mosaicId: token.id,
			divisibility: token.divisibility,
			amount: '2.5',
			sourceAddress: holderAccount.address
		};

		const runRevocationTest = (description, config) => {
			it(description, () => {
				// Act:
				const result = mosaicModule.createRevocationTransaction(withSender(revocationOptions, config.sender));

				// Assert:
				const expectedTransaction = {
					type: TransactionType.MOSAIC_SUPPLY_REVOCATION,
					signerPublicKey: config.sender.publicKey,
					signerAddress: resolveSenderAddress(config.sender.publicKey),
					token: {
						id: revocationOptions.mosaicId,
						amount: revocationOptions.amount,
						divisibility: revocationOptions.divisibility
					},
					sourceAddress: revocationOptions.sourceAddress
				};
				const expectedResult = config.sender.isMultisig
					? buildMultisigBundle([expectedTransaction], TransactionBundleType.MULTISIG_MOSAIC_REVOCATION)
					: buildSingleAccountBundle(expectedTransaction, TransactionBundleType.MOSAIC_REVOCATION);
				expectBundlesEqual(result, expectedResult);
			});
		};

		const revocationTests = [
			{
				description: 'creates a revocation transaction for the current account',
				config: { sender: sender.currentAccount }
			},
			{
				description: 'creates an aggregate bonded and hash lock bundle for a multisig account',
				config: { sender: sender.multisigAccount }
			}
		];

		revocationTests.forEach(test => {
			runRevocationTest(test.description, test.config);
		});
	});

	describe('fetchAccountMosaics()', () => {
		const runFetchAccountMosaicsTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const accountTokenPage = { data: Object.values(tokenInfos), nextCursor: null };
				api.token.fetchCreatedTokens.mockResolvedValue(accountTokenPage);

				// Act:
				const result = await mosaicModule.fetchAccountMosaics(config.address, config.searchCriteria);

				// Assert:
				expect(api.token.fetchCreatedTokens).toHaveBeenCalledWith(
					networkProperties,
					expected.address,
					config.searchCriteria
				);
				expect(result).toBe(accountTokenPage);
			});
		};

		const fetchAccountMosaicsTests = [
			{
				description: 'fetches the mosaics created by the current account by default',
				config: {},
				expected: { address: currentAccount.address }
			},
			{
				description: 'fetches the mosaics created by a given account with search criteria',
				config: { address: holderAccount.address, searchCriteria: { cursor: '2', pageSize: 10 } },
				expected: { address: holderAccount.address }
			}
		];

		fetchAccountMosaicsTests.forEach(test => {
			runFetchAccountMosaicsTest(test.description, test.config, test.expected);
		});
	});

	describe('fetchMosaicOwners()', () => {
		const runFetchMosaicOwnersTest = (description, config) => {
			it(description, async () => {
				// Arrange:
				const tokenOwnerPage = { data: tokenOwners, nextCursor: null };
				api.token.fetchTokenOwners.mockResolvedValue(tokenOwnerPage);

				// Act:
				const result = await mosaicModule.fetchMosaicOwners(token.id, config.searchCriteria);

				// Assert:
				expect(api.token.fetchTokenOwners).toHaveBeenCalledWith(networkProperties, token.id, config.searchCriteria);
				expect(result).toBe(tokenOwnerPage);
			});
		};

		const fetchMosaicOwnersTests = [
			{
				description: 'fetches the accounts holding a mosaic',
				config: {}
			},
			{
				description: 'forwards the search criteria to the api layer',
				config: { searchCriteria: { cursor: '2', pageSize: 10 } }
			}
		];

		fetchMosaicOwnersTests.forEach(test => {
			runFetchMosaicOwnersTest(test.description, test.config);
		});
	});

	describe('fetchMosaicBalance()', () => {
		it('fetches the held amount of a single account', async () => {
			// Arrange:
			const [tokenOwner] = tokenOwners;
			api.token.fetchTokenBalance.mockResolvedValue(tokenOwner.amount);

			// Act:
			const result = await mosaicModule.fetchMosaicBalance(token.id, tokenOwner.address);

			// Assert:
			expect(api.token.fetchTokenBalance).toHaveBeenCalledWith(networkProperties, token.id, tokenOwner.address);
			expect(result).toBe(tokenOwner.amount);
		});
	});

	describe('calculateTransactionFees()', () => {
		const supplyChangeOptions = {
			mosaicId: token.id,
			divisibility: token.divisibility,
			delta: '5',
			action: MosaicSupplyChangeAction.Decrease
		};

		const createSupplyChangeBundle = senderContext =>
			mosaicModule.createSupplyChangeTransaction(withSender(supplyChangeOptions, senderContext));

		const runCalculateTransactionFeesTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const bundle = createSupplyChangeBundle(config.sender);

				// Act:
				const result = await mosaicModule.calculateTransactionFees(bundle);

				// Assert:
				const expectedResult = bundle.transactions.map(transaction =>
					createTransactionFeeTiers(
						networkProperties,
						calculateTransactionSize(networkProperties.networkIdentifier, transaction)
					));
				expect(result).toHaveLength(expected.transactionCount);
				expect(result).toStrictEqual(expectedResult);
			});
		};

		const calculateTransactionFeesTests = [
			{
				description: 'returns a fee tier entry for a single transaction bundle',
				config: { sender: sender.currentAccount },
				expected: { transactionCount: 1 }
			},
			{
				description: 'returns a fee tier entry for each transaction of a multisig bundle',
				config: { sender: sender.multisigAccount },
				expected: { transactionCount: 2 }
			}
		];

		calculateTransactionFeesTests.forEach(test => {
			runCalculateTransactionFeesTest(test.description, test.config, test.expected);
		});
	});
});
