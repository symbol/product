import { render, screen } from '@testing-library/react';

jest.mock('next/image', () => () => null);

describe('components/Footer', () => {
	const defaultFaucetUrl = 'https://example.com/faucet';
	const supernodeUrl = 'https://example.com/supernode';

	const renderFooter = ({ pathname = '/', ticker = 'XYM', supernodeProgramUrl, faucetUrl = defaultFaucetUrl }) => {
		// Arrange:
		jest.replaceProperty(window, 'appConfig', {
			...window.appConfig,
			PUBLIC_NATIVE_MOSAIC_TICKER: ticker,
			PUBLIC_FOOTER_URL_FAUCET: faucetUrl,
			PUBLIC_FOOTER_URL_SUPERNODE_PROGRAM: supernodeProgramUrl
		});
		jest.doMock('next/navigation', () => ({ usePathname: jest.fn().mockReturnValue(pathname) }));

		// Footer reads the link URLs when the module loads.
		jest.isolateModules(() => {
			const Footer = require('@/app/components/Footer').default;

			// Act:
			render(<Footer />);
		});
	};

	it.each(['XYM', 'XEM'])('shows the faucet link with the configured ticker %s on the home page', ticker => {
		renderFooter({ ticker, supernodeProgramUrl: supernodeUrl });

		// Assert:
		expect(screen.getByText('footer_title_section_2')).toBeInTheDocument();
		expect(screen.getByRole('link', { name: `footer_link_faucet::ticker:${ticker}` })).toHaveAttribute('href', defaultFaucetUrl);
	});

	it('shows the Supernode Program link when its URL is configured', () => {
		renderFooter({ supernodeProgramUrl: supernodeUrl });

		// Assert:
		expect(screen.getByRole('link', { name: 'footer_link_supernode' })).toHaveAttribute('href', supernodeUrl);
	});

	it.each([undefined, ''])('shows only the faucet when the Supernode Program URL is %p', supernodeProgramUrl => {
		renderFooter({ supernodeProgramUrl });

		// Assert:
		expect(screen.queryByText('footer_link_supernode')).not.toBeInTheDocument();
		expect(screen.getByRole('link', { name: 'footer_link_faucet::ticker:XYM' })).toHaveAttribute('href', defaultFaucetUrl);
	});

	it('hides the faucet when its URL is empty', () => {
		renderFooter({ faucetUrl: '', supernodeProgramUrl: supernodeUrl });

		// Assert:
		expect(screen.queryByText(/footer_link_faucet/)).not.toBeInTheDocument();
		expect(screen.getByRole('link', { name: 'footer_link_supernode' })).toHaveAttribute('href', supernodeUrl);
	});

	it('hides the Products section outside the home page', () => {
		renderFooter({ pathname: '/blocks', supernodeProgramUrl: supernodeUrl });

		// Assert:
		expect(screen.queryByText('footer_title_section_2')).not.toBeInTheDocument();
		expect(screen.queryByText(/footer_link_faucet/)).not.toBeInTheDocument();
		expect(screen.queryByText('footer_link_supernode')).not.toBeInTheDocument();
	});
});
