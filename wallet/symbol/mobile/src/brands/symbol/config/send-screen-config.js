import { getTotalFeeAmount } from '@/app/utils';

/** @typedef {import('@/contract/types/Config').SendScreenConfig} SendScreenConfig */

/** @type {SendScreenConfig} */
export const sendScreenConfig = {
	calculateReservedFeeAmount: ({ transactionFeeTiers, transactionSpeed }) =>
		getTotalFeeAmount(transactionFeeTiers, transactionSpeed)
};
