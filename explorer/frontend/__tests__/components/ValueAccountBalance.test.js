import '@testing-library/jest-dom';
import ValueAccountBalance from '@/app/components/ValueAccountBalance';
import { render, screen } from '@testing-library/react';

describe('ValueAccountBalance', () => {
	const runTest = (valueInUserCurrency, expectedText, expectedTitle) => {
		// Act:
		render(<ValueAccountBalance value={10} valueInUserCurrency={valueInUserCurrency} userCurrency="usd" />);

		// Assert:
		const element = screen.getByText(expectedText);
		expect(element).toBeInTheDocument();
		expect(element.getAttribute('title')).toBe(expectedTitle);
	};

	it('renders the value in user currency', () => {
		runTest(1234.567, '~1.23K USD', '1 234.56 USD');
	});

	it('renders a zero value in user currency', () => {
		runTest(0, '~0 USD', '0 USD');
	});

	it('renders a placeholder when the value in user currency is unavailable', () => {
		runTest(null, '-', null);
	});
});
