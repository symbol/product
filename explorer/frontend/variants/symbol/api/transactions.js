import { SYMBOL_MESSAGE_TYPE, SYMBOL_TRANSACTION_GROUP } from '../constants';
import { TRANSACTION_TYPE } from '../transaction/transaction-types';
import config from '@/app/config';
import {
	createApiUrl,
	createPage,
	createSearchCriteria,
	createSearchURL,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

/** @typedef {import('@/app/types/Transaction').TransactionBodyItem} TransactionBodyItem */
/** @typedef {import('@/app/types/Transaction').TransactionInfo} TransactionInfo */
/** @typedef {import('@/app/types/Transaction').TransactionListItem} TransactionListItem */
/**
 * @template T
 * @typedef {import('@/app/types/Page').Page<T>} Page
 */

const EMPTY_MOSAIC_ID = '0000000000000000';

const SUPPLY_CHANGE_ACTION = {
	INCREASE: 'increase',
	DECREASE: 'decrease'
};

/**
 * Fetches the transaction page.
 * @param {object} [searchParams] - Search parameters.
 * @returns {Promise<Page<TransactionListItem>>} The page of transactions.
 */
export const fetchTransactionPage = async searchParams => {
	const { filter, pageNumber, pageSize } = createSearchCriteria(searchParams);

	if (filter.group === SYMBOL_TRANSACTION_GROUP.UNCONFIRMED)
		return fetchUnconfirmedTransactionPage(pageNumber, pageSize);

	const { address, from, to } = filter;
	const requestFilter = {
		transactionTypes: filter.types,
		mosaic: filter.mosaic,
		height: filter.height
	};

	// With an account address, "from" and "to" select the transactions between that account and the other one.
	if (address && from) {
		requestFilter.senderAddress = from;
		requestFilter.recipientAddress = address;
	} else if (address && to) {
		requestFilter.senderAddress = address;
		requestFilter.recipientAddress = to;
	} else {
		requestFilter.address = address;
		requestFilter.senderAddress = from;
		requestFilter.recipientAddress = to;
	}

	const searchCriteria = { pageNumber, pageSize, filter: requestFilter };
	const transactionDTOs = await makeRequest(createSearchURL(createApiUrl('transactions'), searchCriteria));
	const options = { group: SYMBOL_TRANSACTION_GROUP.CONFIRMED, mosaic: filter.mosaic };

	return createPage(transactionDTOs, pageNumber, transactionDTO => transactionListItemFromDTO(transactionDTO, options));
};

/**
 * Fetches transaction info by hash.
 * @param {string} hash - Requested transaction hash.
 * @returns {Promise<TransactionInfo|null>} The transaction info, null when the transaction is not found.
 */
export const fetchTransactionInfo = createTryFetchInfoFunction(async hash => {
	const transactionDTO = await makeRequest(createApiUrl(`transaction/${hash}`));

	return transactionInfoFromDTO(transactionDTO);
});

/**
 * Fetches all unconfirmed transactions and cuts the requested page out of them.
 * @param {number} pageNumber - The page number.
 * @param {number} pageSize - The page size.
 * @returns {Promise<Page<TransactionListItem>>} The page of unconfirmed transactions.
 */
const fetchUnconfirmedTransactionPage = async (pageNumber, pageSize) => {
	const transactionDTOs = await makeRequest(createApiUrl('transactions/unconfirmed'));
	const offset = pageSize * (pageNumber - 1);
	const pageTransactionDTOs = transactionDTOs.slice(offset, offset + pageSize);
	const options = { group: SYMBOL_TRANSACTION_GROUP.UNCONFIRMED };

	return createPage(pageTransactionDTOs, pageNumber, transactionDTO => transactionListItemFromDTO(transactionDTO, options));
};

/**
 * Converts a transaction DTO to a transaction list item.
 * @param {object} transactionDTO - The transaction DTO to convert.
 * @param {object} options - The mapping options.
 * @param {string} options.group - The transaction group.
 * @param {string} [options.mosaic] - The id of the mosaic to put first in the value.
 * @returns {TransactionListItem} The transaction list item.
 */
const transactionListItemFromDTO = (transactionDTO, options) => {
	const isRequestedMosaic = mosaic => mosaic.id === options.mosaic;
	const mosaics = transferMosaicsFromDTO(transactionDTO)
		.sort((first, second) => Number(isRequestedMosaic(second)) - Number(isRequestedMosaic(first)));

	return {
		type: transactionDTO.transactionType,
		group: options.group,
		hash: transactionDTO.transactionHash,
		// The time the transaction was confirmed, null for an unconfirmed transaction.
		timestamp: transactionDTO.timestamp,
		deadline: transactionDTO.deadline,
		height: transactionDTO.height || null,
		senderAddress: transactionDTO.fromAddress,
		recipientAddress: transactionDTO.toAddress,
		fee: transactionDTO.fee,
		amount: getNativeMosaicAmount(mosaics),
		value: mosaics
	};
};

/**
 * Converts a transaction details DTO to a transaction info object.
 * @param {object} transactionDTO - The transaction details DTO to convert.
 * @returns {TransactionInfo} The transaction info object.
 */
const transactionInfoFromDTO = transactionDTO => {
	const mosaics = transferMosaicsFromDTO(transactionDTO);
	const cosignatures = (transactionDTO.cosignatures ?? []).map(cosignatureDTO => ({
		signerAddress: cosignatureDTO.signer,
		signature: cosignatureDTO.signature
	}));

	return {
		type: transactionDTO.transactionType,
		group: transactionDTO.group,
		hash: transactionDTO.transactionHash,
		// The time the transaction was confirmed, null for an unconfirmed transaction.
		timestamp: transactionDTO.timestamp,
		deadline: transactionDTO.deadline,
		height: transactionDTO.height || null,
		signerAddress: transactionDTO.fromAddress,
		signature: transactionDTO.signature,
		fee: transactionDTO.fee,
		amount: getNativeMosaicAmount(mosaics),
		size: transactionDTO.size,
		version: transactionDTO.version,
		body: transactionDTO.graphic.transactions.map(bodyItemFromDTO),
		cosignatures
	};
};

/**
 * Converts a body item DTO to a body item with the fields of its transaction type.
 * @param {object} bodyItemDTO - The body item DTO to convert.
 * @returns {TransactionBodyItem} The body item.
 */
const bodyItemFromDTO = bodyItemDTO => {
	switch (bodyItemDTO.type) {
	case TRANSACTION_TYPE.TRANSFER:
		return transferBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.NAMESPACE_REGISTRATION:
		return namespaceRegistrationBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.ADDRESS_ALIAS:
		return addressAliasBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MOSAIC_ALIAS:
		return mosaicAliasBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MOSAIC_DEFINITION:
		return mosaicDefinitionBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MOSAIC_SUPPLY_CHANGE:
		return mosaicSupplyChangeBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MOSAIC_SUPPLY_REVOCATION:
		return mosaicSupplyRevocationBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MULTISIG_ACCOUNT_MODIFICATION:
		return multisigAccountModificationBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.HASH_LOCK:
		return hashLockBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.SECRET_LOCK:
		return secretLockBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.SECRET_PROOF:
		return secretProofBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.ACCOUNT_ADDRESS_RESTRICTION:
		return accountAddressRestrictionBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.ACCOUNT_MOSAIC_RESTRICTION:
		return accountMosaicRestrictionBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.ACCOUNT_OPERATION_RESTRICTION:
		return accountOperationRestrictionBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.ACCOUNT_KEY_LINK:
	case TRANSACTION_TYPE.VRF_KEY_LINK:
	case TRANSACTION_TYPE.NODE_KEY_LINK:
		return keyLinkBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.VOTING_KEY_LINK:
		return votingKeyLinkBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MOSAIC_ADDRESS_RESTRICTION:
		return mosaicAddressRestrictionBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MOSAIC_GLOBAL_RESTRICTION:
		return mosaicGlobalRestrictionBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.ACCOUNT_METADATA:
		return accountMetadataBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.MOSAIC_METADATA:
		return mosaicMetadataBodyItemFromDTO(bodyItemDTO);
	case TRANSACTION_TYPE.NAMESPACE_METADATA:
		return namespaceMetadataBodyItemFromDTO(bodyItemDTO);
	default:
		return baseBodyItemFromDTO(bodyItemDTO);
	}
};

const baseBodyItemFromDTO = bodyItemDTO => ({
	type: bodyItemDTO.type,
	senderAddress: bodyItemDTO.sender
});

const transferBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		recipientAddress: detail.recipient,
		mosaics: detail.mosaics.map(mosaicFromDTO),
		message: messageFromDTO(detail.message)
	};
};

const namespaceRegistrationBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		namespaceId: detail.namespaceId,
		namespaceName: detail.namespaceName,
		registrationType: detail.registrationType,
		parentId: detail.parentId,
		duration: detail.duration
	};
};

const addressAliasBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		aliasAction: detail.aliasAction,
		namespaceId: detail.namespaceId,
		namespaceName: detail.namespaceName,
		address: detail.address
	};
};

const mosaicAliasBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		aliasAction: detail.aliasAction,
		namespaceId: detail.namespaceId,
		namespaceName: detail.namespaceName,
		mosaicId: detail.mosaicId
	};
};

const mosaicDefinitionBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		mosaicId: detail.mosaicId,
		divisibility: detail.divisibility,
		duration: detail.duration,
		nonce: detail.nonce,
		isSupplyMutable: detail.supplyMutable,
		isTransferable: detail.transferable,
		isRestrictable: detail.restrictable,
		isRevokable: detail.revokable
	};
};

const mosaicSupplyChangeBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;
	const delta = Number(detail.delta);

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		mosaicId: detail.mosaicId,
		delta: detail.action === SUPPLY_CHANGE_ACTION.DECREASE ? -delta : delta
	};
};

const mosaicSupplyRevocationBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	// A revocation moves the mosaic from the source account to the sender.
	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		senderAddress: bodyItemDTO.recipient,
		sourceAddress: detail.address,
		mosaic: mosaicFromDTO(detail.mosaics[0])
	};
};

const multisigAccountModificationBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		minApprovalDelta: detail.minApprovalDelta,
		minRemovalDelta: detail.minRemovalDelta,
		addressAdditions: detail.addressAdditions,
		addressDeletions: detail.addressDeletions
	};
};

const hashLockBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		duration: detail.duration,
		aggregateHash: detail.hash,
		mosaic: mosaicFromDTO(detail.mosaics[0])
	};
};

const secretLockBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		recipientAddress: detail.recipient,
		duration: detail.duration,
		secret: detail.secret,
		hashAlgorithm: detail.hashAlgorithm,
		mosaic: mosaicFromDTO(detail.mosaics[0])
	};
};

const secretProofBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		recipientAddress: detail.recipient,
		secret: detail.secret,
		proof: detail.proof,
		hashAlgorithm: detail.hashAlgorithm
	};
};

const accountAddressRestrictionBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		restrictionFlags: detail.restrictionFlags,
		restrictionType: detail.restrictionType,
		restrictionAddressAdditions: detail.restrictionAddressAdditions,
		restrictionAddressDeletions: detail.restrictionAddressDeletions
	};
};

const accountMosaicRestrictionBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		restrictionFlags: detail.restrictionFlags,
		restrictionType: detail.restrictionType,
		restrictionMosaicAdditions: detail.restrictionMosaicAdditions,
		restrictionMosaicDeletions: detail.restrictionMosaicDeletions
	};
};

const accountOperationRestrictionBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		restrictionFlags: detail.restrictionFlags,
		restrictionType: detail.restrictionType,
		restrictionOperationAdditions: detail.restrictionOperationAdditions,
		restrictionOperationDeletions: detail.restrictionOperationDeletions
	};
};

const keyLinkBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		linkAction: detail.linkAction,
		linkedPublicKey: detail.linkedPublicKey,
		linkedAccountAddress: detail.linkedAccountAddress
	};
};

const votingKeyLinkBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		linkAction: detail.linkAction,
		linkedPublicKey: detail.linkedPublicKey,
		linkedAccountAddress: detail.linkedAccountAddress,
		startEpoch: detail.startEpoch,
		endEpoch: detail.endEpoch
	};
};

const mosaicAddressRestrictionBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		mosaicId: detail.mosaicId,
		mosaicNames: detail.mosaicAliasNames,
		targetAddress: detail.targetAddress,
		restrictionKey: detail.restrictionKey,
		previousRestrictionValue: detail.previousRestrictionValue,
		newRestrictionValue: detail.newRestrictionValue
	};
};

const mosaicGlobalRestrictionBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		mosaicId: detail.mosaicId,
		mosaicNames: detail.mosaicAliasNames,
		referenceMosaicId: detail.referenceMosaicId === EMPTY_MOSAIC_ID ? null : detail.referenceMosaicId,
		restrictionKey: detail.restrictionKey,
		previousRestrictionType: detail.previousRestrictionType,
		previousRestrictionValue: detail.previousRestrictionValue,
		newRestrictionType: detail.newRestrictionType,
		newRestrictionValue: detail.newRestrictionValue
	};
};

const accountMetadataBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		targetAddress: detail.targetAddress,
		scopedMetadataKey: detail.scopedMetadataKey,
		metadataValueDelta: detail.valueDelta,
		valueSizeDelta: detail.valueSizeDelta
	};
};

const mosaicMetadataBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		targetAddress: detail.targetAddress,
		scopedMetadataKey: detail.scopedMetadataKey,
		metadataValueDelta: detail.valueDelta,
		valueSizeDelta: detail.valueSizeDelta,
		targetMosaicId: detail.targetMosaicId,
		targetMosaicNames: detail.targetMosaicAliasNames
	};
};

const namespaceMetadataBodyItemFromDTO = bodyItemDTO => {
	const { detail } = bodyItemDTO;

	return {
		...baseBodyItemFromDTO(bodyItemDTO),
		targetAddress: detail.targetAddress,
		scopedMetadataKey: detail.scopedMetadataKey,
		metadataValueDelta: detail.valueDelta,
		valueSizeDelta: detail.valueSizeDelta,
		targetNamespaceId: detail.targetNamespaceId,
		namespaceName: detail.namespaceName
	};
};

const transferMosaicsFromDTO = transactionDTO => {
	if (transactionDTO.transactionType !== TRANSACTION_TYPE.TRANSFER)
		return [];

	return transactionDTO.value.filter(item => !item.message).map(mosaicFromDTO);
};

const mosaicFromDTO = mosaicDTO => ({
	id: mosaicDTO.id,
	name: mosaicDTO.name,
	amount: mosaicDTO.amount
});

const messageFromDTO = messageDTO => {
	if (!messageDTO)
		return null;

	return {
		type: messageDTO.type ?? SYMBOL_MESSAGE_TYPE.RAW,
		text: messageDTO.text
	};
};

const getNativeMosaicAmount = mosaics => mosaics.find(mosaic => mosaic.id === config.PUBLIC_NATIVE_MOSAIC_ID)?.amount ?? 0;
