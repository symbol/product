import { fetchBlockReceiptPage } from '../api/receipts';
import Table from '@/app/components/Table';
import ValueAccount from '@/app/components/ValueAccount';
import ValueList from '@/app/components/ValueList';
import ValueMosaic from '@/app/components/ValueMosaic';
import ValueNamespace from '@/app/components/ValueNamespace';
import { usePagination } from '@/app/utils';
import { useTranslation } from 'next-i18next/pages';
import { useEffect } from 'react';

/** @typedef {import('@/app/types/Block').BlockInfo} BlockInfo */
/** @typedef {import('../types/Receipt').ReceiptListItem} ReceiptListItem */

/**
 * Renders the value cell of a receipt.
 * @param {ReceiptListItem} receipt - The receipt to render.
 * @returns {JSX.Element} The value cell.
 */
const renderReceiptValue = receipt => {
	if (receipt.mosaicId)
		return <ValueMosaic mosaicId={receipt.mosaicId} mosaicName={receipt.mosaicId} size="md" />;

	if (receipt.namespaceId)
		return <ValueNamespace namespaceId={receipt.namespaceId} namespaceName={receipt.namespaceId} size="md" />;

	return (
		<ValueList
			data={receipt.mosaics}
			max={2}
			direction="column"
			renderItem={item => <ValueMosaic mosaicId={item.id} mosaicName={item.name} amount={item.amount} isTickerShown />}
		/>
	);
};

/**
 * BlockReceiptTable component. Fetches the receipts of a block and displays them in a table.
 * @param {object} props - Component props.
 * @param {BlockInfo} props.blockInfo - The block the receipts belong to.
 * @returns {JSX.Element} BlockReceiptTable component.
 */
export const BlockReceiptTable = ({ blockInfo }) => {
	const { t } = useTranslation();
	const receiptPagination = usePagination(fetchBlockReceiptPage, [], { height: blockInfo.height });

	const tableColumns = [
		{
			key: 'type',
			size: '14rem',
			renderValue: value => t(`receiptType_${value}`)
		},
		{
			key: 'senderAddress',
			size: '20rem',
			renderValue: value => <ValueAccount address={value} size="md" />
		},
		{
			key: 'recipientAddress',
			size: '20rem',
			renderValue: value => <ValueAccount address={value} size="md" />
		},
		{
			key: 'mosaics',
			size: '20rem',
			renderTitle: () => t('table_field_value'),
			renderValue: (value, receipt) => renderReceiptValue(receipt)
		}
	];

	useEffect(() => {
		receiptPagination.initialRequest();
	}, [blockInfo.height]);

	return (
		<Table
			data={receiptPagination.data}
			columns={tableColumns}
			isLoading={receiptPagination.isLoading}
			isLastPage={receiptPagination.isLastPage}
			isError={receiptPagination.isError}
			onEndReached={receiptPagination.requestNextPage}
		/>
	);
};
