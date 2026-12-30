import { fetchTransactionPage } from '@/app/api/transactions';
import ItemTransactionMobile from '@/app/components/ItemTransactionMobile';
import Table from '@/app/components/Table';
import ValueAccount from '@/app/components/ValueAccount';
import ValueList from '@/app/components/ValueList';
import ValueMosaic from '@/app/components/ValueMosaic';
import ValueTransactionHash from '@/app/components/ValueTransactionHash';
import ValueTransactionType from '@/app/components/ValueTransactionType';
import { usePagination } from '@/app/utils';
import { useEffect } from 'react';

/** @typedef {import('@/app/types/Block').BlockInfo} BlockInfo */

const TRANSACTION_PAGE_SIZE = 50;

/**
 * BlockTransactionTable component. Fetches the transactions of a block and displays them in a table.
 * @param {object} props - Component props.
 * @param {BlockInfo} props.blockInfo - The block the transactions belong to.
 * @returns {JSX.Element} BlockTransactionTable component.
 */
const BlockTransactionTable = ({ blockInfo }) => {
	const transactionPagination = usePagination(fetchTransactionPage, [], {
		height: blockInfo.height,
		pageSize: TRANSACTION_PAGE_SIZE
	});

	const tableColumns = [
		{
			key: 'hash',
			size: '8rem',
			renderValue: value => <ValueTransactionHash value={value} />
		},
		{
			key: 'type',
			size: '9rem',
			renderValue: value => <ValueTransactionType value={value} />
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
			key: 'value',
			size: '20rem',
			renderValue: value => (
				<ValueList
					data={value}
					max={2}
					direction="column"
					renderItem={item => <ValueMosaic mosaicId={item.id} mosaicName={item.name} amount={item.amount} isTickerShown />}
				/>
			)
		},
		{
			key: 'fee',
			size: '7rem',
			renderValue: value => <ValueMosaic amount={value} isNative hasTime />
		}
	];

	useEffect(() => {
		transactionPagination.initialRequest();
	}, [blockInfo.height]);

	return (
		<Table
			columns={tableColumns}
			renderItemMobile={data => <ItemTransactionMobile data={data} />}
			data={transactionPagination.data}
			isLoading={transactionPagination.isLoading}
			isLastPage={transactionPagination.isLastPage}
			isError={transactionPagination.isError}
			onEndReached={transactionPagination.requestNextPage}
		/>
	);
};

export default BlockTransactionTable;
