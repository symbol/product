import '@testing-library/jest-dom';
import { blockWithTransactions } from '../../../../__fixtures__/local/symbol/block-info';
import { clickText, runRenderScenarioTests } from '../../../test-utils/page';
import { BlockHashFields } from '@/app/variants/symbol/components/BlockHashFields';
import { render } from '@testing-library/react';

// Constants

const SCREEN_TEXT = {
	fieldTransactionsHash: 'field_transactionsHash',
	fieldReceiptsHash: 'field_receiptsHash',
	fieldStateHash: 'field_stateHash',
	fieldTransactionsHashDescription: 'field_transactionsHash_description',
	fieldReceiptsHashDescription: 'field_receiptsHash_description',
	fieldStateHashDescription: 'field_stateHash_description',
	fieldAccountState: 'field_stateHash_accountState',
	buttonViewMore: 'button_viewMore',
	labelChanged: 'label_changed',
	labelUnchanged: 'label_unchanged'
};

const fieldTitles = [
	SCREEN_TEXT.fieldTransactionsHash,
	SCREEN_TEXT.fieldReceiptsHash,
	SCREEN_TEXT.fieldStateHash
];
const fieldDescriptions = [
	SCREEN_TEXT.fieldTransactionsHashDescription,
	SCREEN_TEXT.fieldReceiptsHashDescription,
	SCREEN_TEXT.fieldStateHashDescription
];
const detailsTexts = [
	SCREEN_TEXT.fieldAccountState,
	SCREEN_TEXT.labelChanged,
	SCREEN_TEXT.labelUnchanged
];

const clickViewMoreButton = clickText(SCREEN_TEXT.buttonViewMore);

// Tests

describe('variants/symbol/components/BlockHashFields', () => {
	const renderBlockHashFields = () => render(<BlockHashFields blockInfo={blockWithTransactions} />);

	const blockHashFieldsCases = [
		{
			description: 'renders the three hash fields with the descriptions and one view more button and does not render the details',
			config: {},
			expected: {
				texts: [
					...fieldTitles,
					...fieldDescriptions,
					blockWithTransactions.transactionsHash,
					blockWithTransactions.receiptsHash,
					blockWithTransactions.stateHash
				],
				textOccurrences: { [SCREEN_TEXT.buttonViewMore]: 1 },
				hiddenTexts: detailsTexts
			}
		},
		{
			description: 'renders the state hashes when the view more button is clicked',
			config: { actions: [clickViewMoreButton] },
			expected: {
				texts: [SCREEN_TEXT.fieldAccountState],
				textOccurrences: {
					[SCREEN_TEXT.fieldStateHash]: 2,
					[SCREEN_TEXT.labelChanged]: 4,
					[SCREEN_TEXT.labelUnchanged]: 5
				}
			}
		}
	];

	runRenderScenarioTests({ renderPage: renderBlockHashFields, cases: blockHashFieldsCases });
});
