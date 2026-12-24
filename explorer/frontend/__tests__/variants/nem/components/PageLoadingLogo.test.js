import { PageLoadingLogo } from '@/app/variants/nem/components/PageLoadingLogo';
import { render } from '@testing-library/react';

describe('variants/nem/components/PageLoadingLogo', () => {
	it('renders the NEM shield as an SVG with the supplied class name', () => {
		// Act:
		const { container } = render(<PageLoadingLogo className="loading-logo" />);

		// Assert:
		const logo = container.querySelector('svg');
		expect(logo).toHaveClass('loading-logo');
		expect(logo).toHaveAttribute('viewBox', '0 0 2250 2242');
		expect(Array.from(logo.querySelectorAll('path'), path => path.getAttribute('fill'))).toEqual(['#67B9E8', '#FAB600', '#4FBAAD']);
	});
});
