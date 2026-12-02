import { getTotalFeeAmount } from '@/app/utils';
import { calculateReservedFeeAmount } from 'wallet-common-nem/src/utils/fee';

/** @typedef {import('@/contract/types/Config').SendScreenConfig} SendScreenConfig */
/** @typedef {import('wallet-common-nem/src/types/Account').AccountInfo} AccountInfo */
/** @typedef {import('wallet-common-nem/src/types/Network').NetworkProperties} NetworkProperties */

/** @type {SendScreenConfig} */
export const sendScreenConfig = {
	calculateReservedFeeAmount: ({ transactionFeeTiers, transactionSpeed, senderAccountInfo, networkProperties }) =>
		calculateReservedFeeAmount(
			getTotalFeeAmount(transactionFeeTiers, transactionSpeed),
			/** @type {AccountInfo} */ (senderAccountInfo),
			/** @type {NetworkProperties} */ (networkProperties)
		)
};
