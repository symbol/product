import { PageLoadingLogo } from '@/app/variants/symbol/components/PageLoadingLogo';
import { render, screen } from '@testing-library/react';

describe('variants/symbol/components/PageLoadingLogo', () => {
	it('renders the decorative Symbol logo with the supplied class name', () => {
		// Act:
		render(<PageLoadingLogo className="loading-logo" />);

		// Assert:
		const image = screen.getByAltText('');
		expect(decodeURIComponent(image.getAttribute('src'))).toContain('/symbol/images/logo.png');
		expect(image.parentElement).toHaveClass('loading-logo');
	});
});
