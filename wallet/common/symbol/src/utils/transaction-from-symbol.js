import { addressFromPublicKey, isRawAddressAlias } from './account';
import { networkTimestampToUnix } from './helper';
import { namespaceIdFromRaw, resolvedAddressFromRaw, resolvedTokenIdFromRaw } from './namespace';
import {
	getTokenAmount,
	isRawTokenIdAlias,
	isRestrictableFlag,
	isRevokableFlag,
	isSupplyMutableFlag,
	isTransferableFlag,
	tokenListFromDTO
} from './token';
import {
	createTransactionFee,
	decodePlainMessage,
	getMessageKind,
	getUnresolvedIdsFromTransactions,
	isIncomingTransaction,
	isOutgoingTransaction
} from './transaction';
import {
	AddressRestrictionFlagMessage,
	AliasActionMessage,
	LinkActionMessage,
	LockHashAlgorithmMessage,
	Message,
	MessageType,
	MosaicRestrictionFlagMessage,
	MosaicRestrictionTypeMessage,
	MosaicSupplyChangeActionMessage,
	NamespaceRegistrationTypeMessage,
	OperationRestrictionFlagMessage,
	TransactionType
} from '../constants';
import { models } from 'symbol-sdk/symbol';
import { absoluteToRelativeAmount, safeOperationWithRelativeAmounts } from 'wallet-common-core';
const { Transaction: SymbolTransaction } = models;

/** @typedef {import('../types/Account').PublicAccount} PublicAccount */
/** @typedef {import('../types/Token').TokenInfo} TokenInfo */
/** @typedef {import('../types/Namespace').AliasLocator} AliasLocator */
/** @typedef {import('../types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('../types/Transaction').Transaction} Transaction */

const mapMosaic = (mosaic, resolvedTokenIds) => ({
	id: mapMosaicId(mosaic.mosaicId, resolvedTokenIds),
	amount: BigInt(mosaic.amount.toString()).toString()
});

const mapAddress = (address, resolvedAddresses) => resolvedAddressFromRaw(address.toString(), resolvedAddresses);

const mapId = id => id.toString().replace('0x', '');

const mapMosaicId = (id, resolvedTokenIds) => resolvedTokenIdFromRaw(mapId(id), resolvedTokenIds);

const mapMetadataValue = array => Buffer.from(array).toString();

const mapMetadataKey = key => key.toString(16).toUpperCase();

const mapRestrictionKey = key => ('0000000000000000' + key.toString(16).toUpperCase()).slice(-16);

/**
 * Converts a transaction from the symbol-sdk format to the transaction object.
 * @param {SymbolTransaction} transaction - The transaction object from the symbol-sdk.
 * @param {object} config - The configuration object.
 * @param {NetworkProperties} config.networkProperties - The network properties.
 * @param {PublicAccount} config.currentAccount - The current account.
 * @param {object.<string, string>} config.resolvedAddresses - The alias locator key to account address map.
 * @param {object.<string, string>} config.resolvedTokenIds - The alias locator key to token id map.
 * @param {object.<string, string>} config.namespaceNames - The namespace id to namespace name map.
 * @param {object.<string, TokenInfo>} config.tokenInfos - The token id to token info map.
 * @param {string} [config.fillSignerPublickey] - The public key value, which is used if the signerPublicKey is empty.
 * @param {boolean} [config.isEmbedded] - A flag indicating if the transaction is embedded.
 * @returns {Transaction} The transaction object.
 */
export const transactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);

	switch (transaction.type.value) {
	case TransactionType.AGGREGATE_BONDED:
	case TransactionType.AGGREGATE_COMPLETE:
		return aggregateTransactionFromSymbol(transaction, config);
	case TransactionType.TRANSFER:
		return transferTransactionFromSymbol(transaction, config);
	case TransactionType.ADDRESS_ALIAS:
		return addressAliasTransactionFromSymbol(transaction, config);
	case TransactionType.MOSAIC_ALIAS:
		return mosaicAliasTransactionFromSymbol(transaction, config);
	case TransactionType.NAMESPACE_REGISTRATION:
		return namespaceRegistrationTransactionFromSymbol(transaction, config);
	case TransactionType.MOSAIC_DEFINITION:
		return mosaicDefinitionTransactionFromSymbol(transaction, config);
	case TransactionType.MOSAIC_SUPPLY_CHANGE:
		return mosaicSupplyChangeTransactionFromSymbol(transaction, config);
	case TransactionType.MOSAIC_SUPPLY_REVOCATION:
		return mosaicSupplyRevocationTransactionFromSymbol(transaction, config);
	case TransactionType.SECRET_LOCK:
		return secretLockTransactionFromSymbol(transaction, config);
	case TransactionType.HASH_LOCK:
		return hashLockTransactionFromSymbol(transaction, config);
	case TransactionType.SECRET_PROOF:
		return secretProofTransactionFromSymbol(transaction, config);
	case TransactionType.VRF_KEY_LINK:
		return vrfKeyLinkTransactionFromSymbol(transaction, config);
	case TransactionType.ACCOUNT_KEY_LINK:
		return accountKeyLinkTransactionFromSymbol(transaction, config);
	case TransactionType.NODE_KEY_LINK:
		return nodeKeyLinkTransactionFromSymbol(transaction, config);
	case TransactionType.VOTING_KEY_LINK:
		return votingKeyLinkTransactionFromSymbol(transaction, config);
	case TransactionType.MOSAIC_GLOBAL_RESTRICTION:
		return mosaicGlobalRestrictionTransactionFromSymbol(transaction, config);
	case TransactionType.MOSAIC_ADDRESS_RESTRICTION:
		return mosaicAddressRestrictionTransactionFromSymbol(transaction, config);
	case TransactionType.ACCOUNT_OPERATION_RESTRICTION:
		return accountOperationRestrictionTransactionFromSymbol(transaction, config);
	case TransactionType.ACCOUNT_ADDRESS_RESTRICTION:
		return accountAddressRestrictionTransactionFromSymbol(transaction, config);
	case TransactionType.ACCOUNT_MOSAIC_RESTRICTION:
		return accountMosaicRestrictionTransactionFromSymbol(transaction, config);
	case TransactionType.MULTISIG_ACCOUNT_MODIFICATION:
		return multisigAccountModificationTransactionFromSymbol(transaction, config);
	case TransactionType.ACCOUNT_METADATA:
		return accountMetadataTransactionFromSymbol(transaction, config);
	case TransactionType.NAMESPACE_METADATA:
		return namespaceMetadataTransactionFromSymbol(transaction, config);
	case TransactionType.MOSAIC_METADATA:
		return mosaicMetadataTransactionFromSymbol(transaction, config);
	}

	return baseTransaction;
};

const baseTransactionFromSymbol = (transaction, config) => {
	const { networkProperties } = config;
	const isSignerPublicKeyProvided =
		transaction.signerPublicKey?.toString() !== '0000000000000000000000000000000000000000000000000000000000000000';
	const signerPublicKey = isSignerPublicKeyProvided ? transaction.signerPublicKey.toString() : config.fillSignerPublickey;
	const signerAddress = signerPublicKey ? addressFromPublicKey(signerPublicKey, networkProperties.networkIdentifier) : null;
	const type = transaction.type.value;

	if (config.isEmbedded) {
		return {
			type,
			signerAddress,
			signerPublicKey
		};
	}

	return {
		type,
		deadline: {
			timestamp: networkTimestampToUnix(Number(transaction.deadline.value), networkProperties.epochAdjustment),
			adjusted: Number(transaction.deadline.value)
		},
		fee: transaction.fee
			? createTransactionFee(
				networkProperties,
				absoluteToRelativeAmount(Number(transaction.fee.value), networkProperties.networkCurrency.divisibility)
			)
			: null,
		signerAddress,
		signerPublicKey
	};
};

const aggregateTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const innerTransactions = transaction.transactions.map(innerTransaction =>
		transactionFromSymbol(innerTransaction, { ...config, isEmbedded: true }));

	// Calculate the total transferred amount of all inner transactions
	const innerTransactionAmounts = innerTransactions.map(transaction => transaction.amount || 0n);
	const addAmounts = (...amounts) => amounts.reduce((accumulator, amount) => accumulator + amount, 0n);
	const totalAmount = safeOperationWithRelativeAmounts(
		config.networkProperties.networkCurrency.divisibility,
		innerTransactionAmounts,
		addAmounts
	);

	const info = {
		...baseTransaction,
		amount: totalAmount,
		innerTransactions,
		cosignatures: transaction.cosignatures.map(cosignature => ({
			signerPublicKey: cosignature.signerPublicKey.toString(),
			signature: cosignature.signature.toString(),
			version: Number(cosignature.version)
		})),
		receivedCosignatures: transaction.cosignatures.map(cosignature =>
			addressFromPublicKey(cosignature.signerPublicKey.toString(), config.networkProperties.networkIdentifier))
	};

	return info;
};

const transferTransactionFromSymbol = (transaction, config) => {
	const { networkProperties, tokenInfos, currentAccount, resolvedAddresses, resolvedTokenIds } = config;
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const mosaics = transaction.mosaics.map(mosaic => mapMosaic(mosaic, resolvedTokenIds));
	const formattedTokens = tokenListFromDTO(mosaics, tokenInfos);
	const nativeTokenAmount = getTokenAmount(formattedTokens, networkProperties.networkCurrency.id);
	const transactionBody = {
		...baseTransaction,
		recipientAddress: mapAddress(transaction.recipientAddress, resolvedAddresses)
	};
	let resultAmount;

	const isIncoming = isIncomingTransaction(transactionBody, currentAccount);
	const isOutgoing = isOutgoingTransaction(transactionBody, currentAccount);

	if (nativeTokenAmount === '0' || (!isIncoming && !isOutgoing) || (isIncoming && isOutgoing))
		resultAmount = '0';
	else if (isIncoming && !isOutgoing)
		resultAmount = `${nativeTokenAmount}`;
	else if (!isIncoming && isOutgoing)
		resultAmount = `${-nativeTokenAmount}`;

	if (transaction.message?.length) {
		const messageType = transaction.message ? transaction.message[0] : null;
		const messagePayload = Buffer.from(transaction.message).toString('hex').toUpperCase();
		const messageText = messageType === MessageType.PlainText ? decodePlainMessage(messagePayload) : null;

		transactionBody.message = {
			type: messageType,
			kind: getMessageKind(messageType),
			text: messageText,
			payload: messagePayload
		};
	}

	return {
		...transactionBody,
		tokens: formattedTokens,
		amount: resultAmount
	};
};

const namespaceRegistrationTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const parentId = transaction.parentId ? mapId(transaction.parentId) : '';

	return {
		...baseTransaction,
		registrationType: NamespaceRegistrationTypeMessage[transaction.registrationType.value],
		namespaceName: Buffer.from(transaction.name).toString(),
		namespaceId: mapId(transaction.id),
		parentId: parentId !== '0000000000000000' ? parentId : null,
		duration: transaction.duration.value ? Number(transaction.duration.value) : Message.UNLIMITED
	};
};

const addressAliasTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const namespaceName = config.namespaceNames[mapId(transaction.namespaceId)];

	return {
		...baseTransaction,
		aliasAction: AliasActionMessage[transaction.aliasAction.value],
		namespaceId: mapId(transaction.namespaceId),
		namespaceName,
		address: mapAddress(transaction.address, config.resolvedAddresses)
	};
};

const mosaicAliasTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const namespaceName = config.namespaceNames[mapId(transaction.namespaceId)];

	return {
		...baseTransaction,
		aliasAction: AliasActionMessage[transaction.aliasAction.value],
		namespaceId: mapId(transaction.namespaceId),
		namespaceName,
		tokenId: mapId(transaction.mosaicId)
	};
};

const mosaicDefinitionTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);

	return {
		...baseTransaction,
		tokenId: mapId(transaction.id),
		divisibility: transaction.divisibility,
		duration: Number(transaction.duration),
		nonce: transaction.nonce.value,
		isSupplyMutable: isSupplyMutableFlag(transaction.flags.value),
		isTransferable: isTransferableFlag(transaction.flags.value),
		isRestrictable: isRestrictableFlag(transaction.flags.value),
		isRevokable: isRevokableFlag(transaction.flags.value)
	};
};

const mosaicSupplyChangeTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);

	return {
		...baseTransaction,
		tokenId: mapMosaicId(transaction.mosaicId, config.resolvedTokenIds),
		action: MosaicSupplyChangeActionMessage[transaction.action.value],
		delta: Number(transaction.delta)
	};
};

const mosaicSupplyRevocationTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const mosaic = mapMosaic(transaction.mosaic, config.resolvedTokenIds);
	const formattedTokens = tokenListFromDTO([mosaic], config.tokenInfos);
	const sourceAddress = mapAddress(transaction.sourceAddress, config.resolvedAddresses);

	return {
		...baseTransaction,
		tokenId: mosaic.id,
		token: formattedTokens[0],
		sourceAddress
	};
};

const multisigAccountModificationTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const addressAdditions = transaction.addressAdditions.map(address => mapAddress(address, config.resolvedAddresses));
	const addressDeletions = transaction.addressDeletions.map(address => mapAddress(address, config.resolvedAddresses));

	return {
		...baseTransaction,
		minApprovalDelta: transaction.minApprovalDelta,
		minRemovalDelta: transaction.minRemovalDelta,
		addressAdditions: addressAdditions,
		addressDeletions: addressDeletions
	};
};

const hashLockTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const mosaic = mapMosaic(transaction.mosaic, config.resolvedTokenIds);
	const [formattedToken] = tokenListFromDTO([mosaic], config.tokenInfos);

	return {
		...baseTransaction,
		duration: Number(transaction.duration),
		token: formattedToken,
		lockedAmount: formattedToken.amount,
		aggregateHash: transaction.hash.toString('hex')
	};
};

const secretLockTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const mosaic = mapMosaic(transaction.mosaic, config.resolvedTokenIds);
	const formattedTokens = tokenListFromDTO([mosaic], config.tokenInfos);
	const resolvedAddress = mapAddress(transaction.recipientAddress, config.resolvedAddresses);

	return {
		...baseTransaction,
		duration: Number(transaction.duration),
		secret: transaction.secret.toString(),
		recipientAddress: resolvedAddress,
		hashAlgorithm: LockHashAlgorithmMessage[transaction.hashAlgorithm.value],
		token: formattedTokens[0]
	};
};

const secretProofTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const resolvedAddress = mapAddress(transaction.recipientAddress, config.resolvedAddresses);

	return {
		...baseTransaction,
		hashAlgorithm: LockHashAlgorithmMessage[transaction.hashAlgorithm.value],
		recipientAddress: resolvedAddress,
		secret: transaction.secret.toString(),
		proof: Buffer.from(transaction.proof).toString('hex').toUpperCase()
	};
};

const accountAddressRestrictionTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const addressAdditions = transaction.restrictionAdditions.map(address => mapAddress(address, config.resolvedAddresses));
	const addressDeletions = transaction.restrictionDeletions.map(address => mapAddress(address, config.resolvedAddresses));

	return {
		...baseTransaction,
		restrictionType: AddressRestrictionFlagMessage[transaction.restrictionFlags.value],
		restrictionAddressAdditions: addressAdditions,
		restrictionAddressDeletions: addressDeletions
	};
};

const accountMosaicRestrictionTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);

	return {
		...baseTransaction,
		restrictionType: MosaicRestrictionFlagMessage[transaction.restrictionFlags.value],
		restrictionTokenAdditions: transaction.restrictionAdditions.map(id => mapMosaicId(id, config.resolvedTokenIds)),
		restrictionTokenDeletions: transaction.restrictionDeletions.map(id => mapMosaicId(id, config.resolvedTokenIds))
	};
};

const accountOperationRestrictionTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);

	return {
		...baseTransaction,
		restrictionType: OperationRestrictionFlagMessage[transaction.restrictionFlags.value],
		restrictionOperationAdditions: transaction.restrictionAdditions.map(operation => operation.value),
		restrictionOperationDeletions: transaction.restrictionDeletions.map(operation => operation.value)
	};
};

const mosaicAddressRestrictionTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const mosaicId = mapMosaicId(transaction.mosaicId, config.resolvedTokenIds);
	const tokenName = config.tokenInfos[mosaicId]?.name || null;
	const targetAddress = mapAddress(transaction.targetAddress, config.resolvedAddresses);

	return {
		...baseTransaction,
		restrictionKey: mapRestrictionKey(transaction.restrictionKey),
		newRestrictionValue: transaction.newRestrictionValue.toString(),
		previousRestrictionValue: transaction.previousRestrictionValue.toString(),
		tokenId: mosaicId,
		tokenName,
		targetAddress
	};
};

const mosaicGlobalRestrictionTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const rawReferenceMosaicId =
		mapId(transaction.referenceMosaicId) === '0000000000000000' ? transaction.mosaicId : transaction.referenceMosaicId;
	const referenceMosaicId = mapMosaicId(rawReferenceMosaicId, config.resolvedTokenIds);
	const tokenName = config.tokenInfos[referenceMosaicId]?.name || null;

	return {
		...baseTransaction,
		restrictionKey: mapRestrictionKey(transaction.restrictionKey),
		newRestrictionType: MosaicRestrictionTypeMessage[transaction.newRestrictionType.value],
		newRestrictionValue: transaction.newRestrictionValue.toString(),
		previousRestrictionType: MosaicRestrictionTypeMessage[transaction.previousRestrictionType.value],
		previousRestrictionValue: transaction.previousRestrictionValue.toString(),
		referenceTokenId: referenceMosaicId,
		tokenName
	};
};

const accountMetadataTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const targetAddress = mapAddress(transaction.targetAddress, config.resolvedAddresses);

	return {
		...baseTransaction,
		scopedMetadataKey: mapMetadataKey(transaction.scopedMetadataKey),
		targetAddress,
		metadataValue: mapMetadataValue(transaction.value),
		valueSizeDelta: transaction.valueSizeDelta
	};
};

const mosaicMetadataTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const mosaicId = mapMosaicId(transaction.targetMosaicId, config.resolvedTokenIds);
	const tokenName = config.tokenInfos[mosaicId]?.name || null;
	const targetAddress = mapAddress(transaction.targetAddress, config.resolvedAddresses);

	return {
		...baseTransaction,
		scopedMetadataKey: mapMetadataKey(transaction.scopedMetadataKey),
		targetTokenId: mosaicId,
		targetTokenName: tokenName,
		targetAddress,
		metadataValue: mapMetadataValue(transaction.value),
		valueSizeDelta: transaction.valueSizeDelta
	};
};

const namespaceMetadataTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const targetAddress = mapAddress(transaction.targetAddress, config.resolvedAddresses);
	const targetNamespaceId = mapId(transaction.targetNamespaceId);
	const namespaceName = config.namespaceNames[targetNamespaceId];

	return {
		...baseTransaction,
		scopedMetadataKey: mapMetadataKey(transaction.scopedMetadataKey),
		metadataValue: mapMetadataValue(transaction.value),
		valueSizeDelta: transaction.valueSizeDelta,
		targetNamespaceId: targetNamespaceId,
		namespaceName,
		targetAddress
	};
};

const votingKeyLinkTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const linkedPublicKey = transaction.linkedPublicKey.toString();
	const linkedAccountAddress = addressFromPublicKey(linkedPublicKey, config.networkProperties.networkIdentifier);

	return {
		...baseTransaction,
		linkAction: LinkActionMessage[transaction.linkAction.value],
		linkedPublicKey: linkedPublicKey,
		linkedAccountAddress,
		startEpoch: Number(transaction.startEpoch),
		endEpoch: Number(transaction.endEpoch)
	};
};

const vrfKeyLinkTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const linkedPublicKey = transaction.linkedPublicKey.toString();
	const linkedAccountAddress = addressFromPublicKey(linkedPublicKey, config.networkProperties.networkIdentifier);

	return {
		...baseTransaction,
		linkAction: LinkActionMessage[transaction.linkAction.value],
		linkedPublicKey,
		linkedAccountAddress
	};
};

const nodeKeyLinkTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const linkedPublicKey = transaction.linkedPublicKey.toString();
	const linkedAccountAddress = addressFromPublicKey(linkedPublicKey, config.networkProperties.networkIdentifier);

	return {
		...baseTransaction,
		linkAction: LinkActionMessage[transaction.linkAction.value],
		linkedPublicKey,
		linkedAccountAddress
	};
};

const accountKeyLinkTransactionFromSymbol = (transaction, config) => {
	const baseTransaction = baseTransactionFromSymbol(transaction, config);
	const linkedPublicKey = transaction.linkedPublicKey.toString();
	const linkedAccountAddress = addressFromPublicKey(linkedPublicKey, config.networkProperties.networkIdentifier);

	return {
		...baseTransaction,
		linkAction: LinkActionMessage[transaction.linkAction.value],
		linkedPublicKey,
		linkedAccountAddress
	};
};

/**
 * Extracts unresolved namespace IDs, mosaic IDs, and addresses from a list of symbol-sdk Transaction objects.
 *
 * For each Symbol transaction, it inspects specific fields (depending on the transaction type)
 * that may contain unresolved references (namespace IDs instead of resolved addresses,
 * or mosaic/namespace ids that require name resolution).
 *
 * Returns a unique set of referenced mosaic and namespace IDs, and the lists of address aliases and token aliases
 * identified by their namespace IDs with the transaction location at which they were observed.
 *
 * @param {Array<object>} transactions - Array of Symbol transactions (from symbol-sdk models).
 * @returns {{
 *   tokenIds: string[],
 *   namespaceIds: string[],
 *   addressAliasLocators: AliasLocator[],
 *   tokenAliasLocators: AliasLocator[]
 * }}
 * The unresolved identifiers aggregated from the provided Symbol transactions.
 * @see getUnresolvedIdsFromTransactions
 */
export const getUnresolvedIdsFromSymbolTransactions = transactions => {
	const fieldsMap = {
		[TransactionType.TRANSFER]: {
			address: ['recipientAddress'],
			mosaicArray: ['mosaics']
		},
		[TransactionType.ADDRESS_ALIAS]: {
			namespace: ['namespaceId']
		},
		[TransactionType.MOSAIC_ALIAS]: {
			namespace: ['namespaceId']
		},
		[TransactionType.MOSAIC_SUPPLY_CHANGE]: {
			mosaic: ['mosaicId']
		},
		[TransactionType.MOSAIC_SUPPLY_REVOCATION]: {
			address: ['sourceAddress'],
			mosaic: ['mosaic']
		},
		[TransactionType.MULTISIG_ACCOUNT_MODIFICATION]: {
			addressArray: ['addressAdditions', 'addressDeletions']
		},
		[TransactionType.HASH_LOCK]: {
			mosaic: ['mosaic']
		},
		[TransactionType.SECRET_LOCK]: {
			address: ['recipientAddress'],
			mosaic: ['mosaic']
		},
		[TransactionType.SECRET_PROOF]: {
			address: ['recipientAddress']
		},
		[TransactionType.ACCOUNT_ADDRESS_RESTRICTION]: {
			addressArray: ['restrictionAdditions', 'restrictionDeletions']
		},
		[TransactionType.ACCOUNT_MOSAIC_RESTRICTION]: {
			mosaicArray: ['restrictionAdditions', 'restrictionDeletions']
		},
		[TransactionType.MOSAIC_ADDRESS_RESTRICTION]: {
			address: ['targetAddress'],
			mosaic: ['mosaicId']
		},
		[TransactionType.MOSAIC_GLOBAL_RESTRICTION]: {
			mosaic: ['mosaicId', 'referenceMosaicId']
		},
		[TransactionType.ACCOUNT_METADATA]: {
			address: ['targetAddress']
		},
		[TransactionType.MOSAIC_METADATA]: {
			address: ['targetAddress'],
			mosaic: ['targetMosaicId']
		},
		[TransactionType.NAMESPACE_METADATA]: {
			address: ['targetAddress'],
			namespace: ['targetNamespaceId']
		}
	};

	const config = {
		fieldsMap,
		mapNamespaceId: id => mapId(id),
		mapAddressAlias: address => namespaceIdFromRaw(address.toString()),
		mapTokenId: id => mapId(id),
		mapTransactionType: type => type.value,
		getBodyFromTransaction: transaction => transaction,
		getTransactionLocation: () => undefined,
		isAddressAlias: address => isRawAddressAlias(address.toString()),
		isTokenAlias: id => isRawTokenIdAlias(mapId(id))
	};

	return getUnresolvedIdsFromTransactions(transactions, config);
};
