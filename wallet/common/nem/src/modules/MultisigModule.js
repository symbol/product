import { PersistentStorageRepository, cloneNetworkObjectMap, createNetworkMap } from 'wallet-common-core';

/** @typedef {import('../api').Api} Api */
/** @typedef {import('../types/Account').AccountInfo} AccountInfo */
/** @typedef {import('wallet-common-core').WalletController} WalletController */
/** @typedef {import('wallet-common-core/src/types/Network').NetworkObjectMap} NetworkObjectMap */
/** @typedef {import('wallet-common-core/src/types/Storage').StorageInterface} StorageInterface */

const createDefaultState = networkIdentifiers => ({
	multisigAccounts: createNetworkMap(() => ({}), networkIdentifiers)
});

export class MultisigModule {
	static name = 'multisig';
	#walletController;
	#api;
	#networkIdentifiers;
	#onStateChange;
	_persistentStorageRepository;
	_state;

	constructor() { }

	/**
	 * Initializes the module with the wallet controller and API.
	 * @param {object} options - The initialization options.
	 * @param {WalletController} options.walletController - The wallet controller instance.
	 * @param {Api} options.api - The API instance for network calls.
	 * @param {StorageInterface} options.persistentStorageInterface - The persistent storage interface.
	 * @param {string[]} options.networkIdentifiers - Array of network identifiers.
	 * @param {function(): void} [options.onStateChange] - Callback for state changes.
	 */
	init = options => {
		this.#walletController = options.walletController;
		this.#api = options.api;
		this.#networkIdentifiers = options.networkIdentifiers;
		this.#onStateChange = options.onStateChange;
		this._persistentStorageRepository = new PersistentStorageRepository(options.persistentStorageInterface);
		this._state = createDefaultState(options.networkIdentifiers);
	};

	/**
	 * Loads cached multisig accounts from persistent storage.
	 * @returns {Promise<void>} A promise that resolves when the cache is loaded.
	 */
	loadCache = async () => {
		const multisigAccounts = await this.#loadMultisigAccounts();

		this.resetState();

		this.#setState(() => {
			this._state.multisigAccounts = multisigAccounts;
		});
	};

	/**
	 * Resets the module state to default values.
	 */
	resetState = () => {
		this._state = createDefaultState(this.#networkIdentifiers);
	};

	/**
	 * Clears the module state.
	 */
	clear = () => {
		this.resetState();
	};

	#setState = callback => {
		callback.bind(this);
		callback();

		this.#onStateChange?.();
	};

	/**
	 * Gets the multisig accounts for the current account on the current network.
	 * @returns {AccountInfo[]} The list of multisig accounts.
	 */
	get multisigAccounts() {
		const { networkIdentifier, currentAccount } = this.#walletController;
		const networkMultisigAccounts = this._state.multisigAccounts[networkIdentifier];

		if (!currentAccount)
			return [];

		return networkMultisigAccounts[currentAccount.address] || [];
	}

	/**
	 * Fetches the current account's multisig account info list.
	 * Stores data in persistent storage cache and updates the state.
	 * @returns {Promise<AccountInfo[]>} The list of multisig accounts.
	 */
	fetchData = async () => {
		const { currentAccount, networkProperties, networkIdentifier } = this.#walletController;
		const currentAccountAddress = currentAccount.address;
		const currentAccountInfo = await this.#api.account.fetchAccountInfo(networkProperties, currentAccountAddress);

		if (!currentAccountInfo.multisigAddresses || currentAccountInfo.multisigAddresses.length === 0) {
			await this.#updateCachedMultisigAccounts([], networkIdentifier, currentAccountAddress);

			return [];
		}

		const multisigAccountInfos = await Promise.all(currentAccountInfo.multisigAddresses.map(address =>
			this.#api.account.fetchAccountInfo(networkProperties, address)));

		await this.#updateCachedMultisigAccounts(multisigAccountInfos, networkIdentifier, currentAccountAddress);

		return multisigAccountInfos;
	};

	/**
	 * Fetches account info for a given address.
	 * @param {string} address - The address to fetch account info for.
	 * @returns {Promise<AccountInfo>} The account info.
	 */
	fetchAccountInfo = async address => {
		const { networkProperties } = this.#walletController;

		return this.#api.account.fetchAccountInfo(networkProperties, address);
	};

	/**
	 * Updates the cached multisig accounts for a specific wallet account.
	 * @param {AccountInfo[]} multisigAccounts - The multisig accounts to cache.
	 * @param {string} networkIdentifier - The network identifier for which to update the cache.
	 * @param {string} currentAccountAddress - The address of the current wallet account.
	 * @returns {Promise<void>} A promise that resolves when the cache is updated.
	 */
	#updateCachedMultisigAccounts = async (multisigAccounts, networkIdentifier, currentAccountAddress) => {
		const allMultisigAccounts = await this.#loadMultisigAccounts();

		if (!allMultisigAccounts[networkIdentifier])
			allMultisigAccounts[networkIdentifier] = {};

		allMultisigAccounts[networkIdentifier][currentAccountAddress] = multisigAccounts;

		await this._persistentStorageRepository.setMultisigAccounts(allMultisigAccounts);

		this.#setState(() => {
			this._state.multisigAccounts = allMultisigAccounts;
		});
	};

	/**
	 * Loads multisig accounts from persistent storage.
	 * @returns {Promise<NetworkObjectMap<AccountInfo[]>>} The multisig accounts map.
	 */
	#loadMultisigAccounts = async () => {
		const multisigAccounts = await this._persistentStorageRepository.getMultisigAccounts();
		const defaultState = createDefaultState(this.#networkIdentifiers);

		return cloneNetworkObjectMap(
			multisigAccounts,
			this.#networkIdentifiers,
			defaultState.multisigAccounts
		);
	};
}
