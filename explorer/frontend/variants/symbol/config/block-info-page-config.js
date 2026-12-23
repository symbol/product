import { BlockHashFields } from '../components/BlockHashFields';
import BlockTransactionTable from '@/app/widgets/BlockTransactionTable';

/** @typedef {import('@/contract/types/Config').BlockInfoPageConfig} BlockInfoPageConfig */

/** @type {BlockInfoPageConfig} */
export const blockInfoPageConfig = {
	fields: [
		{ id: 'hashes', Component: BlockHashFields }
	],
	contentSection: {
		titleLocaleKey: 'section_transactions',
		tabs: [
			{ id: 'transactions', localeKey: 'section_transactions', Component: BlockTransactionTable }
		]
	}
};
