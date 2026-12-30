import { MULTISIG_BUNDLE_TYPES, TransactionAnnounceGroup, TransactionGroup } from '../constants';
import {
	createSearchUrl,
	getUnresolvedIdsFromSymbolTransactions,
	getUnresolvedIdsFromTransactionDTOs,
	isAggregateTransactionDTO,
	nextCursorFromPageNumber,
	pageNumberFromCursor,
	promiseAllSettled,
	symbolTransactionFromPayload,
	transactionFromDTO,
	transactionFromSymbol
} from '../utils';
import { ApiError, NotFoundError } from 'wallet-common-core';

/** @typedef {import('../types/Account').PublicAccount} PublicAccount */
/** @typedef {import('../types/Namespace').AliasLocator} AliasLocator */
/** @typedef {import('../types/Token').TokenInfo} TokenInfo */
/** @typedef {import('../types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('../types/SearchCriteria').TransactionSearchCriteria} TransactionSearchCriteria */
/**
 * @template T
 * @typedef {import('../types/SearchCriteria').Page<T>} Page
 */
/** @typedef {import('../types/Transaction').Transaction} Transaction */
/** @typedef {import('../types/Transaction').SignedTransaction} SignedTransaction */
/** @typedef {import('wallet-common-core').TransactionBundle} TransactionBundle */

export class TransactionService {
	#api;
	#makeRequest;

	constructor(options) {
		this.#api = options.api;
		this.#makeRequest = options.makeRequest;
	}

	/**
	 * Fetches transactions of an account.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {PublicAccount} account - Requested account.
	 * @param {TransactionSearchCriteria} [searchCriteria] - Search criteria.
	 * @returns {Promise<Page<Transaction>>} - The page of account transactions.
	 */
	fetchAccountTransactions = async (networkProperties, account, searchCriteria = {}) => {
		const { cursor = null, pageSize = 15, group = TransactionGroup.CONFIRMED, order = 'desc', filter = {} } = searchCriteria;
		const pageNumber = pageNumberFromCursor(cursor);
		const baseSearchCriteria = {
			pageNumber,
			pageSize,
			order
		};
		const additionalSearchConditions = {};

		// Set search criteria filters
		if (filter.from) {
			const fromAccount = await this.#api.account.fetchAccountInfo(networkProperties, filter.from);
			additionalSearchConditions.signerPublicKey = fromAccount.publicKey;
			additionalSearchConditions.recipientAddress = account.address;
		} else if (filter.to) {
			additionalSearchConditions.signerPublicKey = account.publicKey;
			additionalSearchConditions.recipientAddress = filter.to;
		} else {
			additionalSearchConditions.address = account.address;
		}
		if (filter.type)
			additionalSearchConditions.type = filter.type;

		// Fetch transactions
		const url = createSearchUrl(
			networkProperties.nodeUrl,
			`/transactions/${group}`,
			baseSearchCriteria,
			additionalSearchConditions
		);
		const transactionPage = await this.#makeRequest(url);
		const transactions = transactionPage.data;

		// Aggregate transactions info is limited. We need to fetch details for each aggregate transaction and include them in the list
		const aggregateTransactionHashes = transactions.filter(isAggregateTransactionDTO).map(transactionDTO => transactionDTO.meta.hash);
		let aggregateDetailedDTOs = [];
		if (aggregateTransactionHashes.length) {
			const transactionDetailsUrl = `${networkProperties.nodeUrl}/transactions/${group}`;
			aggregateDetailedDTOs = await this.#makeRequest(transactionDetailsUrl, {
				method: 'POST',
				body: JSON.stringify({ transactionIds: aggregateTransactionHashes }),
				headers: {
					'Content-Type': 'application/json'
				}
			});
		}

		// Merge aggregate transaction details with the list of transactions
		const transactionsWithAggregate = transactions.map(transactionDTO =>
			isAggregateTransactionDTO(transactionDTO)
				? aggregateDetailedDTOs.find(detailedDTO => detailedDTO.meta.hash === transactionDTO.meta.hash)
				: transactionDTO);

		const data = await this.resolveTransactionDTOs(networkProperties, transactionsWithAggregate, account);

		return { data, nextCursor: nextCursorFromPageNumber(pageNumber, transactions.length, pageSize) };
	};

	/**
	 * Fetches transaction info by hash.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {PublicAccount} currentAccount - Current account.
	 * @param {string} hash - Requested transaction hash.
	 * @returns {Promise<Transaction>} - The transaction info.
	 */
	fetchAccountTransaction = async (networkProperties, currentAccount, hash) => {
		const { group } = await this.fetchTransactionStatus(networkProperties, hash);

		const transactionUrl = `${networkProperties.nodeUrl}/transactions/${group}/${hash}`;
		const transactionDTO = await this.#makeRequest(transactionUrl);
		const transactions = await this.resolveTransactionDTOs(networkProperties, [transactionDTO], currentAccount);

		return transactions[0];
	};

	/**
	 * Announce a bundle of transactions to the network.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {TransactionBundle} signedTransactionBundle - The signed transaction bundle.
	 * @returns {Promise<void>} - A promise that resolves when the transaction bundle is announced.
	 */
	announceTransactionBundle = async (networkProperties, signedTransactionBundle) => {
		if (MULTISIG_BUNDLE_TYPES.includes(signedTransactionBundle.metadata.type)) {
			await this.announceTransactionsSequentially(
				networkProperties,
				signedTransactionBundle.transactions,
				TransactionAnnounceGroup.PARTIAL
			);

			return;
		}

		await Promise.all(signedTransactionBundle.transactions.map(signedTransaction =>
			this.announceTransaction(networkProperties, signedTransaction, TransactionAnnounceGroup.DEFAULT)));
	};

	/**
	 * Send transaction to the network.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {SignedTransaction} signedTransaction - The signed transaction.
	 * @param {string} group - Transaction announce group.
	 * @returns {Promise<void>} - A promise that resolves when the transaction is announced.
	 * @throws {ApiError} - If the transaction is not accepted by any node.
	 */
	announceTransaction = async (networkProperties, signedTransaction, group) => {
		const randomNodes = networkProperties.nodeUrls.sort(() => Math.random() - 0.5).slice(0, 3);
		const nodeUrls = [networkProperties.nodeUrl, ...randomNodes];
		const promises = nodeUrls.map(nodeUrl => this.announceTransactionToNode(nodeUrl, signedTransaction, group));

		const results = await promiseAllSettled(promises);
		const hasSuccessfulResult = results.some(r => r.status === 'fulfilled');

		if (!hasSuccessfulResult) {
			const error = results.find(r => r.status === 'rejected').reason;
			throw new ApiError(error);
		}
	};

	/**
	 * Send transactions to the network one by one, waiting for each to be confirmed before announcing the next.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {SignedTransaction[]} signedTransactions - The signed transaction list.
	 * @param {string} lastTransactionGroup - Transaction announce group for the last transaction.
	 * @returns {Promise<void>} - A promise that resolves when the transaction is announced.
	 * @throws {ApiError} - If the transaction is not accepted by any node.
	 */
	announceTransactionsSequentially = async (networkProperties, signedTransactions, lastTransactionGroup) => {
		if (!signedTransactions.length)
			return;
		if (signedTransactions.length === 1)
			return this.announceTransaction(networkProperties, signedTransactions[0]);

		const blockGenerationInterval = networkProperties.blockGenerationTargetTime * 1000;
		const blocksToWait = 4;
		const confirmationCheckTimeout = blockGenerationInterval * blocksToWait;
		const confirmationCheckInterval = 2000;

		const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
		/* eslint-disable no-await-in-loop -- transactions are announced one at a time and polled until confirmed */
		const waitForConfirmation = async hash => {
			const start = Date.now();

			while (Date.now() - start < confirmationCheckTimeout) {
				let statusGroup;

				try {
					const status = await this.fetchTransactionStatus(networkProperties, hash);
					statusGroup = status.group;
				} catch (error) {
					if (error instanceof NotFoundError || error.statusCode === 404) {
						await sleep(confirmationCheckInterval);
						continue;
					}

					throw error;
				}

				if (statusGroup === TransactionGroup.CONFIRMED)
					return;

				if (statusGroup === TransactionGroup.FAILED)
					throw new ApiError(`Transaction ${hash} failed`);

				await sleep(confirmationCheckInterval);
			}
			throw new ApiError(`Transaction ${hash} confirmation timed out`);
		};

		for (let i = 0; i < signedTransactions.length; i++) {
			const isTheLastTransaction = i === signedTransactions.length - 1;
			const signedTransaction = signedTransactions[i];

			if (isTheLastTransaction) { await this.announceTransaction(networkProperties, signedTransaction, lastTransactionGroup); }
			else {
				await this.announceTransaction(networkProperties, signedTransaction);
				await waitForConfirmation(signedTransaction.hash);
			}
		}
		/* eslint-enable no-await-in-loop */
	};

	/**
	 * Announce transaction to a single node.
	 * @param {string} nodeUrl - The node URL.
	 * @param {SignedTransaction} signedTransaction - The signed transaction.
	 * @param {string} group - Transaction announce group.
	 * @returns {Promise<void>} - A promise that resolves when the transaction is announced.
	 * @throws {ApiError} - If the transaction is not accepted by the node.
	 */
	announceTransactionToNode = async (nodeUrl, signedTransaction, group = TransactionAnnounceGroup.DEFAULT) => {
		const { dto } = signedTransaction;
		const typeEndpointMap = {
			[TransactionAnnounceGroup.DEFAULT]: '/transactions',
			[TransactionAnnounceGroup.PARTIAL]: '/transactions/partial',
			[TransactionAnnounceGroup.COSIGNATURE]: '/transactions/cosignature'
		};
		const endpoint = `${nodeUrl}${typeEndpointMap[group]}`;

		return this.#makeRequest(endpoint, {
			method: 'PUT',
			body: JSON.stringify(dto),
			headers: {
				'Content-Type': 'application/json'
			}
		});
	};

	/**
	 * Fetches transaction status by hash.
	 * @param {string} hash - Requested transaction hash.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @returns {Promise<{group: string}>} - The transaction status.
	 */
	fetchTransactionStatus = async (networkProperties, hash) => {
		const endpoint = `${networkProperties.nodeUrl}/transactionStatus/${hash}`;
		const { group } = await this.#makeRequest(endpoint);

		return {
			group
		};
	};

	/**
	 * Resolves addresses, tokens and namespaces for transaction DTOs.
	 * @typedef {object} ResolvedTransactionData
	 * @property {object.<string, TokenInfo>} tokenInfos - Resolved token information.
	 * @property {object.<string, string>} namespaceNames - Resolved namespace names.
	 * @property {object.<string, string>} resolvedAddresses - Resolved addresses.
	 * @property {object.<string, string>} resolvedTokenIds - Resolved token ids.
	 * 
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {object} data - The transaction data, containing unresolved ids.
	 * @param {AliasLocator[]} data.addressAliasLocators - The unresolved address aliases with transaction location.
	 * @param {AliasLocator[]} data.tokenAliasLocators - The unresolved token aliases with transaction location.
	 * @param {string[]} data.tokenIds - The ids of the unresolved tokens.
	 * @param {string[]} data.namespaceIds - The ids of the unresolved namespaces.
	 * @returns {Promise<ResolvedTransactionData>} - The resolved data.
	 */
	resolveTransactionData = async (networkProperties, data) => {
		// Resolve token aliases
		const { addressAliasLocators, tokenAliasLocators, tokenIds, namespaceIds } = data;
		const resolvedTokenIds = await this.#api.namespace.resolveTokenIds(networkProperties, tokenAliasLocators);
		const allTokenIds = [...new Set([...tokenIds, ...Object.values(resolvedTokenIds)])];

		// Resolve addresses, tokens and namespaces
		const tokenInfosPromise = this.#api.token.fetchTokenInfos(networkProperties, allTokenIds);
		const namespaceNamesPromise = this.#api.namespace.fetchNamespaceNames(networkProperties, namespaceIds);
		const resolvedAddressesPromise = this.#api.namespace.resolveAddresses(networkProperties, addressAliasLocators);
		const [tokenInfos, namespaceNames, resolvedAddresses] = await Promise.all([
			tokenInfosPromise,
			namespaceNamesPromise,
			resolvedAddressesPromise
		]);

		return {
			tokenInfos,
			namespaceNames,
			resolvedAddresses,
			resolvedTokenIds
		};
	};

	/**
	 * Resolves transactions DTO. Fetches additional information for unresolved ids. Maps transactionDTOs to the transaction objects.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {object[]} transactionDTOs - The transaction DTOs.
	 * @param {PublicAccount} currentAccount - Current account.
	 * @returns {Promise<Transaction[]>} - The resolved transactions
	 */
	resolveTransactionDTOs = async (networkProperties, transactionDTOs, currentAccount) => {
		const unresolvedTransactionData = getUnresolvedIdsFromTransactionDTOs(transactionDTOs);
		const resolvedTransactionData = await this.resolveTransactionData(networkProperties, unresolvedTransactionData);
		const config = {
			...resolvedTransactionData,
			currentAccount,
			networkProperties
		};
		return transactionDTOs.map(transactionDTO => transactionFromDTO(transactionDTO, config));
	};

	/**
	 * Creates a transaction object from a payload. Resolves amounts and ids.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {string} payload - The transaction payload.
	 * @param {PublicAccount} currentAccount - Current account.
	 * @param {string} [fillSignerPublickey] - The public key to fill the signer if field is empty.
	 * @returns {Promise<Transaction>} - The transaction object.
	 */
	resolveTransactionFromPayload = async (networkProperties, payload, currentAccount, fillSignerPublickey) => {
		const symbolTransaction = symbolTransactionFromPayload(payload);
		const unresolvedTransactionData = getUnresolvedIdsFromSymbolTransactions([symbolTransaction]);
		const resolvedTransactionData = await this.resolveTransactionData(networkProperties, unresolvedTransactionData);
		const config = {
			...resolvedTransactionData,
			currentAccount,
			networkProperties,
			fillSignerPublickey
		};

		return transactionFromSymbol(symbolTransaction, config);
	};
}
