import '@testing-library/jest-dom';
import { runRenderScenarioTests, runTestCases } from '../test-utils/page';
import ValueLabel from '@/app/components/ValueLabel';
import { render, screen } from '@testing-library/react';

// Constants

const labelText = 'Label text';
const titleText = 'Label title';
const iconAltText = 'confirmed';

// Tests

describe('components/ValueLabel', () => {
	describe('color', () => {
		const runValueLabelColorTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				render(<ValueLabel text={labelText} type={config.type} isIconHidden />);

				// Assert:
				expect(screen.getByText(labelText)).toHaveClass(expected.className);
			});
		};

		const colorCases = [
			{
				description: 'renders the text in the success color when the type is "created"',
				config: { type: 'created' },
				expected: { className: 'success' }
			},
			{
				description: 'renders the text in the success color when the type is "safe"',
				config: { type: 'safe' },
				expected: { className: 'success' }
			},
			{
				description: 'renders the text in the success color when the type is "confirmed"',
				config: { type: 'confirmed' },
				expected: { className: 'success' }
			},
			{
				description: 'renders the text in the success color when the type is "finalized"',
				config: { type: 'finalized' },
				expected: { className: 'success' }
			},
			{
				description: 'renders the text in the success color when the type is "true"',
				config: { type: 'true' },
				expected: { className: 'success' }
			},
			{
				description: 'renders the text in the success color when the type is "active"',
				config: { type: 'active' },
				expected: { className: 'success' }
			},
			{
				description: 'renders the text in the success color when the type is "changed"',
				config: { type: 'changed' },
				expected: { className: 'success' }
			},
			{
				description: 'renders the text in the warning color when the type is "pending"',
				config: { type: 'pending' },
				expected: { className: 'warning' }
			},
			{
				description: 'renders the text in the danger color when the type is "false"',
				config: { type: 'false' },
				expected: { className: 'danger' }
			},
			{
				description: 'renders the text in the danger color when the type is "inactive"',
				config: { type: 'inactive' },
				expected: { className: 'danger' }
			},
			{
				description: 'renders the text in the info color when the type is "harvesting"',
				config: { type: 'harvesting' },
				expected: { className: 'info' }
			},
			{
				description: 'renders the text in the info color when the type is "linked"',
				config: { type: 'linked' },
				expected: { className: 'info' }
			},
			{
				description: 'renders the text in the info color when the type is "multisig"',
				config: { type: 'multisig' },
				expected: { className: 'info' }
			},
			{
				description: 'renders the text in the neutral color when the type is "unchanged"',
				config: { type: 'unchanged' },
				expected: { className: 'neutral' }
			}
		];

		runTestCases(runValueLabelColorTest, colorCases);
	});

	describe('content', () => {
		const renderValueLabel = config => render(<ValueLabel
			type="confirmed"
			text={config.text}
			title={config.title}
			isIconHidden={config.isIconHidden}
		/>);

		const contentCases = [
			{
				description: 'renders the text and the icon',
				config: { text: labelText },
				expected: {
					texts: [labelText],
					altOccurrences: { [iconAltText]: 1 }
				}
			},
			{
				description: 'does not render the icon when the icon is hidden',
				config: {
					text: labelText,
					isIconHidden: true
				},
				expected: {
					texts: [labelText],
					altOccurrences: { [iconAltText]: 0 }
				}
			},
			{
				description: 'renders the icon when the text is not set',
				config: {},
				expected: { altOccurrences: { [iconAltText]: 1 } }
			},
			{
				description: 'renders the title',
				config: {
					text: labelText,
					title: titleText
				},
				expected: { titles: [titleText] }
			}
		];

		runRenderScenarioTests({ renderPage: renderValueLabel, cases: contentCases });
	});
});
