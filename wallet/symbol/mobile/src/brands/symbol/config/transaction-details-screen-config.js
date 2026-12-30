import { MosaicTransactionActions } from '../screens/mosaic/components/MosaicTransactionActions';

/** @typedef {import('@/contract/types/Config').TransactionDetailsScreenConfig} TransactionDetailsScreenConfig */

/** @type {TransactionDetailsScreenConfig} */
export const transactionDetailsScreenConfig = {
	actionsByChain: {
		symbol: [{ id: 'mosaicTransactionActions', Component: MosaicTransactionActions }]
	}
};
