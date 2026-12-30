import { useAsyncManager, useEventCallback } from '@/app/hooks';
import { calculateReservedAmounts } from '@/app/utils';
import { isEqual } from 'lodash';
import { useEffect, useRef } from 'react';

/** @typedef {import('@/app/types/Account').AccountInfo} AccountInfo */
/** @typedef {import('@/app/types/Wallet').WalletController} WalletController */
/** @typedef {import('@/app/types/Transaction').ReservedAmounts} ReservedAmounts */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTierLevel} TransactionFeeTierLevel */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTiers} TransactionFeeTiers */
/** @typedef {import('@/app/types/Transaction').TransactionBundle} TransactionBundle */

const FEE_CALCULATION_INTERVAL = 1000;

/**
 * Return type for useTransactionFees hook.
 * @typedef {object} UseTransactionFeesReturnType
 * @property {TransactionFeeTiers[]|null} data - The last calculated fee tiers of each transaction.
 * @property {ReservedAmounts|null} reservedAmounts - Amounts the accounts need to have to pay the fees and any locked
 * amounts for the transaction operation, by account address, or null when they were calculated without a sender or for
 * another sender.
 * @property {boolean} isReady - Whether the fee tiers are calculated for the current dependencies.
 */

/**
 * React hook that calculates transaction fees and the reserved amounts. Recalculates when a dependency changes,
 * at most once per interval, and reports the fees as ready only while they belong to the current dependencies.
 * @param {object} params - Hook parameters.
 * @param {function(): Promise<TransactionBundle>} params.createTransaction - A callback function that creates
 * and returns a transaction object.
 * @param {WalletController} params.walletController - The wallet controller instance.
 * @param {boolean} params.isActive - Whether the transaction can be created from the current values.
 * @param {Array} params.dependencies - The values the transaction is created from.
 * @param {TransactionFeeTierLevel} [params.transactionFeeTierLevel] - The fee tier level to calculate the reserved amounts for.
 * @param {AccountInfo} [params.senderAccountInfo] - The account info of the transaction sender, needed for the reserved amounts.
 * @returns {UseTransactionFeesReturnType}
 */
export const useTransactionFees = ({
	createTransaction,
	walletController,
	isActive,
	dependencies,
	transactionFeeTierLevel,
	senderAccountInfo
}) => {
	const lastCalculationTimeRef = useRef(0);
	const calculationManager = useAsyncManager({
		callback: async () => {
			const transaction = await createTransaction();
			const fees = await walletController.modules.transfer.calculateTransactionFees(transaction);

			return { fees, transaction, dependencies, senderAccountInfo };
		},
		defaultData: { fees: null, transaction: null, dependencies: null, senderAccountInfo: null },
		shouldShowErrorPopup: false
	});
	const calculation = calculationManager.data;
	const calculate = useEventCallback(() => {
		lastCalculationTimeRef.current = Date.now();
		calculationManager.call().catch(() => {});
	});

	useEffect(() => {
		if (!isActive)
			return;

		const delay = Math.max(0, lastCalculationTimeRef.current + FEE_CALCULATION_INTERVAL - Date.now());
		const timer = setTimeout(calculate, delay);

		return () => clearTimeout(timer);
	}, [isActive, calculate, senderAccountInfo?.address, ...dependencies]);

	const isSenderUnchanged = calculation.senderAccountInfo?.address === senderAccountInfo?.address;
	const reservedAmounts = calculation.fees && senderAccountInfo && isSenderUnchanged
		? calculateReservedAmounts({
			chainName: walletController.chainName,
			transactions: calculation.transaction.transactions,
			transactionFeeTiers: calculation.fees,
			speed: transactionFeeTierLevel,
			networkProperties: walletController.networkProperties,
			senderAccountInfo: calculation.senderAccountInfo
		})
		: null;

	return {
		data: calculation.fees,
		reservedAmounts,
		isReady: isActive && isEqual(calculation.dependencies, dependencies)
	};
};
