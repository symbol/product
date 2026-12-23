import '@testing-library/jest-dom';
import { runRenderScenarioTests } from '../test-utils/page';
import ModalDialog from '@/app/components/ModalDialog';
import { fireEvent, render, screen } from '@testing-library/react';

// Constants

const titleText = 'Dialog title';
const contentText = 'Dialog content';
const closeButtonAltText = 'Close';

// Tests

describe('components/ModalDialog', () => {
	describe('visibility', () => {
		const renderModalDialog = config => render(<ModalDialog title={titleText} isVisible={config.isVisible} onClose={jest.fn()}>
			{contentText}
		</ModalDialog>);

		const modalDialogCases = [
			{
				description: 'renders the title, the content and the close button when the dialog is visible',
				config: { isVisible: true },
				expected: {
					texts: [titleText, contentText],
					altOccurrences: { [closeButtonAltText]: 1 }
				}
			},
			{
				description: 'does not render the title, the content and the close button when the dialog is not visible',
				config: { isVisible: false },
				expected: {
					hiddenTexts: [titleText, contentText],
					altOccurrences: { [closeButtonAltText]: 0 }
				}
			}
		];

		runRenderScenarioTests({ renderPage: renderModalDialog, cases: modalDialogCases });
	});

	it('calls onClose when the close button is clicked', () => {
		// Arrange:
		const onClose = jest.fn();
		render(<ModalDialog title={titleText} isVisible onClose={onClose}>
			{contentText}
		</ModalDialog>);

		// Act:
		fireEvent.click(screen.getByAltText(closeButtonAltText));

		// Assert:
		expect(onClose).toHaveBeenCalledTimes(1);
	});
});
