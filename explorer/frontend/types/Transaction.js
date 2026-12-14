/** @typedef {import('@/app/types/Mosaic').Mosaic} Mosaic */

/**
 * Generic transaction kind.
 * @typedef {'transfer' | 'aggregate' | 'revocation' | 'other'} TransactionKind
 */

/**
 * Transaction type info that contains data for UI display.
 * @typedef {object} TransactionTypeInfo
 * @property {TransactionKind} kind - Generic transaction kind.
 * @property {string} localeKey - Type name localization key.
 * @property {string} icon - Icon file name without extension.
 */

/**
 * @typedef {object} TransactionListItem
 * @property {string} type - The transaction type.
 * @property {string} group - The transaction status group (confirmed, unconfirmed, etc.).
 * @property {string|null} hash - The transaction hash, null when it is not known yet.
 * @property {string|null} timestamp - The transaction creation or confirmation timestamp, null when it is not known yet.
 * @property {string} deadline - The transaction deadline.
 * @property {number|null} height - The block height the transaction is included in, null when the transaction is not confirmed.
 * @property {string} senderAddress - The address of the account the transaction acts for.
 * @property {string|null} recipientAddress - The recipient address, null when the transaction has no recipient.
 * @property {number|null} fee - The transaction fee, null when it is not known yet.
 * @property {number} amount - The transferred native mosaic amount, 0 when there is none.
 * @property {Mosaic[]} value - The presentational field of the transaction value. The list of mosaics spent in this transaction.
 */

/**
 * A transaction list item from the perspective of an account (extends the generic transaction list item).
 * @typedef {TransactionListItem & {
 *   direction: 'incoming'|'outgoing'|null,
 *   accountAddress: string|null
 * }} AccountTransaction
 */

/**
 * @typedef {object} TransactionInfo
 * @property {string} type - The transaction type.
 * @property {string} group - The transaction status group (confirmed, unconfirmed, etc.).
 * @property {string} hash - The transaction hash.
 * @property {string|null} timestamp - The transaction creation or confirmation timestamp, null when it is not known yet.
 * @property {string} deadline - The transaction deadline.
 * @property {number|null} height - The block height the transaction is included in, null when the transaction is not confirmed.
 * @property {string} signerAddress - The address of the transaction signer.
 * @property {string} signature - The transaction signature.
 * @property {number|null} fee - The transaction fee, null when it is not known yet.
 * @property {number} amount - The transferred native mosaic amount, 0 when there is none.
 * @property {number} size - The transaction size in bytes.
 * @property {number} version - The transaction version.
 * @property {TransactionBodyItem[]} body - The body items, one for the transaction or one for each inner transaction.
 * @property {Cosignature[]} cosignatures - The cosignatures, an empty list when the transaction has none.
 * @property {FeesBreakdownItem[]} [feesBreakdown] - The detailed breakdown of the transaction fee.
 */

/**
 * @typedef {object} TransactionBodyItem
 * @property {string} type - The transaction type.
 * @property {string} senderAddress - The address of the account the transaction acts for. It is the transaction signer,
 * or the multisig account when cosigners sign for it.
 * @property {string} [recipientAddress] - The recipient address, set only for the transaction types with a recipient.
 */

/**
 * @typedef {object} Cosignature
 * @property {string} signerAddress - The address of the cosigner.
 * @property {string} signature - The cosigner signature.
 * @property {number} [fee] - The fee paid for the cosignature.
 */

/**
 * @typedef {object} FeesBreakdownItem
 * @property {string} type - The name of the fee.
 * @property {number} amount - The fee amount.
 */

/**
 * @typedef {object} AccountStateChange
 * @property {string} address - The account address.
 * @property {Array<'send'|'receive'|'none'>} action - The type of change for each mosaic.
 * @property {Mosaic[]} mosaic - The mosaics the account sends or receives. A received amount is positive, a sent amount is negative.
 */

export {};
