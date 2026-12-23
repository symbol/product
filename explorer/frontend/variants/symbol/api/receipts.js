import { createApiUrl, createPage, createSearchCriteria, createSearchURL, makeRequest } from '@/app/utils/server';

/** @typedef {import('../types/Receipt').ReceiptListItem} ReceiptListItem */
/**
 * @template T
 * @typedef {import('@/app/types/Page').Page<T>} Page
 */

const RECEIPT_TYPE = {
	HARVEST_FEE: 'harvestFee',
	INFLATION: 'inflation',
	MOSAIC_RENTAL_FEE: 'mosaicRentalFee',
	NAMESPACE_RENTAL_FEE: 'namespaceRentalFee',
	LOCK_HASH_CREATED: 'lockHashCreated',
	LOCK_HASH_COMPLETED: 'lockHashCompleted',
	LOCK_HASH_EXPIRED: 'lockHashExpired',
	LOCK_SECRET_CREATED: 'lockSecretCreated',
	LOCK_SECRET_COMPLETED: 'lockSecretCompleted',
	LOCK_SECRET_EXPIRED: 'lockSecretExpired',
	MOSAIC_EXPIRED: 'mosaicExpired',
	NAMESPACE_EXPIRED: 'namespaceExpired',
	NAMESPACE_DELETED: 'namespaceDeleted'
};

/**
 * Fetches the receipt page of a block.
 * @param {object} searchParams - Search parameters.
 * @returns {Promise<Page<ReceiptListItem>>} The page of receipts.
 */
export const fetchBlockReceiptPage = async searchParams => {
	const { height, ...pageParams } = searchParams;
	const searchCriteria = createSearchCriteria(pageParams);
	const url = createSearchURL(createApiUrl(`block/${height}/receipts`), searchCriteria);
	const receiptDTOs = await makeRequest(url);

	return createPage(receiptDTOs, searchCriteria.pageNumber, receiptListItemFromDTO);
};

/**
 * Converts a receipt DTO to a receipt list item.
 * @param {object} receiptDTO - The receipt DTO to convert.
 * @returns {ReceiptListItem} The receipt list item.
 */
const receiptListItemFromDTO = receiptDTO => {
	switch (receiptDTO.type) {
	case RECEIPT_TYPE.LOCK_HASH_CREATED:
	case RECEIPT_TYPE.LOCK_SECRET_CREATED:
		return balanceDebitReceiptListItemFromDTO(receiptDTO);
	case RECEIPT_TYPE.HARVEST_FEE:
	case RECEIPT_TYPE.LOCK_HASH_COMPLETED:
	case RECEIPT_TYPE.LOCK_HASH_EXPIRED:
	case RECEIPT_TYPE.LOCK_SECRET_COMPLETED:
	case RECEIPT_TYPE.LOCK_SECRET_EXPIRED:
		return balanceCreditReceiptListItemFromDTO(receiptDTO);
	case RECEIPT_TYPE.MOSAIC_RENTAL_FEE:
	case RECEIPT_TYPE.NAMESPACE_RENTAL_FEE:
		return balanceTransferReceiptListItemFromDTO(receiptDTO);
	case RECEIPT_TYPE.MOSAIC_EXPIRED:
		return mosaicExpiryReceiptListItemFromDTO(receiptDTO);
	case RECEIPT_TYPE.NAMESPACE_EXPIRED:
	case RECEIPT_TYPE.NAMESPACE_DELETED:
		return namespaceExpiryReceiptListItemFromDTO(receiptDTO);
	default:
		return baseReceiptListItemFromDTO(receiptDTO);
	}
};

const baseReceiptListItemFromDTO = receiptDTO => ({
	type: receiptDTO.type,
	senderAddress: null,
	recipientAddress: null,
	mosaics: receiptDTO.mosaics.map(mosaicDTO => ({
		id: mosaicDTO.id,
		name: mosaicDTO.name,
		amount: mosaicDTO.amount
	})),
	mosaicId: null,
	namespaceId: null
});

const balanceDebitReceiptListItemFromDTO = receiptDTO => ({
	...baseReceiptListItemFromDTO(receiptDTO),
	senderAddress: receiptDTO.targetAddress
});

const balanceCreditReceiptListItemFromDTO = receiptDTO => ({
	...baseReceiptListItemFromDTO(receiptDTO),
	recipientAddress: receiptDTO.targetAddress
});

const balanceTransferReceiptListItemFromDTO = receiptDTO => ({
	...baseReceiptListItemFromDTO(receiptDTO),
	senderAddress: receiptDTO.sender,
	recipientAddress: receiptDTO.to
});

const mosaicExpiryReceiptListItemFromDTO = receiptDTO => ({
	...baseReceiptListItemFromDTO(receiptDTO),
	mosaicId: receiptDTO.artifactId
});

const namespaceExpiryReceiptListItemFromDTO = receiptDTO => ({
	...baseReceiptListItemFromDTO(receiptDTO),
	namespaceId: receiptDTO.artifactId
});
