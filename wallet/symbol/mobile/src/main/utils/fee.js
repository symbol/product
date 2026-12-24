import { $t } from '@/app/localization';
import { safeOperationWithRelativeAmounts } from 'wallet-common-core';
import { calculateReservedAmounts as calculateEthereumReservedAmounts } from 'wallet-common-ethereum/src/utils/fee';
import { calculateReservedAmounts as calculateNemReservedAmounts } from 'wallet-common-nem/src/utils/fee';
import { calculateReservedAmounts as calculateSymbolReservedAmounts } from 'wallet-common-symbol/src/utils/transaction';

/** @typedef {import('@/app/types/Account').AccountInfo} AccountInfo */
/** @typedef {import('@/app/types/Alert').AlertData} AlertData */
/** @typedef {import('@/app/types/Network').ChainName} ChainName */
/** @typedef {import('@/app/types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('@/app/types/Transaction').AccountReservedAmountInfo} AccountReservedAmountInfo */
/** @typedef {import('@/app/types/Transaction').ReservedAmounts} ReservedAmounts */
/** @typedef {import('@/app/types/Transaction').ReservedAmountsInfo} ReservedAmountsInfo */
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

/**
 * Creates the reserved amount info of an account.
 * @param {AccountInfo} accountInfo - The account info.
 * @param {ReservedAmounts} reservedAmounts - Amounts the accounts need to have to pay the fees and any locked amounts
 * for the transaction operation, by account address.
 * @param {number} divisibility - The native currency divisibility.
 * @returns {AccountReservedAmountInfo} The reserved amount info.
 */
const createAccountReservedAmountInfo = (accountInfo, reservedAmounts, divisibility) => {
	const { address, balance } = accountInfo;
	const reservedAmount = reservedAmounts[address] ?? '0';
	const missingAmount = safeOperationWithRelativeAmounts(
		divisibility,
		[reservedAmount, balance],
		(required, available) => (required > available ? required - available : 0n)
	);

	return { reservedAmount, balance, isBalanceSufficient: missingAmount === '0' };
};

/**
 * Returns info whether the transaction signer (and in case of a multisig transaction, the sender) has enough balance
 * to pay the fees and any locked amounts. Contains the reserved amount and the actual balance of each account.
 * @param {object} options - The comparison options.
 * @param {ReservedAmounts|null} options.reservedAmounts - Amounts the accounts need to have to pay the fees and any
 * locked amounts for the transaction operation, by account address.
 * @param {AccountInfo|null} options.signerAccountInfo - The account info of the transaction signer.
 * @param {AccountInfo|null} options.senderAccountInfo - The account info of the transaction sender.
 * @param {NetworkProperties} options.networkProperties - The network properties.
 * @returns {ReservedAmountsInfo|null} Info whether the transaction signer (and in case of a multisig transaction, the sender)
 * has enough balance to pay the fees and any locked amounts, or null until the amounts and the balances are known.
 */
export const getReservedAmountsInfo = options => {
	const { reservedAmounts, signerAccountInfo, senderAccountInfo, networkProperties } = options;

	if (!reservedAmounts || !signerAccountInfo?.balance || !senderAccountInfo?.balance)
		return null;

	const { divisibility } = networkProperties.networkCurrency;
	const signer = createAccountReservedAmountInfo(signerAccountInfo, reservedAmounts, divisibility);
	const sender = createAccountReservedAmountInfo(senderAccountInfo, reservedAmounts, divisibility);

	return {
		isMultisigTransaction: signerAccountInfo.address !== senderAccountInfo.address,
		isBalanceSufficient: signer.isBalanceSufficient && sender.isBalanceSufficient,
		signer,
		sender
	};
};

/**
 * Creates alert data about the account that pays the fees. The alert is shown when the balance of the account
 * is not sufficient, or when there is a text about a multisig transaction.
 * @param {AccountReservedAmountInfo|undefined} accountReservedAmountInfo - Reserved amount info of the account
 * that pays the fees, or undefined until known.
 * @param {string|null} multisigText - Text about a multisig transaction, or null for a regular transaction.
 * @param {string} ticker - Fee currency ticker.
 * @returns {AlertData} Alert display data.
 */
export const createFeeAlertData = (accountReservedAmountInfo, multisigText, ticker) => {
	if (!accountReservedAmountInfo)
		return { isVisible: false };

	const { reservedAmount, balance, isBalanceSufficient } = accountReservedAmountInfo;

	if (!isBalanceSufficient) {
		const text = $t('component_feeSelector_alert_insufficientBalance_description', { requiredAmount: reservedAmount, balance, ticker });

		return { isVisible: true, text: multisigText ? `${text} ${multisigText}` : text, variant: 'danger' };
	}

	if (multisigText)
		return { isVisible: true, text: multisigText, variant: 'info' };

	return { isVisible: false };
};
