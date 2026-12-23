/** @typedef {import('@/app/types/Mosaic').Mosaic} Mosaic */

/**
 * @typedef {object} ReceiptListItem
 * @property {string} type - The receipt type.
 * @property {string|null} senderAddress - The address of the account that pays, null when no account pays.
 * @property {string|null} recipientAddress - The address of the account that receives, null when no account receives.
 * @property {Mosaic[]} mosaics - The mosaics of the receipt, an empty list when it has none.
 * @property {string|null} mosaicId - The id of the expired mosaic, null when no mosaic expired.
 * @property {string|null} namespaceId - The id of the expired or deleted namespace, null when there is none.
 */

export {};
