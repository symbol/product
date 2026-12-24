import PageLoadingIndicator from '@/app/components/PageLoadingIndicator';
import { act, render } from '@testing-library/react';
import { useRouter } from 'next/router';
import { EventEmitter } from 'events';

jest.mock('next/router', () => ({
	useRouter: jest.fn()
}));

describe('PageLoadingIndicator', () => {
	let events;

	beforeEach(() => {
		events = new EventEmitter();
		useRouter.mockReturnValue({ events });
	});

	it('is hidden initially', () => {
		// Act:
		const { container } = render(<PageLoadingIndicator />);

		// Assert:
		expect(container).toBeEmptyDOMElement();
	});

	it('shows the logo when navigation starts', () => {
		// Arrange:
		const { container } = render(<PageLoadingIndicator />);

		// Act:
		act(() => { events.emit('routeChangeStart'); });

		// Assert:
		expect(container.querySelector('.pageLoadingIndicator .logo')).toBeVisible();
	});

	it.each(['routeChangeComplete', 'routeChangeError'])('hides the indicator on %s', event => {
		// Arrange:
		const { container } = render(<PageLoadingIndicator />);
		act(() => { events.emit('routeChangeStart'); });
		expect(container).not.toBeEmptyDOMElement();

		// Act:
		act(() => { events.emit(event); });

		// Assert:
		expect(container).toBeEmptyDOMElement();
	});

	it('removes all three router listeners on unmount', () => {
		// Arrange:
		const { unmount } = render(<PageLoadingIndicator />);
		expect(events.eventNames().sort()).toEqual(['routeChangeComplete', 'routeChangeError', 'routeChangeStart']);

		// Act:
		unmount();

		// Assert:
		expect(events.eventNames()).toEqual([]);
	});
});
