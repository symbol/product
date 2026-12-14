import { NEM_MESSAGE_TYPE, NEM_TRANSACTION_GROUP } from '../constants';
import { TRANSACTION_TYPE } from '../transaction/transaction-types';
import config from '@/app/config';
import { decodeTransactionMessage, truncateDecimals } from '@/app/utils/common';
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

const RAW_MESSAGE_PREFIX = 'fe';

const MESSAGE_TYPE_CODE = {
	PLAIN: 1,
	ENCRYPTED: 2
};

const SUPPLY_CHANGE_ACTION = {
	INCREASE: 1,
	DECREASE: 2
};

const COSIGNATORY_MODIFICATION_TYPE = {
	ADDITION: 1,
	DELETION: 2
};

const linkActionMap = {
	1: 'link',
	2: 'unlink'
};

/**
 * Fetches the transaction page.
 * @param {object} [searchParams] - Search parameters.
 * @returns {Promise<Page<TransactionListItem>>} The page of transactions.
 */
export const fetchTransactionPage = async searchParams => {
	const { filter, pageNumber, pageSize } = createSearchCriteria(searchParams);
	const { address, from, to } = filter;
	const isUnconfirmed = filter.group === NEM_TRANSACTION_GROUP.UNCONFIRMED;
	const endpoint = isUnconfirmed ? 'transactions/unconfirmed' : 'transactions';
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
	const transactionDTOs = await makeRequest(createSearchURL(createApiUrl(endpoint), searchCriteria));
	const options = { group: filter.group || NEM_TRANSACTION_GROUP.CONFIRMED, mosaic: filter.mosaic };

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
 * Converts a transaction DTO to a transaction list item. A multisig takes its value from the inner transaction.
 * @param {object} transactionDTO - The transaction DTO to convert.
 * @param {object} options - The mapping options.
 * @param {string} options.group - The transaction group.
 * @param {string} [options.mosaic] - The id of the mosaic to put first in the value.
 * @returns {TransactionListItem} The transaction list item.
 */
const transactionListItemFromDTO = (transactionDTO, options) => {
	const [innerTransactionDTO] = transactionDTO.embeddedTransactions ?? [];
	const isRequestedMosaic = mosaic => mosaic.id === options.mosaic;
	// The inner DTO of a multisig has no addresses, so it is merged over the outer one.
	const value = valueFromDTO({ ...transactionDTO, ...innerTransactionDTO })
		.sort((first, second) => Number(isRequestedMosaic(second)) - Number(isRequestedMosaic(first)));

	return {
		type: transactionDTO.transactionType,
		group: options.group,
		hash: transactionDTO.transactionHash,
		// The time the transaction was created.
		timestamp: transactionDTO.timestamp,
		deadline: transactionDTO.deadline,
		height: transactionDTO.height || null,
		senderAddress: transactionDTO.fromAddress,
		recipientAddress: transactionDTO.toAddress,
		fee: innerTransactionDTO ? multisigFeesFromDTO(transactionDTO).totalFee : transactionDTO.fee,
		amount: getNativeMosaicAmount(value),
		value
	};
};

/**
 * Converts a transaction DTO to a transaction info object. A multisig takes its body from the inner transaction
 * and adds the cosignatures and the fee parts.
 * @param {object} transactionDTO - The transaction DTO to convert.
 * @returns {TransactionInfo} The transaction info object.
 */
const transactionInfoFromDTO = transactionDTO => {
	const [innerTransactionDTO] = transactionDTO.embeddedTransactions ?? [];
	// The inner DTO of a multisig has no addresses, so it is merged over the outer one.
	const bodyDTO = { ...transactionDTO, ...innerTransactionDTO };
	const transactionInfo = {
		type: transactionDTO.transactionType,
		group: NEM_TRANSACTION_GROUP.CONFIRMED,
		hash: transactionDTO.transactionHash,
		// The time the transaction was created.
		timestamp: transactionDTO.timestamp,
		deadline: transactionDTO.deadline,
		height: transactionDTO.height || null,
		signerAddress: transactionDTO.fromAddress,
		signature: transactionDTO.signature,
		fee: transactionDTO.fee,
		amount: getNativeMosaicAmount(valueFromDTO(bodyDTO)),
		size: transactionDTO.size,
		version: transactionDTO.version,
		body: [bodyItemFromDTO(bodyDTO)],
		cosignatures: [],
		feesBreakdown: []
	};

	if (!innerTransactionDTO)
		return transactionInfo;

	const fees = multisigFeesFromDTO(transactionDTO);

	return {
		...transactionInfo,
		signerAddress: innerTransactionDTO.initiator,
		fee: fees.totalFee,
		cosignatures: innerTransactionDTO.signatures.map(cosignatureDTO => ({
			signerAddress: cosignatureDTO.signer,
			signature: cosignatureDTO.signature,
			fee: cosignatureDTO.fee
		})),
		feesBreakdown: [
			{ type: 'multisigFee', amount: fees.multisigFee },
			{ type: 'embeddedTransactionsFee', amount: fees.embeddedTransactionsFee },
			{ type: 'signaturesFee', amount: fees.signaturesFee },
			{ type: 'totalFee', amount: fees.totalFee }
		]
	};
};

/**
 * Converts a transaction DTO to a body item with the fields of its transaction type.
 * @param {object} transactionDTO - The transaction DTO to convert.
 * @returns {TransactionBodyItem} The body item.
 */
const bodyItemFromDTO = transactionDTO => {
	switch (transactionDTO.transactionType) {
	case TRANSACTION_TYPE.TRANSFER:
		return transferBodyItemFromDTO(transactionDTO);
	case TRANSACTION_TYPE.MOSAIC_DEFINITION:
		return mosaicDefinitionBodyItemFromDTO(transactionDTO);
	case TRANSACTION_TYPE.MOSAIC_SUPPLY_CHANGE:
		return mosaicSupplyChangeBodyItemFromDTO(transactionDTO);
	case TRANSACTION_TYPE.NAMESPACE_REGISTRATION:
		return namespaceRegistrationBodyItemFromDTO(transactionDTO);
	case TRANSACTION_TYPE.MULTISIG_ACCOUNT_MODIFICATION:
		return multisigAccountModificationBodyItemFromDTO(transactionDTO);
	case TRANSACTION_TYPE.ACCOUNT_KEY_LINK:
		return accountKeyLinkBodyItemFromDTO(transactionDTO);
	default:
		return baseBodyItemFromDTO(transactionDTO);
	}
};

const baseBodyItemFromDTO = transactionDTO => ({
	type: transactionDTO.transactionType,
	senderAddress: transactionDTO.fromAddress
});

const transferBodyItemFromDTO = transactionDTO => {
	const messageDTO = transactionDTO.value.find(item => item.message)?.message;

	return {
		...baseBodyItemFromDTO(transactionDTO),
		recipientAddress: transactionDTO.toAddress,
		mosaics: transactionDTO.value.filter(item => !item.message).map(mosaicFromDTO),
		message: messageFromDTO(messageDTO)
	};
};

const mosaicDefinitionBodyItemFromDTO = transactionDTO => {
	const [definitionDTO] = transactionDTO.value;

	return {
		...baseBodyItemFromDTO(transactionDTO),
		mosaicId: definitionDTO.mosaicNamespaceName,
		rentalFeeSink: transactionDTO.toAddress,
		rentalFee: definitionDTO.sinkFee
	};
};

const mosaicSupplyChangeBodyItemFromDTO = transactionDTO => {
	const [supplyChangeDTO] = transactionDTO.value;
	const { delta } = supplyChangeDTO;
	const isDecrease = supplyChangeDTO.supplyType === SUPPLY_CHANGE_ACTION.DECREASE;

	return {
		...baseBodyItemFromDTO(transactionDTO),
		mosaicId: supplyChangeDTO.namespaceName,
		delta: isDecrease ? -delta : delta
	};
};

const namespaceRegistrationBodyItemFromDTO = transactionDTO => {
	const [registrationDTO] = transactionDTO.value;

	return {
		...baseBodyItemFromDTO(transactionDTO),
		namespaceId: registrationDTO.namespaceName,
		rentalFeeSink: transactionDTO.toAddress,
		rentalFee: registrationDTO.sinkFee
	};
};

const multisigAccountModificationBodyItemFromDTO = transactionDTO => {
	const [modificationDTO] = transactionDTO.value;
	const getCosignatoryAddresses = modificationType => modificationDTO.modifications
		.filter(modification => modification.modificationType === modificationType)
		.map(modification => modification.cosignatoryAccount);

	return {
		...baseBodyItemFromDTO(transactionDTO),
		minApprovalDelta: modificationDTO.minCosignatories,
		addressAdditions: getCosignatoryAddresses(COSIGNATORY_MODIFICATION_TYPE.ADDITION),
		addressDeletions: getCosignatoryAddresses(COSIGNATORY_MODIFICATION_TYPE.DELETION)
	};
};

const accountKeyLinkBodyItemFromDTO = transactionDTO => {
	const [keyLinkDTO] = transactionDTO.value;

	return {
		...baseBodyItemFromDTO(transactionDTO),
		linkAction: linkActionMap[keyLinkDTO.mode],
		linkedPublicKey: keyLinkDTO.remoteAccount,
		linkedAccountAddress: keyLinkDTO.remoteAddress
	};
};

const valueFromDTO = transactionDTO => {
	switch (transactionDTO.transactionType) {
	case TRANSACTION_TYPE.TRANSFER:
		return transactionDTO.value.filter(item => !item.message).map(mosaicFromDTO);
	case TRANSACTION_TYPE.MOSAIC_DEFINITION:
	case TRANSACTION_TYPE.NAMESPACE_REGISTRATION:
		return [{
			id: config.PUBLIC_NATIVE_MOSAIC_ID,
			name: config.PUBLIC_NATIVE_MOSAIC_ID,
			amount: transactionDTO.value[0].sinkFee
		}];
	default:
		return [];
	}
};

const multisigFeesFromDTO = transactionDTO => {
	const [innerTransactionDTO] = transactionDTO.embeddedTransactions;
	const divisibility = config.PUBLIC_NATIVE_MOSAIC_DIVISIBILITY;
	const multisigFee = truncateDecimals(transactionDTO.fee, divisibility);
	const embeddedTransactionsFee = truncateDecimals(innerTransactionDTO.fee, divisibility);
	const signaturesFee = truncateDecimals(
		innerTransactionDTO.signatures.reduce((total, cosignatureDTO) => total + cosignatureDTO.fee, 0),
		divisibility
	);
	const totalFee = Number((multisigFee + embeddedTransactionsFee + signaturesFee).toFixed(divisibility));

	return {
		multisigFee,
		embeddedTransactionsFee,
		signaturesFee,
		totalFee
	};
};

const mosaicFromDTO = mosaicDTO => ({
	id: mosaicDTO.namespace,
	name: mosaicDTO.namespace,
	amount: mosaicDTO.amount
});

const messageFromDTO = messageDTO => {
	if (!messageDTO?.payload)
		return null;

	const { type, payload } = messageDTO;

	if (type === MESSAGE_TYPE_CODE.ENCRYPTED)
		return { type: NEM_MESSAGE_TYPE.ENCRYPTED, text: payload };

	if (payload.toLowerCase().startsWith(RAW_MESSAGE_PREFIX))
		return { type: NEM_MESSAGE_TYPE.RAW, text: payload.slice(RAW_MESSAGE_PREFIX.length) };

	return { type: NEM_MESSAGE_TYPE.PLAIN, text: decodeTransactionMessage(payload) };
};

const getNativeMosaicAmount = mosaics => mosaics.find(mosaic => mosaic.id === config.PUBLIC_NATIVE_MOSAIC_ID)?.amount ?? 0;
