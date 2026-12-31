import { $t, initLocalization } from '@/app/localization';

// Mocks

jest.mock('@/app/lib/controller', () => ({
	walletControllers: {
		main: {
			modules: {
				localization: {
					currentLanguage: 'en'
				}
			}
		}
	}
}));

describe('localization', () => {
	describe('$t()', () => {
		const runTranslateTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				jest.spyOn(console, 'warn').mockImplementation(() => {});
				initLocalization();

				// Act:
				const result = $t(config.key);

				// Assert:
				expect(result).toBe(expected.text);
			});
		};

		const translateTests = [
			{
				description: 'returns the text of a key from the main section',
				config: { key: 'button_ok' },
				expected: { text: 'OK' }
			},
			{
				description: 'returns the text of a key from the section of the current brand',
				config: { key: 'screen_harvesting_title_intro' },
				expected: { text: 'About Harvesting' }
			},
			{
				description: 'returns the missing key marker for a key from the section of another brand',
				config: { key: 'screen_history_chip_incoming' },
				expected: { text: '[missing: screen_history_chip_incoming]' }
			}
		];

		translateTests.forEach(test => {
			runTranslateTest(test.description, test.config, test.expected);
		});
	});
});
