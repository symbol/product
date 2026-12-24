import {
	MULTISIG_TRANSACTION_DEADLINE_HOURS,
	SINGLE_TRANSACTION_DEADLINE_HOURS,
	TransactionBundleType,
	TransactionType
} from '../constants';
import { createDeadline, createMultisigBundle, createTransactionFee } from '../utils';
import {
	ControllerError,
	PersistentStorageRepository,
	TransactionBundle,
	cloneNetworkObjectMap,
	createNetworkMap
} from 'wallet-common-core';

/** @typedef {import('../api').Api} Api */
/** @typedef {import('../types/Account').PublicAccount} PublicAccount */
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
	 * Creates a multisig account modification transaction for converting a wallet account into multisig.
	 * The transaction is signed by the account being converted.
	 * @param {object} options - The transaction options.
	 * @param {PublicAccount} options.multisigAccount - The account to convert into multisig.
	 * @param {string[]} options.cosignatories - List of cosignatories to add.
	 * @param {number} options.minApproval - The minimum approvals required for transactions.
	 * @returns {Promise<TransactionBundle>} The transaction bundle containing the modification transaction.
	 */
	createConversionTransaction = async options => {
		const { multisigAccount, cosignatories, minApproval } = options;
		const { networkProperties } = this.#walletController;
		const publicKeyAdditions = await this.#fetchPublicKeys(cosignatories);

		const multisigModificationTransaction = {
			type: TransactionType.MULTISIG_ACCOUNT_MODIFICATION,
			signerPublicKey: multisigAccount.publicKey,
			signerAddress: multisigAccount.address,
			minApprovalDelta: minApproval,
			addressAdditions: cosignatories,
			addressDeletions: [],
			publicKeyAdditions,
			publicKeyDeletions: [],
			fee: createTransactionFee(networkProperties, '0'),
			deadline: createDeadline(networkProperties.networkTime, SINGLE_TRANSACTION_DEADLINE_HOURS)
		};

		return new TransactionBundle([multisigModificationTransaction], { type: TransactionBundleType.DEFAULT });
	};

	/**
	 * Creates a multisig account modification transaction for modifying an existing multisig account.
	 * The transaction is wrapped in a multisig transaction signed by the current account.
	 * @param {object} options - The transaction options.
	 * @param {PublicAccount} options.multisigAccount - The multisig account to modify.
	 * @param {string[]} options.addressAdditions - List of cosignatories to add.
	 * @param {string[]} options.addressDeletions - List of cosignatories to remove.
	 * @param {number} options.minApprovalDelta - The change in minimum approvals required for transactions.
	 * @returns {Promise<TransactionBundle>} The transaction bundle containing the multisig transaction.
	 */
	createModificationTransaction = async options => {
		const { multisigAccount, addressAdditions, addressDeletions, minApprovalDelta } = options;
		const { currentAccount, networkProperties } = this.#walletController;
		const [publicKeyAdditions, publicKeyDeletions] = await Promise.all([
			this.#fetchPublicKeys(addressAdditions),
			this.#fetchPublicKeys(addressDeletions)
		]);

		const multisigModificationTransaction = {
			type: TransactionType.MULTISIG_ACCOUNT_MODIFICATION,
			signerPublicKey: multisigAccount.publicKey,
			signerAddress: multisigAccount.address,
			minApprovalDelta,
			addressAdditions,
			addressDeletions,
			publicKeyAdditions,
			publicKeyDeletions,
			deadline: createDeadline(networkProperties.networkTime, MULTISIG_TRANSACTION_DEADLINE_HOURS)
		};

		return createMultisigBundle(multisigModificationTransaction, {
			currentAccount,
			networkProperties,
			metadata: { type: TransactionBundleType.MULTISIG_ACCOUNT_MODIFICATION }
		});
	};

	/**
	 * @typedef {object} MultisigAccountModificationDeltas
	 * @property {string[]} addressAdditions - List of cosignatory addresses to be added.
	 * @property {string[]} addressDeletions - List of cosignatory addresses to be removed.
	 * @property {number} minApprovalDelta - The change in minimum approvals required for transactions.
	 */

	/**
	 * Calculates the deltas for cosignatory additions/removals and min approval changes
	 * based on current multisig account info and updated values.
	 * @param {object} options - The options for delta calculation.
	 * @param {AccountInfo} options.multisigAccountInfo - The current multisig account information.
	 * @param {object} options.updatedValues - The updated values for cosignatories and min approval.
	 * @param {string[]} options.updatedValues.cosignatories - The updated list of cosignatory addresses.
	 * @param {number} options.updatedValues.minApproval - The updated minimum number of cosignatories required for transaction approval.
	 * @returns {MultisigAccountModificationDeltas} The calculated deltas.
	 */
	calculateDeltas = options => {
		const { multisigAccountInfo, updatedValues } = options;

		const currentCosignatoryAddresses = multisigAccountInfo.cosignatories;
		const newCosignatoryAddresses = updatedValues.cosignatories;

		// Calculate address additions and deletions
		const addressAdditions = newCosignatoryAddresses.filter(address => !currentCosignatoryAddresses.includes(address));
		const addressDeletions = currentCosignatoryAddresses.filter(address => !newCosignatoryAddresses.includes(address));

		// Calculate min approval delta
		const minApprovalDelta = updatedValues.minApproval - multisigAccountInfo.minApprovalRaw;

		return {
			addressAdditions,
			addressDeletions,
			minApprovalDelta
		};
	};

	/**
	 * Fetches the public keys for the given addresses, required to add or remove cosignatories.
	 * @param {string[]} addresses - The account addresses.
	 * @returns {Promise<string[]>} The account public keys.
	 */
	#fetchPublicKeys = async addresses => {
		const { networkProperties } = this.#walletController;
		const accountInfos = await Promise.all(addresses.map(address =>
			this.#api.account.fetchAccountInfo(networkProperties, address)));

		return accountInfos.map(accountInfo => {
			if (!accountInfo.publicKey) {
				throw new ControllerError(
					`Failed to create multisig account modification transaction. Public key of "${accountInfo.address}" is unknown`,
					'error_multisig_cosignatory_public_key_unknown'
				);
			}

			return accountInfo.publicKey;
		});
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
