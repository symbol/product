import { safeOperationWithRelativeAmounts } from 'wallet-common-core';
import { calculateReservedAmounts as calculateEthereumReservedAmounts } from 'wallet-common-ethereum/src/utils/fee';
import { calculateReservedAmounts as calculateNemReservedAmounts } from 'wallet-common-nem/src/utils/fee';
import { calculateReservedAmounts as calculateSymbolReservedAmounts } from 'wallet-common-symbol/src/utils/transaction';

/** @typedef {import('@/app/types/Account').AccountInfo} AccountInfo */
/** @typedef {import('@/app/types/Network').ChainName} ChainName */
/** @typedef {import('@/app/types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('@/app/types/Transaction').ReservedAmounts} ReservedAmounts */
/** @typedef {import('@/app/types/Transaction').Transaction} Transaction */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTiers} TransactionFeeTiers */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTierLevel} TransactionFeeTierLevel */

/**
 * Calculates the total fee amount for a transaction based on the provided transaction fee tiers and selected speed.
 * @param {import('wallet-common-core/src/types/Transaction').TransactionFeeTiers[]} transactionFeeTiers - Array of transaction fee tiers.
 * @param {import('wallet-common-core/src/types/Transaction').TransactionFeeTierLevel} speed
 * - The selected transaction speed (e.g., 'slow', 'average', 'fast').
 * @returns {string} The total fee amount as a string.
 */
export const getTotalFeeAmount = (transactionFeeTiers, speed) => {
	const { divisibility } = transactionFeeTiers[0][speed].token;

	return safeOperationWithRelativeAmounts(
		divisibility,
		transactionFeeTiers.map(feeTier => feeTier[speed].token.amount),
		(...args) => args.reduce((a, b) => a + b, 0n)
	);
};

/**
 * Calculates the expected amounts the accounts need to have to pay the fees and any locked amounts
 * for the transaction operation.
 * @param {object} options - The calculation options.
 * @param {ChainName} options.chainName - The name of the blockchain (e.g., 'symbol', 'ethereum').
 * @param {Transaction[]} options.transactions - Array of transactions to send.
 * @param {TransactionFeeTiers[]} options.transactionFeeTiers - Array of transaction fee tiers.
 * @param {TransactionFeeTierLevel} options.speed - The selected transaction speed.
 * @param {NetworkProperties} options.networkProperties - The network properties.
 * @param {AccountInfo} options.senderAccountInfo - The account info of the transaction sender.
 * @returns {ReservedAmounts} Amounts the accounts need to have to pay the fees and any locked amounts
 * for the transaction operation, by account address.
 */
export const calculateReservedAmounts = options => {
	const { chainName, transactions, transactionFeeTiers, speed, networkProperties, senderAccountInfo } = options;
	const fees = transactionFeeTiers.map(feeTiers => feeTiers[speed]);

	if (chainName === 'symbol')
		return calculateSymbolReservedAmounts(transactions, fees);

	if (chainName === 'ethereum')
		return calculateEthereumReservedAmounts(transactions, fees);

	if (chainName === 'nem')
		return calculateNemReservedAmounts(transactions, fees, networkProperties, senderAccountInfo);

	throw new Error(`Unsupported chain name: ${chainName}`);
};
