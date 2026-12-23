import '@testing-library/jest-dom';
import { blockWithTransactions } from '../../__fixtures__/local/block';
import {
	multisigAccountModificationConfirmedListItem,
	transferConfirmedListItem
} from '../../__fixtures__/local/transaction-list-confirmed';
import { setDevice } from '../test-utils/device';
import { runRenderScenarioTests, runSearchCriteriaTests, runTableErrorTest } from '../test-utils/page';
import * as TransactionService from '@/app/api/transactions';
import { truncateString } from '@/app/utils';
import BlockTransactionTable from '@/app/widgets/BlockTransactionTable';
import { render } from '@testing-library/react';

// Mocks

jest.mock('@/app/api/transactions', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/api/transactions')
	};
});

beforeEach(() => {
	jest.spyOn(TransactionService, 'fetchTransactionPage').mockResolvedValue(blockTransactionPage);
});

// Constants

const SCREEN_TEXT = {
	tableFieldHash: 'table_field_hash',
	tableFieldType: 'table_field_type',
	tableFieldSenderAddress: 'table_field_senderAddress',
	tableFieldRecipientAddress: 'table_field_recipientAddress',
	tableFieldValue: 'table_field_value',
	tableFieldFee: 'table_field_fee',
	transactionTypeTransfer: 'transactionType_transfer',
	messageEmptyTable: 'message_emptyTable'
};

const transactionPageSize = 50;
const emptyAccountText = '-';
const blockTransactionPage = {
	data: [transferConfirmedListItem],
	pageNumber: 1
};
const noRecipientTransactionPage = {
	data: [multisigAccountModificationConfirmedListItem],
	pageNumber: 1
};
const emptyPage = {
	data: [],
	pageNumber: 1
};
const transactionSearchCriteria = {
	pageNumber: 1,
	height: blockWithTransactions.height,
	pageSize: transactionPageSize
};
const [transactionMosaic] = transferConfirmedListItem.value;
const transactionHashText = truncateString(transferConfirmedListItem.hash, 'hash');
const transactionAmountTitle = `${transactionMosaic.amount} XEM`;
const transactionFeeTitle = `${transferConfirmedListItem.fee} XEM`;

// Tests

describe('widgets/BlockTransactionTable', () => {
	const renderBlockTransactionTable = (config = {}) => {
		if (config.device)
			setDevice(config.device);

		if (config.transactionPage)
			TransactionService.fetchTransactionPage.mockResolvedValue(config.transactionPage);

		render(<BlockTransactionTable blockInfo={blockWithTransactions} />);
	};

	describe('render', () => {
		const renderCases = [
			{
				description: 'renders the table headers and transaction rows',
				config: {},
				expected: {
					texts: [
						SCREEN_TEXT.tableFieldHash,
						SCREEN_TEXT.tableFieldType,
						SCREEN_TEXT.tableFieldSenderAddress,
						SCREEN_TEXT.tableFieldRecipientAddress,
						SCREEN_TEXT.tableFieldValue,
						SCREEN_TEXT.tableFieldFee
					],
					asyncTexts: [
						transactionHashText,
						SCREEN_TEXT.transactionTypeTransfer,
						transferConfirmedListItem.senderAddress,
						transferConfirmedListItem.recipientAddress
					],
					titles: [transactionAmountTitle, transactionFeeTitle],
					hiddenTexts: [emptyAccountText, SCREEN_TEXT.messageEmptyTable]
				}
			},
			{
				description: 'does not render the recipient when the transaction has none',
				config: { transactionPage: noRecipientTransactionPage },
				expected: { asyncTextOccurrences: { [emptyAccountText]: 1 } }
			},
			{
				description: 'renders the transaction items and does not render the fee when the device is mobile',
				config: { device: 'mobile' },
				expected: {
					asyncTexts: [transactionHashText],
					titleOccurrences: { [transactionFeeTitle]: 0 }
				}
			},
			{
				description: 'renders the empty message when the block has no transactions',
				config: { transactionPage: emptyPage },
				expected: { asyncTexts: [SCREEN_TEXT.messageEmptyTable] }
			}
		];

		runRenderScenarioTests({ renderPage: renderBlockTransactionTable, cases: renderCases });

		runTableErrorTest('renders the try-again action when the transaction request fails', {
			renderPage: renderBlockTransactionTable,
			request: [TransactionService, 'fetchTransactionPage']
		});
	});

	describe('request', () => {
		const requestCases = [
			{
				description: 'requests the first page of the block transactions',
				config: {},
				expected: { searchCriteria: transactionSearchCriteria }
			}
		];

		runSearchCriteriaTests({
			renderPage: renderBlockTransactionTable,
			request: [TransactionService, 'fetchTransactionPage'],
			cases: requestCases
		});
	});
});
