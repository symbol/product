/** @typedef {import('wallet-common-core/src/types/Transaction').TransactionFee} TransactionFee */
/** @typedef {import('wallet-common-core/src/types/Transaction').ReservedAmounts} ReservedAmounts */

/**
 * @typedef {Object} Transaction
 * @property {string} type - The transaction type.
 * @property {string} signerPublicKey - The public key of the transaction signer.
 * @property {string} signerAddress - The address of the transaction signer.
* @property {TransactionFee} fee - The transaction fee. Represents the maximum declared fee before transaction confirmation 
* or the actual network charge after confirmation.
 * @property {number} [deadline] - The transaction deadline.
 * @property {number} [timestamp] - Timestamp the transaction is confirmed.
 * @property {number} [height] - The block height the transaction is included in.
 * @property {string} [hash] - The transaction hash.
 */

/**
 * @typedef {Object} SignedTransactionDTO
 * @property {string} payload - The transaction payload.
 */

/**
 * @typedef {Object} CosignedTransactionDTO
 * @property {string} parentHash - The hash of the parent transaction.
 * @property {string} signerPublicKey - The public key of the cosigner.
 * @property {string} signature - The cosigner signature.
 * @property {string} version - The transaction version.
 */

/**
 * @typedef {Object} SignedTransaction
 * @property {SignedTransactionDTO} dto - Transaction data transfer object.
 * @property {string} hash - The transaction hash.
 */

/**
 * @typedef {Object} CosignedTransaction
 * @property {CosignedTransactionDTO} dto - Transaction data transfer object.
 * @property {string} hash - The transaction hash.
 */

/**
 * @typedef {Object} TransactionLocation
 * @property {string} height - The block height.
 * @property {number} primaryId - The primary id of the receipt source: the index of the transaction in the block plus 1.
 * @property {number} secondaryId - The secondary id of the receipt source: the index of the inner / embedded transaction
 * in the aggregate plus 1. 0 for non-embedded transactions.
 */

export default {};
