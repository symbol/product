import { createAliasLocatorKey } from './namespace';
import { transactionToSymbol } from './transaction-to-symbol';
import {
	EMPTY_AGGREGATE_HASH,
	HASH_LOCK_AMOUNT,
	HASH_LOCK_DURATION,
	MULTISIG_BUNDLE_TYPES,
	MULTISIG_TRANSACTION_DEADLINE_HOURS,
	MessageKind,
	MessageType,
	SINGLE_TRANSACTION_DEADLINE_HOURS,
	TransactionType
} from '../constants';
import { Hash256, PrivateKey, PublicKey, utils } from 'symbol-sdk';
import { MessageEncoder, SymbolFacade, models } from 'symbol-sdk/symbol';
import { TransactionBundle, absoluteToRelativeAmount, safeOperationWithRelativeAmounts } from 'wallet-common-core';

/** @typedef {import('wallet-common-core/src/types/Transaction').MessageKind} MessageKind */
/** @typedef {import('../types/Account').PublicAccount} PublicAccount */
/** @typedef {import('../types/Namespace').AliasLocator} AliasLocator */
/** @typedef {import('wallet-common-core/src/types/Token').Token} BaseToken */
/** @typedef {import('../types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('../types/Network').TransactionFees} TransactionFees */
/** @typedef {import('../types/Transaction').Transaction} Transaction */
/** @typedef {import('../types/Transaction').TransactionFee} TransactionFee */
/** @typedef {import('../types/Transaction').ReservedAmounts} ReservedAmounts */
/** @typedef {import('../types/Transaction').SignedTransaction} SignedTransaction */
/** @typedef {import('../types/Transaction').CosignedTransaction} CosignedTransaction */

const { TransactionFactory } = models;

/**
 * Normalizes a transaction hash by ensuring it follows the uppercase convention.
 * @param {string} hash - The transaction hash to normalize.
 * @returns {string} The normalized transaction hash.
 */
export const normalizeTransactionHash = hash => {
	if (typeof hash !== 'string')
		throw new TypeError('Expected hash to be a string value');

	return hash.toUpperCase();
};

/**
 * Checks if a transaction is an aggregate transaction.
 * @param {Transaction | object} transaction - The transaction or Symbol transaction object.
 * @returns {boolean} A boolean indicating whether the transaction is an aggregate transaction.
 */
export const isAggregateTransaction = transaction => {
	const type = transaction.type?.value || transaction.type;

	return type === TransactionType.AGGREGATE_BONDED || type === TransactionType.AGGREGATE_COMPLETE;
};

/**
 * Checks if a transaction is a harvesting service transaction. 
 * It should contain a VRF, remote and node key link transactions and a transfer transaction with a delegated harvesting message.
 * @param {Transaction} transaction - The transaction object.
 * @returns {boolean} A boolean indicating whether the transaction is a harvesting service transaction.
 */
export const isHarvestingServiceTransaction = transaction => {
	if (!isAggregateTransaction(transaction))
		return false;

	const keyLinkTypes = [TransactionType.ACCOUNT_KEY_LINK, TransactionType.VRF_KEY_LINK, TransactionType.NODE_KEY_LINK];

	let hasKeyLinkTransaction = false;
	let hasUnrelatedTypes = false;
	const transferTransactions = [];

	transaction.innerTransactions.forEach(innerTransaction => {
		const isKeyLinkTransaction = keyLinkTypes.some(type => type === innerTransaction.type);
		if (isKeyLinkTransaction) {
			hasKeyLinkTransaction = true;
			return;
		}

		const isTransferTransaction = innerTransaction.type === TransactionType.TRANSFER;
		if (isTransferTransaction) {
			transferTransactions.push(innerTransaction);
			return;
		}

		hasUnrelatedTypes = true;
	});

	// If there are unrelated transaction types or more than one transfer transaction, it is not a harvesting service transaction
	if (hasUnrelatedTypes || transferTransactions.length > 1)
		return false;

	const hasTransferTransaction = transferTransactions.length === 1;
	const hasOneHarvestingRequestTransfer =
		hasTransferTransaction && transferTransactions[0].message?.type === MessageType.DelegatedHarvesting;

	// If there is a key link transaction or one transfer transaction with a delegated harvesting message, 
	// it is a harvesting service transaction
	if ((hasKeyLinkTransaction && !hasTransferTransaction) || hasOneHarvestingRequestTransfer)
		return true;

	return false;
};

/**
 * Checks whether an aggregate bonded transaction is still awaiting the account's signature.
 * @param {Transaction} transaction - The transaction object.
 * @param {PublicAccount} currentAccount - The account to check.
 * @param {Object} [options] - Signature check options.
 * @param {boolean} [options.isCurrentAccountMultisig=false] - Whether the checked account is multisig.
 * @returns {boolean} A boolean indicating whether the transaction is awaiting a signature by the account.
 */
export const isTransactionAwaitingSignatureByAccount = (transaction, currentAccount, options = {}) => {
	const { isCurrentAccountMultisig = false } = options;

	if (transaction.type !== TransactionType.AGGREGATE_BONDED || isCurrentAccountMultisig)
		return false;

	const isSignedByAccount = transaction.signerPublicKey === currentAccount.publicKey;
	const hasAccountCosignature = transaction.cosignatures.some(cosignature => cosignature.signerPublicKey === currentAccount.publicKey);

	return !isSignedByAccount && !hasAccountCosignature;
};

/**
 * Checks if a transaction is an outgoing transaction.
 * @param {Transaction} transaction - Transaction.
 * @param {PublicAccount} currentAccount - Current account.
 * @returns {boolean} A boolean indicating whether the transaction is an outgoing transaction.
 */
export const isOutgoingTransaction = (transaction, currentAccount) => transaction.signerAddress === currentAccount.address;

/**
 * Checks if a transaction is an incoming transaction.
 * @param {Transaction} transaction - Transaction.
 * @param {PublicAccount} currentAccount - Current account.
 * @returns {boolean} A boolean indicating whether the transaction is an incoming transaction.
 */
export const isIncomingTransaction = (transaction, currentAccount) => transaction.recipientAddress === currentAccount.address;

/**
 * Creates a Symbol transaction object from a transaction payload string.
 * @param {string} payload - The transaction payload string.
 * @returns {object} Resulting Symbol transaction object.
 */
export const symbolTransactionFromPayload = payload => {
	const transactionHex = utils.hexToUint8(payload);

	return TransactionFactory.deserialize(transactionHex);
};

/**
 * Creates a payload string from a Symbol transaction object.
 * @param {object} symbolTransaction - The Symbol transaction object.
 * @returns {string} The resulting payload string.
 */
export const symbolTransactionToPayload = symbolTransaction => {
	const bytes = symbolTransaction.serialize();

	return utils.uint8ToHex(bytes);
};

/**
 * Creates a payload string from a transaction.
 * @param {Transaction} transaction - Transaction.
 * @param {string} networkIdentifier - Network identifier.
 * @returns {string} The resulting payload string.
 */
export const transactionToPayload = (transaction, networkIdentifier) => {
	const symbolTransaction = transactionToSymbol(transaction, { networkIdentifier });

	return symbolTransactionToPayload(symbolTransaction);
};

/**
 * Encodes a plain text message into a payload HEX string.
 * @param {string} messageText - The message text.
 * @returns {string} The resulting payload HEX string.
 */
export const encodePlainMessage = messageText => {
	const bytes = new TextEncoder().encode(messageText);

	return Buffer.from([MessageType.PlainText, ...bytes]).toString('hex');
};

/**
 * Decodes a plain text message from a payload HEX string.
 * @param {string} messagePayloadHex - The message payload HEX string.
 * @returns {string} The resulting message text.
 */
export const decodePlainMessage = messagePayloadHex => {
	const messageBytes = Buffer.from(messagePayloadHex, 'hex');

	return Buffer.from(messageBytes.subarray(1)).toString();
};

/**
 * Maps the Symbol  transaction message type to a generic message kind.
 * @param {number} type - The message type.
 * @returns {MessageKind} The message kind.
 */
export const getMessageKind = type => {
	if (type === MessageType.PlainText)
		return MessageKind.PLAIN;

	if (type === MessageType.EncryptedText)
		return MessageKind.ENCRYPTED;

	return MessageKind.RAW;
};

/**
 * Creates a delegated harvesting request message.
 * The persistent harvesting delegation payload is encrypted with a random ephemeral key towards the
 * node public key, so the harvester account's own key is not required. The node associates the
 * delegation with the account that signs the carrying transfer transaction. This keeps the message
 * usable for multisig accounts, which have no private key available in the wallet.
 * @param {string} nodePublicKey - Node public key to delegate harvesting to.
 * @param {string} remotePrivateKey - The remote account private key.
 * @param {string} vrfPrivateKey - VRF private key.
 * @returns {string} The resulting payload HEX string.
 */
export const encodeDelegatedHarvestingMessage = (nodePublicKey, remotePrivateKey, vrfPrivateKey) => {
	const ephemeralKeyPair = new SymbolFacade.KeyPair(PrivateKey.random());
	const messageEncoder = new MessageEncoder(ephemeralKeyPair);
	const remoteKeyPair = new SymbolFacade.KeyPair(new PrivateKey(remotePrivateKey));
	const vrfKeyPair = new SymbolFacade.KeyPair(new PrivateKey(vrfPrivateKey));
	const encodedBytes = messageEncoder.encodePersistentHarvestingDelegation(new PublicKey(nodePublicKey), remoteKeyPair, vrfKeyPair);

	return Buffer.from(encodedBytes).toString('hex');
};

/**
 * Wraps inner transactions in an aggregate bonded + hash lock bundle for multisig announcement.
 * @param {Transaction[]} innerTransactions - The inner transactions signed by the multisig account.
 * @param {object} options - The bundle options.
 * @param {PublicAccount} options.currentAccount - The initiating cosignatory account.
 * @param {NetworkProperties} options.networkProperties - The network properties.
 * @param {object} options.metadata - The bundle metadata. Must contain a `type`.
 * @returns {TransactionBundle} The hash lock + aggregate bonded transaction bundle.
 */
export const createMultisigAggregateBundle = (innerTransactions, options) => {
	const { currentAccount, networkProperties, metadata } = options;
	const transactionFee = createTransactionFee(networkProperties, '0');

	const hashLockTransaction = {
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
		fee: transactionFee,
		deadline: createDeadline(SINGLE_TRANSACTION_DEADLINE_HOURS, networkProperties.epochAdjustment),
		aggregateHash: EMPTY_AGGREGATE_HASH
	};

	const aggregateBondedTransaction = {
		type: TransactionType.AGGREGATE_BONDED,
		innerTransactions,
		signerPublicKey: currentAccount.publicKey,
		signerAddress: currentAccount.address,
		fee: transactionFee,
		deadline: createDeadline(MULTISIG_TRANSACTION_DEADLINE_HOURS, networkProperties.epochAdjustment)
	};

	return new TransactionBundle([hashLockTransaction, aggregateBondedTransaction], metadata);
};

/**
 * Encrypts a message with a recipient public key and a sender private key.
 * @param {string} messageText - The message text.
 * @param {string} recipientPublicKey - The recipient public key.
 * @param {string} privateKey - Current account private key.
 * @returns {string} The resulting payload HEX string.
 */
export const encryptMessage = (messageText, recipientPublicKey, privateKey) => {
	const _privateKey = new PrivateKey(privateKey);
	const _recipientPublicKey = new PublicKey(recipientPublicKey);
	const keyPair = new SymbolFacade.KeyPair(_privateKey);
	const messageEncoder = new MessageEncoder(keyPair);
	const messageBytes = Buffer.from(messageText, 'utf-8');
	const encodedBytes = messageEncoder.encodeDeprecated(_recipientPublicKey, messageBytes);

	return Buffer.from(encodedBytes).toString('hex');
};

/**
 * Decrypts a message with sender or recipient public key and current account private key.
 * @param {string} encryptedMessageHex - The encrypted message HEX string.
 * @param {string} senderOrRecipientPublicKey - The sender or recipient public key.
 * @param {string} privateKey - Current account private key.
 * @returns {string} The resulting message text.
 */
export const decryptMessage = (encryptedMessageHex, senderOrRecipientPublicKey, privateKey) => {
	const _privateKey = new PrivateKey(privateKey);
	const _senderOrRecipientPublicKey = new PublicKey(senderOrRecipientPublicKey);
	const keyPair = new SymbolFacade.KeyPair(_privateKey);
	const messageEncoder = new MessageEncoder(keyPair);
	const messageBytes = Buffer.from(encryptedMessageHex, 'hex');
	const { message } = messageEncoder.tryDecodeDeprecated(_senderOrRecipientPublicKey, messageBytes);

	return Buffer.from(message).toString('utf-8');
};

/**
 * Filters transactions by keeping only the transactions which signer is not blacklisted.
 * @param {Transaction[]} transactions - The transactions array.
 * @param {PublicAccount[]} blackList - The blacklisted contacts array.
 * @returns {Transaction[]} The filtered transactions array.
 */
export const removeBlockedTransactions = (transactions, blackList) => {
	return transactions.filter(transaction => blackList.every(contact => contact.address !== transaction.signerAddress));
};

/**
 * Filters transactions by keeping only the transactions which signer is blacklisted.
 * @param {Transaction[]} transactions - The transactions array.
 * @param {PublicAccount[]} blackList - The blacklisted contacts array.
 * @returns {Transaction[]} The filtered transactions array.
 */
export const removeAllowedTransactions = (transactions, blackList) => {
	return transactions.filter(transaction => blackList.some(contact => contact.address === transaction.signerAddress));
};

/**
 * Signs a transaction bundle with a private key.
 * @param {string} networkIdentifier - The network identifier.
 * @param {TransactionBundle} transactionBundle - The transaction bundle object.
 * @param {string} privateKey - The signer account private key.
 * @returns {TransactionBundle} The signed transaction bundle.
 */
export const signTransactionBundle = (networkIdentifier, transactionBundle, privateKey) => {
	if (MULTISIG_BUNDLE_TYPES.includes(transactionBundle.metadata.type)) {
		// Sign aggregate bonded transaction
		const aggregateBondedTransaction = transactionBundle.transactions.find(tx => tx.type === TransactionType.AGGREGATE_BONDED);
		const signedAggregateBondedTransaction = signTransaction(networkIdentifier, aggregateBondedTransaction, privateKey);

		// Sign hash lock transaction
		const hashLockTransaction = transactionBundle.transactions.find(tx => tx.type === TransactionType.HASH_LOCK);
		hashLockTransaction.aggregateHash = signedAggregateBondedTransaction.hash;
		const signedHashLockTransaction = signTransaction(networkIdentifier, hashLockTransaction, privateKey);

		return new TransactionBundle([signedHashLockTransaction, signedAggregateBondedTransaction], transactionBundle.metadata);
	}

	const signedTransactions = transactionBundle.transactions.map(tx => signTransaction(networkIdentifier, tx, privateKey));

	return new TransactionBundle(signedTransactions, transactionBundle.metadata);
};

/**
 * Signs a transaction with a private key.
 * @param {string} networkIdentifier - The network identifier.
 * @param {Transaction} transaction - The transaction object.
 * @param {string} privateKey - The signer account private key.
 * @returns {SignedTransaction} The signed transaction.
 */
export const signTransaction = (networkIdentifier, transaction, privateKey) => {
	// Map transaction
	const transactionOptions = {
		networkIdentifier
	};
	const transactionObject = transactionToSymbol(transaction, transactionOptions);

	// Get signature
	const facade = new SymbolFacade(networkIdentifier);
	const keyPair = new SymbolFacade.KeyPair(new PrivateKey(privateKey));
	const signature = facade.signTransaction(keyPair, transactionObject);

	// Attach signature (this modifies transactionObject in place)
	facade.transactionFactory.constructor.attachSignature(transactionObject, signature);
	const hash = facade.hashTransaction(transactionObject).toString();

	// Serialize final transaction
	const hexPayload = utils.uint8ToHex(transactionObject.serialize());
	const jsonPayload = { payload: hexPayload };

	return {
		dto: jsonPayload,
		hash
	};
};

/**
 * Cosigns a partial transaction with a private key.
 * @param {NetworkProperties} networkProperties - Network properties.
 * @param {Transaction|SignedTransaction|CosignedTransaction} transaction - The transaction object.
 * @param {string} privateKey - The cosigner account private key.
 * @returns {CosignedTransaction} The cosigned transaction.
 */
export const cosignTransaction = (networkProperties, transaction, privateKey) => {
	const keyPair = new SymbolFacade.KeyPair(new PrivateKey(privateKey));
	const hash256 = new Hash256(transaction.hash);
	const signature = SymbolFacade.cosignTransactionHash(keyPair, hash256, true);

	return {
		dto: signature.toJson(),
		hash: transaction.hash
	};
};

/**
 * Creates a deadline object with a timestamp and adjusted timestamp.
 * @param {number} [hours=2] - The number of hours for the deadline from now.
 * @param {number} epochAdjustment - The epoch adjustment in seconds.
 * @returns {{ timestamp: number, adjusted: number }} The deadline object containing timestamp and adjusted timestamp.
 */
export const createDeadline = (hours = 2, epochAdjustment) => {
	const now = Date.now();
	const deadlineTimestamp = now + (hours * 60 * 60 * 1000);
	const adjustedDeadline = deadlineTimestamp - (epochAdjustment * 1000);

	return {
		timestamp: deadlineTimestamp,
		adjusted: adjustedDeadline
	};
};

/**
 * Calculates the transaction size.
 * @param {string} networkIdentifier - The network identifier.
 * @param {Transaction} transaction - The transaction object.
 * @returns {number} The transaction size in bytes.
 */
export const calculateTransactionSize = (networkIdentifier, transaction) => {
	const symbolTransaction = transactionToSymbol(transaction, { networkIdentifier });

	return symbolTransaction.size;
};

/**
 * Calculates the transaction fees for a given transaction.
 * @param {NetworkProperties} networkProperties - The network properties.
 * @param {number} size - The transaction size.
 * @returns {TransactionFees} The transaction fees.
 */
export const calculateTransactionFees = (networkProperties, size) => {
	const { transactionFees } = networkProperties;
	const { divisibility } = networkProperties.networkCurrency;

	const fast = (transactionFees.minFeeMultiplier + transactionFees.averageFeeMultiplier) * size;
	const medium = (transactionFees.minFeeMultiplier + (transactionFees.averageFeeMultiplier * 0.65)) * size;
	const slow = (transactionFees.minFeeMultiplier + (transactionFees.averageFeeMultiplier * 0.35)) * size;

	return {
		fast: absoluteToRelativeAmount(fast, divisibility),
		medium: absoluteToRelativeAmount(medium, divisibility),
		slow: absoluteToRelativeAmount(slow, divisibility)
	};
};

/**
 * Creates a fee object for a transaction.
 * @param {NetworkProperties} networkProperties - The network properties.
 * @param {number} amount - The fee amount in relative units.
 * @returns {BaseToken} The fee object containing amount, divisibility, id, and name.
 */
export const createTransactionFee = (networkProperties, amount) => {
	return {
		token: {
			amount,
			divisibility: networkProperties.networkCurrency.divisibility,
			id: networkProperties.networkCurrency.id,
			name: networkProperties.networkCurrency.name
		}
	};
};

/**
 * Calculates the fee a confirmed transaction actually paid.
 * The transaction size multiplied by the fee multiplier of the block it was included in.
 * @param {number} size - The transaction size in bytes.
 * @param {number} feeMultiplier - The fee multiplier of the block the transaction was included in.
 * @returns {string} The effective fee. Absolute amount.
 */
export const calculateEffectiveFee = (size, feeMultiplier) => {
	return (BigInt(size) * BigInt(feeMultiplier)).toString();
};

/**
 * Calculates the transaction fees for a given transaction.
 * @param {NetworkProperties} networkProperties - The network properties.
 * @param {number} size - The transaction size.
 * @returns {TransactionFees} The transaction fees.
 */
export const createTransactionFeeTiers = (networkProperties, size) => {
	const { transactionFees } = networkProperties;
	const { divisibility } = networkProperties.networkCurrency;

	const minFeeMultiplier = Number(transactionFees.minFeeMultiplier);
	const averageFeeMultiplier = Number(transactionFees.averageFeeMultiplier);

	const fastAbsoluteAmount = Math.round((minFeeMultiplier + averageFeeMultiplier) * size);
	const mediumAbsoluteAmount = Math.round((minFeeMultiplier + (averageFeeMultiplier * 0.65)) * size);
	const slowAbsoluteAmount = Math.round((minFeeMultiplier + (averageFeeMultiplier * 0.35)) * size);

	return {
		fast: createTransactionFee(
			networkProperties,
			absoluteToRelativeAmount(fastAbsoluteAmount, divisibility)
		),
		medium: createTransactionFee(
			networkProperties,
			absoluteToRelativeAmount(mediumAbsoluteAmount, divisibility)
		),
		slow: createTransactionFee(
			networkProperties,
			absoluteToRelativeAmount(slowAbsoluteAmount, divisibility)
		)
	};
};

/**
 * Calculates the expected amounts the accounts need to have to pay the fees and any locked amounts
 * for the transaction operation.
 * @param {Transaction[]} transactions - The transactions to send.
 * @param {TransactionFee[]} fees - The fee of each transaction to send.
 * @returns {ReservedAmounts} Amounts the accounts need to have to pay the fees and any locked amounts
 * for the transaction operation, by account address.
 */
export const calculateReservedAmounts = (transactions, fees) => {
	const reservedAmounts = {};

	transactions.forEach((transaction, index) => {
		const { token } = fees[index];
		const lockedAmount = transaction.type === TransactionType.HASH_LOCK ? transaction.token.amount : '0';
		const reservedAmount = reservedAmounts[transaction.signerAddress] ?? '0';

		reservedAmounts[transaction.signerAddress] = safeOperationWithRelativeAmounts(
			token.divisibility,
			[reservedAmount, token.amount, lockedAmount],
			(...amounts) => amounts.reduce((sum, amount) => sum + amount, 0n)
		);
	});

	return reservedAmounts;
};


/**
 * Gets unresolved data from transactions.
 * @param {Transaction[]} transactions - The transactions array.
 * @param {object} config - The configuration object.
 * @param {object.<string, string[]>} config.fieldsMap - The fields map.
 * @param {Function} config.mapNamespaceId - The namespace id mapper function.
 * @param {Function} config.mapAddressAlias - The address alias to namespace id mapper function.
 * @param {Function} config.mapTokenId - The token id mapper function.
 * @param {Function} config.mapTransactionType - The transaction type mapper function.
 * @param {Function} config.getBodyFromTransaction - The function to get the transaction body.
 * @param {Function} config.getTransactionLocation - The function to get the transaction location.
 * @param {Function} config.isAddressAlias - The function to check if an address is an alias.
 * @param {Function} config.isTokenAlias - The function to check if a token id is an alias.
 * @returns {{
 *   tokenIds: string[],
 *   namespaceIds: string[],
 *   addressAliasLocators: AliasLocator[],
 *   tokenAliasLocators: AliasLocator[]
 * }} The unresolved ids.
 */
export const getUnresolvedIdsFromTransactions = (transactions, config) => {
	const {
		fieldsMap,
		mapNamespaceId,
		mapAddressAlias,
		mapTokenId,
		mapTransactionType,
		getBodyFromTransaction,
		getTransactionLocation,
		isAddressAlias,
		isTokenAlias
	} = config;

	const tokenIds = [];
	const namespaceIds = [];
	const addressAliasLocators = [];
	const tokenAliasLocators = [];

	const pushAliasLocator = (aliasLocators, namespaceId, transaction, innerTransactionLocation) => {
		// Extract location from transaction. Populate location with the location of the inner transaction if provided.
		const location = getTransactionLocation(transaction);

		if (location && innerTransactionLocation)
			location.secondaryId = innerTransactionLocation.primaryId;

		// Create a unique key for the alias with location to avoid duplicates.
		const aliasLocatorKey = createAliasLocatorKey({ namespaceId, location });

		if (aliasLocators.some(aliasLocator => createAliasLocatorKey(aliasLocator) === aliasLocatorKey))
			return;

		// Push unresolved alias (namespaceId) with or without location.
		if (!location)
			aliasLocators.push({ namespaceId });
		else
			aliasLocators.push({ namespaceId, location });
	};

	const pushRawTokenId = (rawTokenId, transaction) => {
		if (isTokenAlias(rawTokenId))
			pushAliasLocator(tokenAliasLocators, mapTokenId(rawTokenId), transaction);
		else
			tokenIds.push(mapTokenId(rawTokenId));
	};

	transactions.forEach(item => {
		const transaction = getBodyFromTransaction(item);
		const transactionFieldsToResolve = fieldsMap[mapTransactionType(transaction.type)];

		if (isAggregateTransaction(transaction)) {
			const unresolved = getUnresolvedIdsFromTransactions(transaction.transactions, config);
			tokenIds.push(...unresolved.tokenIds);
			namespaceIds.push(...unresolved.namespaceIds);
			unresolved.addressAliasLocators.forEach(aliasLocator =>
				pushAliasLocator(addressAliasLocators, aliasLocator.namespaceId, item, aliasLocator.location));
			unresolved.tokenAliasLocators.forEach(aliasLocator =>
				pushAliasLocator(tokenAliasLocators, aliasLocator.namespaceId, item, aliasLocator.location));
		}

		if (!transactionFieldsToResolve)
			return;

		Object.keys(transactionFieldsToResolve).forEach(mode => {
			const fields = transactionFieldsToResolve[mode];

			fields.forEach(field => {
				const value = transaction[field];

				const processors = {
					address: value => {
						if (!isAddressAlias(value))
							return;

						pushAliasLocator(addressAliasLocators, mapAddressAlias(value), item);
					},
					addressArray: value => {
						if (!Array.isArray(value))
							return;

						value
							.filter(address => isAddressAlias(address))
							.forEach(address => pushAliasLocator(addressAliasLocators, mapAddressAlias(address), item));
					},
					mosaic: value => {
						const mosaicId = value?.mosaicId ?? value?.id ?? value;

						if (mosaicId)
							pushRawTokenId(mosaicId, item);
					},
					mosaicArray: value => {
						if (!Array.isArray(value))
							return;

						value.forEach(mosaic => {
							const mosaicId = mosaic?.mosaicId ?? mosaic?.id ?? mosaic;

							if (mosaicId)
								pushRawTokenId(mosaicId, item);
						});
					},
					namespace: value => {
						namespaceIds.push(mapNamespaceId(value));
					}
				};

				const handler = processors[mode];
				if (handler)
					handler(value);
			});
		});
	});

	return {
		tokenIds: [...new Set(tokenIds.flat())],
		namespaceIds: [...new Set(namespaceIds.flat())],
		addressAliasLocators,
		tokenAliasLocators
	};
};
