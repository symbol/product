import '@testing-library/jest-dom';
import { clickText, runRenderScenarioTests } from '../test-utils/page';
import Section from '@/app/components/Section';
import { render } from '@testing-library/react';
import { useState } from 'react';

// Constants

const titleText = 'Section title';
const childrenText = 'Section content';
const firstTabLabel = 'First tab';
const secondTabLabel = 'Second tab';
const firstTabContentText = 'First tab content';
const secondTabContentText = 'Second tab content';
const initialCounterText = 'Count: 0';
const increasedCounterText = 'Count: 1';

const Counter = () => {
	const [count, setCount] = useState(0);

	return <div onClick={() => setCount(count + 1)}>{`Count: ${count}`}</div>;
};

const tabs = [
	{
		label: firstTabLabel,
		content: firstTabContentText
	},
	{
		label: secondTabLabel,
		content: secondTabContentText
	}
];
const singleTab = [tabs[0]];
const tabsWithCounter = [
	{
		label: firstTabLabel,
		content: <Counter />
	},
	{
		label: secondTabLabel,
		content: secondTabContentText
	}
];

// Tests

describe('components/Section', () => {
	const renderSection = config => render(<Section title={titleText} tabs={config.tabs}>
		{childrenText}
	</Section>);

	const sectionCases = [
		{
			description: 'renders the title and the children when there are no tabs',
			config: {},
			expected: { texts: [titleText, childrenText] }
		},
		{
			description: 'renders the tab content and does not render the tab label when there is one tab',
			config: { tabs: singleTab },
			expected: {
				texts: [titleText, firstTabContentText],
				hiddenTexts: [firstTabLabel]
			}
		},
		{
			description: 'renders the first tab content and does not render the second tab content when no tab is clicked',
			config: { tabs },
			expected: {
				texts: [
					titleText,
					firstTabLabel,
					secondTabLabel,
					firstTabContentText
				],
				hiddenTexts: [secondTabContentText, childrenText]
			}
		},
		{
			description: 'renders the second tab content and does not render the first tab content when the second tab is clicked',
			config: {
				tabs,
				actions: [clickText(secondTabLabel)]
			},
			expected: {
				texts: [secondTabContentText],
				hiddenTexts: [firstTabContentText]
			}
		},
		{
			description: 'renders the tab content with its state when the tab is clicked again',
			config: {
				tabs: tabsWithCounter,
				actions: [
					clickText(initialCounterText),
					clickText(secondTabLabel),
					clickText(firstTabLabel)
				]
			},
			expected: {
				texts: [increasedCounterText],
				hiddenTexts: [initialCounterText, secondTabContentText]
			}
		}
	];

	runRenderScenarioTests({ renderPage: renderSection, cases: sectionCases });
});
