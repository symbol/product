import '@testing-library/jest-dom';
import { clickText, runRenderScenarioTests } from '../test-utils/page';
import ValueList from '@/app/components/ValueList';
import { fireEvent, render, screen } from '@testing-library/react';

// Constants

const items = [
	'item1',
	'item2',
	'item3'
];
const titleText = 'List title';
const moreButtonText = 'button_more::count:1';
const moreButtonTextPattern = /button_more/;
const closeButtonAltText = 'Close';

const clickMoreButton = clickText(moreButtonText);
const clickCloseButton = async () => fireEvent.click(screen.getByAltText(closeButtonAltText));

// Tests

describe('components/ValueList', () => {
	const renderValueList = config => render(<ValueList data={items} max={config.max} direction="column" title={titleText} />);

	const valueListCases = [
		{
			description: 'renders all items and does not render the more button when the item count is not above "max"',
			config: { max: 3 },
			expected: {
				texts: items,
				hiddenTexts: [moreButtonTextPattern, titleText]
			}
		},
		{
			description: 'renders the first items with the more button when the item count is above "max"',
			config: { max: 2 },
			expected: {
				texts: [
					'item1',
					'item2',
					moreButtonText
				],
				hiddenTexts: ['item3', titleText]
			}
		},
		{
			description: 'renders all items when the more button is clicked',
			config: {
				max: 2,
				actions: [clickMoreButton]
			},
			expected: {
				texts: [titleText, 'item3'],
				textOccurrences: {
					item1: 2,
					item2: 2
				}
			}
		},
		{
			description: 'does not render the hidden items when the close button is clicked',
			config: {
				max: 2,
				actions: [clickMoreButton, clickCloseButton]
			},
			expected: {
				texts: [
					'item1',
					'item2',
					moreButtonText
				],
				hiddenTexts: ['item3', titleText]
			}
		}
	];

	runRenderScenarioTests({ renderPage: renderValueList, cases: valueListCases });
});
