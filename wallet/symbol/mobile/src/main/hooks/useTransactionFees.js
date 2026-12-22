import { useAsyncManager, useEventCallback } from '@/app/hooks';
import { isEqual } from 'lodash';
import { useEffect, useRef } from 'react';

/** @typedef {import('@/app/types/Wallet').WalletController} WalletController */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTiers} TransactionFeeTiers */
/** @typedef {import('@/app/types/Transaction').TransactionBundle} TransactionBundle */

const FEE_CALCULATION_INTERVAL = 1000;

/**
 * Return type for useTransactionFees hook.
 * @typedef {object} UseTransactionFeesReturnType
 * @property {TransactionFeeTiers[]|null} data - The last calculated fee tiers of each transaction.
 * @property {boolean} isReady - Whether the fee tiers are calculated for the current dependencies.
 */

/**
 * React hook that calculates transaction fees. Recalculates when a dependency changes, at most once per interval,
 * and reports the fees as ready only while they belong to the current dependencies.
 * @param {object} params - Hook parameters.
 * @param {function(): Promise<TransactionBundle>} params.createTransaction - A callback function that creates
 * and returns a transaction object.
 * @param {WalletController} params.walletController - The wallet controller instance.
 * @param {boolean} params.isActive - Whether the transaction can be created from the current values.
 * @param {Array} params.dependencies - The values the transaction is created from.
 * @returns {UseTransactionFeesReturnType}
 */
export const useTransactionFees = ({ createTransaction, walletController, isActive, dependencies }) => {
	const lastCalculationTimeRef = useRef(0);
	const calculationManager = useAsyncManager({
		callback: async () => {
			const transaction = await createTransaction();
			const fees = await walletController.modules.transfer.calculateTransactionFees(transaction);

			return { fees, dependencies };
		},
		defaultData: { fees: null, dependencies: null },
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
	}, [isActive, calculate, ...dependencies]);

	return {
		data: calculation.fees,
		isReady: isActive && isEqual(calculation.dependencies, dependencies)
	};
};
