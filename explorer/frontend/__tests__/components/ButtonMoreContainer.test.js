import '@testing-library/jest-dom';
import { clickText, runRenderScenarioTests } from '../test-utils/page';
import ButtonMoreContainer from '@/app/components/ButtonMoreContainer';
import { fireEvent, render, screen } from '@testing-library/react';

// Constants

const contentText = 'Row content';
const titleText = 'Modal title';
const modalContentText = 'Modal content';
const viewMoreButtonText = 'button_viewMore';
const closeButtonAltText = 'Close';

const clickViewMoreButton = clickText(viewMoreButtonText);
const clickCloseButton = async () => fireEvent.click(screen.getByAltText(closeButtonAltText));

// Tests

describe('components/ButtonMoreContainer', () => {
	const renderButtonMoreContainer = () => render(<ButtonMoreContainer title={titleText} modalContent={modalContentText}>
		{contentText}
	</ButtonMoreContainer>);

	const buttonMoreContainerCases = [
		{
			description: 'renders the content with the view more button and does not render the modal when the button is not clicked',
			config: {},
			expected: {
				texts: [contentText, viewMoreButtonText],
				hiddenTexts: [titleText, modalContentText]
			}
		},
		{
			description: 'renders the title and the modal content when the view more button is clicked',
			config: { actions: [clickViewMoreButton] },
			expected: {
				texts: [
					contentText,
					viewMoreButtonText,
					titleText,
					modalContentText
				]
			}
		},
		{
			description: 'does not render the title and the modal content when the close button is clicked',
			config: { actions: [clickViewMoreButton, clickCloseButton] },
			expected: {
				texts: [contentText, viewMoreButtonText],
				hiddenTexts: [titleText, modalContentText]
			}
		}
	];

	runRenderScenarioTests({ renderPage: renderButtonMoreContainer, cases: buttonMoreContainerCases });
});
