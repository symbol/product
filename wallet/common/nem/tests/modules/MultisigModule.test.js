import { TransactionBundleType, TransactionType } from '../../src/constants';
import { MultisigModule } from '../../src/modules/MultisigModule';
import { createDeadline, createTransactionFee } from '../../src/utils';
import { accountInfo, notFoundAccountInfo } from '../__fixtures__/local/account';
import { networkProperties } from '../__fixtures__/local/network';
import { currentAccount, networkIdentifiers, walletStorageAccounts } from '../__fixtures__/local/wallet';
import { expect, jest } from '@jest/globals';
import { ControllerError, TransactionBundle } from 'wallet-common-core';

const cosignatory1 = walletStorageAccounts.testnet[1];
const cosignatory2 = walletStorageAccounts.testnet[2];
const cosignatory3 = walletStorageAccounts.testnet[3];

const multisigAccount = {
	address: walletStorageAccounts.testnet[4].address,
	publicKey: walletStorageAccounts.testnet[4].publicKey
};

const multisigAccountInfo = {
	address: multisigAccount.address,
	publicKey: multisigAccount.publicKey,
	isMultisig: true,
	cosignatories: [cosignatory1.address, cosignatory2.address],
	multisigAddresses: [],
	minApproval: 2,
	minApprovalRaw: 2
};

const createStoredMultisigAccounts = (networkIdentifier, address, accounts) => ({
	mainnet: {},
	testnet: {},
	[networkIdentifier]: { [address]: accounts }
});

describe('modules/MultisigModule', () => {
	let multisigModule;
	let api;
	let walletController;
	let persistentStorageInterface;
	let onStateChange;

	beforeEach(() => {
		api = {
			account: {
				fetchAccountInfo: jest.fn()
			}
		};

		walletController = {
			currentAccount,
			networkProperties,
			networkIdentifier: networkProperties.networkIdentifier
		};

		persistentStorageInterface = {
			getItem: jest.fn().mockResolvedValue(null),
			setItem: jest.fn().mockResolvedValue(undefined),
			removeItem: jest.fn().mockResolvedValue(undefined)
		};

		onStateChange = jest.fn();

		multisigModule = new MultisigModule();
		multisigModule.init({
			walletController,
			api,
			persistentStorageInterface,
			networkIdentifiers,
			onStateChange
		});

		multisigModule._persistentStorageRepository.getMultisigAccounts = jest.fn();
		multisigModule._persistentStorageRepository.setMultisigAccounts = jest.fn();
	});

	it('has correct static name', () => {
		// Assert:
		expect(MultisigModule.name).toBe('multisig');
	});

	describe('initial state', () => {
		it('multisigAccounts getter returns empty array initially', () => {
			// Assert:
			expect(multisigModule.multisigAccounts).toStrictEqual([]);
		});
	});

	describe('loadCache()', () => {
		it('loads multisig accounts from persistent storage', async () => {
			// Arrange:
			const storedMultisigAccounts = createStoredMultisigAccounts(
				'testnet',
				currentAccount.address,
				[multisigAccountInfo]
			);
			multisigModule._persistentStorageRepository.getMultisigAccounts.mockResolvedValue(storedMultisigAccounts);

			// Act:
			await multisigModule.loadCache();

			// Assert:
			expect(multisigModule._persistentStorageRepository.getMultisigAccounts).toHaveBeenCalled();
			expect(multisigModule.multisigAccounts).toStrictEqual([multisigAccountInfo]);
			expect(onStateChange).toHaveBeenCalled();
		});

		it('initializes with empty state when no cached data exists', async () => {
			// Arrange:
			multisigModule._persistentStorageRepository.getMultisigAccounts.mockResolvedValue(null);

			// Act:
			await multisigModule.loadCache();

			// Assert:
			expect(multisigModule.multisigAccounts).toStrictEqual([]);
			expect(onStateChange).toHaveBeenCalled();
		});
	});

	describe('clear()', () => {
		it('resets state to default', async () => {
			// Arrange:
			const storedMultisigAccounts = createStoredMultisigAccounts(
				'testnet',
				currentAccount.address,
				[multisigAccountInfo]
			);
			multisigModule._persistentStorageRepository.getMultisigAccounts.mockResolvedValue(storedMultisigAccounts);
			await multisigModule.loadCache();
			expect(multisigModule.multisigAccounts).toHaveLength(1);

			// Act:
			multisigModule.clear();

			// Assert:
			expect(multisigModule.multisigAccounts).toStrictEqual([]);
		});
	});

	describe('multisigAccounts getter', () => {
		it('returns empty array when no multisig accounts exist for current account', async () => {
			// Arrange:
			const storedMultisigAccounts = createStoredMultisigAccounts(
				'testnet',
				'DIFFERENT_ADDRESS',
				[multisigAccountInfo]
			);
			multisigModule._persistentStorageRepository.getMultisigAccounts.mockResolvedValue(storedMultisigAccounts);
			await multisigModule.loadCache();

			// Assert:
			expect(multisigModule.multisigAccounts).toStrictEqual([]);
		});
	});

	describe('fetchData()', () => {
		it('fetches and caches multisig account infos for current account', async () => {
			// Arrange:
			const currentAccountInfoWithMultisig = {
				...accountInfo,
				multisigAddresses: [multisigAccountInfo.address]
			};
			api.account.fetchAccountInfo
				.mockResolvedValueOnce(currentAccountInfoWithMultisig)
				.mockResolvedValueOnce(multisigAccountInfo);
			multisigModule._persistentStorageRepository.getMultisigAccounts.mockResolvedValue({ testnet: {}, mainnet: {} });

			// Act:
			const result = await multisigModule.fetchData();

			// Assert:
			expect(result).toStrictEqual([multisigAccountInfo]);
			expect(api.account.fetchAccountInfo).toHaveBeenCalledTimes(2);
			expect(api.account.fetchAccountInfo).toHaveBeenNthCalledWith(1, networkProperties, currentAccount.address);
			expect(api.account.fetchAccountInfo).toHaveBeenNthCalledWith(2, networkProperties, multisigAccountInfo.address);
			expect(multisigModule._persistentStorageRepository.setMultisigAccounts).toHaveBeenCalledWith({
				testnet: { [currentAccount.address]: [multisigAccountInfo] },
				mainnet: {}
			});
			expect(multisigModule.multisigAccounts).toStrictEqual([multisigAccountInfo]);
			expect(onStateChange).toHaveBeenCalled();
		});

		it('returns empty array and clears cache when account has no multisig addresses', async () => {
			// Arrange:
			api.account.fetchAccountInfo.mockResolvedValue(accountInfo);
			multisigModule._persistentStorageRepository.getMultisigAccounts.mockResolvedValue({ testnet: {}, mainnet: {} });

			// Act:
			const result = await multisigModule.fetchData();

			// Assert:
			expect(result).toStrictEqual([]);
			expect(api.account.fetchAccountInfo).toHaveBeenCalledTimes(1);
			expect(multisigModule._persistentStorageRepository.setMultisigAccounts).toHaveBeenCalledWith({
				testnet: { [currentAccount.address]: [] },
				mainnet: {}
			});
		});
	});

	describe('fetchAccountInfo()', () => {
		it('fetches account info for given address', async () => {
			// Arrange:
			const address = 'SOME_ADDRESS';
			const expectedAccountInfo = { address, publicKey: 'SOME_PUBLIC_KEY' };
			api.account.fetchAccountInfo.mockResolvedValue(expectedAccountInfo);

			// Act:
			const result = await multisigModule.fetchAccountInfo(address);

			// Assert:
			expect(result).toStrictEqual(expectedAccountInfo);
			expect(api.account.fetchAccountInfo).toHaveBeenCalledTimes(1);
			expect(api.account.fetchAccountInfo).toHaveBeenCalledWith(networkProperties, address);
		});
	});

	describe('createConversionTransaction()', () => {
		it('creates transaction for converting account to multisig signed by the account being converted', async () => {
			// Arrange:
			api.account.fetchAccountInfo
				.mockResolvedValueOnce({ address: cosignatory1.address, publicKey: cosignatory1.publicKey })
				.mockResolvedValueOnce({ address: cosignatory2.address, publicKey: cosignatory2.publicKey });
			const options = {
				multisigAccount,
				cosignatories: [cosignatory1.address, cosignatory2.address],
				minApproval: 2
			};
			const expectedBundle = new TransactionBundle(
				[{
					type: TransactionType.MULTISIG_ACCOUNT_MODIFICATION,
					signerPublicKey: multisigAccount.publicKey,
					signerAddress: multisigAccount.address,
					minApprovalDelta: 2,
					addressAdditions: [cosignatory1.address, cosignatory2.address],
					addressDeletions: [],
					publicKeyAdditions: [cosignatory1.publicKey, cosignatory2.publicKey],
					publicKeyDeletions: [],
					fee: createTransactionFee(networkProperties, '0'),
					deadline: createDeadline(networkProperties.networkTime, 2)
				}],
				{ type: TransactionBundleType.DEFAULT }
			);

			// Act:
			const result = await multisigModule.createConversionTransaction(options);

			// Assert:
			expect(result.toJSON()).toStrictEqual(expectedBundle.toJSON());
		});

		it('throws when the public key of a cosignatory is unknown', async () => {
			// Arrange:
			api.account.fetchAccountInfo
				.mockResolvedValueOnce({ address: cosignatory1.address, publicKey: cosignatory1.publicKey })
				.mockResolvedValueOnce(notFoundAccountInfo);
			const options = {
				multisigAccount,
				cosignatories: [cosignatory1.address, notFoundAccountInfo.address],
				minApproval: 2
			};
			const expectedError = new ControllerError(
				`Failed to create multisig account modification transaction. Public key of "${notFoundAccountInfo.address}" is unknown`,
				'error_multisig_cosignatory_public_key_unknown'
			);

			// Act & Assert:
			await expect(multisigModule.createConversionTransaction(options)).rejects.toStrictEqual(expectedError);
		});
	});

	describe('createModificationTransaction()', () => {
		const createExpectedTransactionBundle = config => {
			const {
				addressAdditions,
				addressDeletions,
				publicKeyAdditions,
				publicKeyDeletions,
				minApprovalDelta
			} = config;
			const deadline = createDeadline(networkProperties.networkTime, 24);

			const multisigModificationTransaction = {
				type: TransactionType.MULTISIG_ACCOUNT_MODIFICATION,
				signerPublicKey: multisigAccount.publicKey,
				signerAddress: multisigAccount.address,
				minApprovalDelta,
				addressAdditions,
				addressDeletions,
				publicKeyAdditions,
				publicKeyDeletions,
				deadline
			};

			const multisigTransaction = {
				type: TransactionType.MULTISIG,
				signerPublicKey: currentAccount.publicKey,
				signerAddress: currentAccount.address,
				innerTransaction: multisigModificationTransaction,
				innerTransactions: [multisigModificationTransaction],
				fee: createTransactionFee(networkProperties, '0', '0'),
				deadline
			};

			return new TransactionBundle(
				[multisigTransaction],
				{ type: TransactionBundleType.MULTISIG_ACCOUNT_MODIFICATION }
			);
		};

		it('creates transaction for modifying existing multisig signed by the current account', async () => {
			// Arrange:
			api.account.fetchAccountInfo
				.mockResolvedValueOnce({ address: cosignatory3.address, publicKey: cosignatory3.publicKey })
				.mockResolvedValueOnce({ address: cosignatory1.address, publicKey: cosignatory1.publicKey });
			const options = {
				multisigAccount,
				addressAdditions: [cosignatory3.address],
				addressDeletions: [cosignatory1.address],
				minApprovalDelta: 0
			};
			const expectedBundle = createExpectedTransactionBundle({
				...options,
				publicKeyAdditions: [cosignatory3.publicKey],
				publicKeyDeletions: [cosignatory1.publicKey]
			});

			// Act:
			const result = await multisigModule.createModificationTransaction(options);

			// Assert:
			expect(result.toJSON()).toStrictEqual(expectedBundle.toJSON());
		});

		it('creates transaction with only address deletions', async () => {
			// Arrange:
			api.account.fetchAccountInfo
				.mockResolvedValueOnce({ address: cosignatory1.address, publicKey: cosignatory1.publicKey });
			const options = {
				multisigAccount,
				addressAdditions: [],
				addressDeletions: [cosignatory1.address],
				minApprovalDelta: -1
			};
			const expectedBundle = createExpectedTransactionBundle({
				...options,
				publicKeyAdditions: [],
				publicKeyDeletions: [cosignatory1.publicKey]
			});

			// Act:
			const result = await multisigModule.createModificationTransaction(options);

			// Assert:
			expect(result.toJSON()).toStrictEqual(expectedBundle.toJSON());
		});

		it('creates transaction with only min approval changes', async () => {
			// Arrange:
			const options = {
				multisigAccount,
				addressAdditions: [],
				addressDeletions: [],
				minApprovalDelta: 1
			};
			const expectedBundle = createExpectedTransactionBundle({
				...options,
				publicKeyAdditions: [],
				publicKeyDeletions: []
			});

			// Act:
			const result = await multisigModule.createModificationTransaction(options);

			// Assert:
			expect(result.toJSON()).toStrictEqual(expectedBundle.toJSON());
		});
	});

	describe('calculateDeltas()', () => {
		const calculateDeltasTests = [
			{
				description: 'calculates additions when new cosignatories are added',
				config: {
					multisigAccountInfo: {
						cosignatories: [cosignatory1.address],
						minApprovalRaw: 1
					},
					updatedValues: {
						cosignatories: [cosignatory1.address, cosignatory2.address, cosignatory3.address],
						minApproval: 2
					}
				},
				expected: {
					addressAdditions: [cosignatory2.address, cosignatory3.address],
					addressDeletions: [],
					minApprovalDelta: 1
				}
			},
			{
				description: 'calculates deletions when cosignatories are removed',
				config: {
					multisigAccountInfo: {
						cosignatories: [cosignatory1.address, cosignatory2.address, cosignatory3.address],
						minApprovalRaw: 3
					},
					updatedValues: {
						cosignatories: [cosignatory1.address],
						minApproval: 1
					}
				},
				expected: {
					addressAdditions: [],
					addressDeletions: [cosignatory2.address, cosignatory3.address],
					minApprovalDelta: -2
				}
			},
			{
				description: 'returns zero deltas when no changes are made',
				config: {
					multisigAccountInfo: {
						cosignatories: [cosignatory1.address, cosignatory2.address],
						minApprovalRaw: 2
					},
					updatedValues: {
						cosignatories: [cosignatory1.address, cosignatory2.address],
						minApproval: 2
					}
				},
				expected: {
					addressAdditions: [],
					addressDeletions: [],
					minApprovalDelta: 0
				}
			},
			{
				description: 'calculates negative delta when min approval is decreased',
				config: {
					multisigAccountInfo: {
						cosignatories: [cosignatory1.address, cosignatory2.address],
						minApprovalRaw: 2
					},
					updatedValues: {
						cosignatories: [cosignatory1.address, cosignatory2.address],
						minApproval: 1
					}
				},
				expected: {
					addressAdditions: [],
					addressDeletions: [],
					minApprovalDelta: -1
				}
			},
			{
				description: 'calculates the min approval delta from the stored value when all cosignatories must approve',
				config: {
					multisigAccountInfo: {
						cosignatories: [cosignatory1.address, cosignatory2.address],
						minApproval: 2,
						minApprovalRaw: 0
					},
					updatedValues: {
						cosignatories: [cosignatory1.address, cosignatory2.address],
						minApproval: 1
					}
				},
				expected: {
					addressAdditions: [],
					addressDeletions: [],
					minApprovalDelta: 1
				}
			}
		];

		const runCalculateDeltasTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = multisigModule.calculateDeltas(config);

				// Assert:
				expect(result).toStrictEqual(expected);
			});
		};

		calculateDeltasTests.forEach(({ description, config, expected }) => {
			runCalculateDeltasTest(description, config, expected);
		});
	});
});
