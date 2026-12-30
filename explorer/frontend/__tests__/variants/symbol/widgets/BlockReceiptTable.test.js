import '@testing-library/jest-dom';
import { blockWithTransactions } from '../../../../__fixtures__/local/symbol/block-info';
import {
	inflationReceiptListItem,
	mosaicExpiredReceiptListItem,
	namespaceExpiredReceiptListItem,
	namespaceRentalFeeReceiptListItem
} from '../../../../__fixtures__/local/symbol/block-receipt-list';
import { runRenderScenarioTests, runSearchCriteriaTests, runTableErrorTest } from '../../../test-utils/page';
import * as ReceiptService from '@/app/variants/symbol/api/receipts';
import { BlockReceiptTable } from '@/app/variants/symbol/widgets/BlockReceiptTable';
import { render } from '@testing-library/react';

// Mocks

jest.mock('@/app/variants/symbol/api/receipts', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/variants/symbol/api/receipts')
	};
});

beforeEach(() => {
	jest.spyOn(ReceiptService, 'fetchBlockReceiptPage').mockResolvedValue(blockReceiptPage);
});

// Constants

const SCREEN_TEXT = {
	tableFieldType: 'table_field_type',
	tableFieldSenderAddress: 'table_field_senderAddress',
	tableFieldRecipientAddress: 'table_field_recipientAddress',
	tableFieldValue: 'table_field_value',
	receiptTypeNamespaceRentalFee: 'receiptType_namespaceRentalFee',
	messageEmptyTable: 'message_emptyTable'
};

const emptyAccountText = '-';
const blockReceiptPage = {
	data: [namespaceRentalFeeReceiptListItem],
	pageNumber: 1
};
const noAccountReceiptPage = {
	data: [inflationReceiptListItem],
	pageNumber: 1
};
const mosaicExpiredReceiptPage = {
	data: [mosaicExpiredReceiptListItem],
	pageNumber: 1
};
const namespaceExpiredReceiptPage = {
	data: [namespaceExpiredReceiptListItem],
	pageNumber: 1
};
const emptyPage = {
	data: [],
	pageNumber: 1
};
const receiptSearchCriteria = {
	pageNumber: 1,
	height: blockWithTransactions.height
};
const [receiptMosaic] = namespaceRentalFeeReceiptListItem.mosaics;
const receiptAmountTitle = `${receiptMosaic.amount} ${receiptMosaic.name}`;

// Tests

describe('variants/symbol/widgets/BlockReceiptTable', () => {
	const renderBlockReceiptTable = (config = {}) => {
		if (config.receiptPage)
			ReceiptService.fetchBlockReceiptPage.mockResolvedValue(config.receiptPage);

		render(<BlockReceiptTable blockInfo={blockWithTransactions} />);
	};

	describe('render', () => {
		const renderCases = [
			{
				description: 'renders the table headers and receipt rows',
				config: {},
				expected: {
					texts: [
						SCREEN_TEXT.tableFieldType,
						SCREEN_TEXT.tableFieldSenderAddress,
						SCREEN_TEXT.tableFieldRecipientAddress,
						SCREEN_TEXT.tableFieldValue
					],
					asyncTexts: [
						SCREEN_TEXT.receiptTypeNamespaceRentalFee,
						namespaceRentalFeeReceiptListItem.senderAddress,
						namespaceRentalFeeReceiptListItem.recipientAddress
					],
					titles: [receiptAmountTitle],
					hiddenTexts: [emptyAccountText, SCREEN_TEXT.messageEmptyTable]
				}
			},
			{
				description: 'does not render the sender and recipient when the receipt has none',
				config: { receiptPage: noAccountReceiptPage },
				expected: { asyncTextOccurrences: { [emptyAccountText]: 2 } }
			},
			{
				description: 'renders the mosaic when the receipt is an expired mosaic',
				config: { receiptPage: mosaicExpiredReceiptPage },
				expected: { asyncTexts: [mosaicExpiredReceiptListItem.mosaicId] }
			},
			{
				description: 'renders the namespace when the receipt is an expired namespace',
				config: { receiptPage: namespaceExpiredReceiptPage },
				expected: { asyncTexts: [namespaceExpiredReceiptListItem.namespaceId] }
			},
			{
				description: 'renders the empty message when the block has no receipts',
				config: { receiptPage: emptyPage },
				expected: { asyncTexts: [SCREEN_TEXT.messageEmptyTable] }
			}
		];

		runRenderScenarioTests({ renderPage: renderBlockReceiptTable, cases: renderCases });

		runTableErrorTest('renders the try-again action when the receipt request fails', {
			renderPage: renderBlockReceiptTable,
			request: [ReceiptService, 'fetchBlockReceiptPage']
		});
	});

	describe('request', () => {
		const requestCases = [
			{
				description: 'requests the first page of the block receipts',
				config: {},
				expected: { searchCriteria: receiptSearchCriteria }
			}
		];

		runSearchCriteriaTests({
			renderPage: renderBlockReceiptTable,
			request: [ReceiptService, 'fetchBlockReceiptPage'],
			cases: requestCases
		});
	});
});
