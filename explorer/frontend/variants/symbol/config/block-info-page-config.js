import { BlockHashFields } from '../components/BlockHashFields';
import { BlockReceiptTable } from '../widgets/BlockReceiptTable';
import BlockTransactionTable from '@/app/widgets/BlockTransactionTable';

/** @typedef {import('@/contract/types/Config').BlockInfoPageConfig} BlockInfoPageConfig */

/** @type {BlockInfoPageConfig} */
export const blockInfoPageConfig = {
	fields: [
		{ id: 'hashes', Component: BlockHashFields }
	],
	contentSection: {
		titleLocaleKey: 'section_content',
		tabs: [
			{ id: 'transactions', localeKey: 'section_transactions', Component: BlockTransactionTable },
			{ id: 'receipts', localeKey: 'section_receipts', Component: BlockReceiptTable }
		]
	}
};
