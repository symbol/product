import { MultisigModule } from '../../src/modules/MultisigModule';
import { accountInfo, multisigAccountInfo } from '../__fixtures__/local/account';
import { networkProperties } from '../__fixtures__/local/network';
import { currentAccount, networkIdentifiers } from '../__fixtures__/local/wallet';
import { expect, jest } from '@jest/globals';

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
});
