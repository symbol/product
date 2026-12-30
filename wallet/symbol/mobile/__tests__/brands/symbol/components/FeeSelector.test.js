import { FeeSelector } from '@/brand/components/FeeSelector';
import { ScreenTester } from '__tests__/ScreenTester';
import { runRenderTextTest } from '__tests__/component-tests';
import { mockLocalization } from '__tests__/mock-helpers';
import { fireEvent, render } from '@testing-library/react-native';
import Slider from 'react-native-smooth-slider';

const SCREEN_TEXT = {
	textTitleFeeSpeed: 'inputLabel_feeSpeed',
	textFeeSlow: 'feeSpeed_slow',
	textFeeMedium: 'feeSpeed_medium',
	textFeeFast: 'feeSpeed_fast',
	textAnyAlert: /^component_feeSelector_alert_/,
	textAlertInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description 0.2 0.19 XYM',
	textAlertMultisig: 'component_feeSelector_alert_multisigHashLock_description 10.23 XYM',
	textAlertMultisigInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description 10.23 3 XYM '
		+ 'component_feeSelector_alert_multisigHashLock_description 10.23 XYM'
};

const FeeTierLevel = {
	SLOW: 'slow',
	MEDIUM: 'medium',
	FAST: 'fast'
};

const SliderValue = {
	SLOW: 0,
	MEDIUM: 1,
	FAST: 2
};

const FEE_TIERS_DEFAULT = {
	slow: { token: { amount: '0.1', divisibility: 6 } },
	medium: { token: { amount: '0.5', divisibility: 6 } },
	fast: { token: { amount: '1.0', divisibility: 6 } }
};

const FEE_TIERS_ARRAY = [
	{
		slow: { token: { amount: '0.1', divisibility: 6 } },
		medium: { token: { amount: '0.10', divisibility: 6 } },
		fast: { token: { amount: '0.100', divisibility: 6 } }
	},
	{
		slow: { token: { amount: '0.2', divisibility: 6 } },
		medium: { token: { amount: '0.20', divisibility: 6 } },
		fast: { token: { amount: '0.200', divisibility: 6 } }
	}
];

const regularSufficientInfo = {
	isMultisigTransaction: false,
	isBalanceSufficient: true,
	signer: { reservedAmount: '0.2', balance: '0.2', isBalanceSufficient: true },
	sender: { reservedAmount: '0.2', balance: '0.2', isBalanceSufficient: true }
};

const regularInsufficientInfo = {
	isMultisigTransaction: false,
	isBalanceSufficient: false,
	signer: { reservedAmount: '0.2', balance: '0.19', isBalanceSufficient: false },
	sender: { reservedAmount: '0.2', balance: '0.19', isBalanceSufficient: false }
};

const multisigSufficientInfo = {
	isMultisigTransaction: true,
	isBalanceSufficient: true,
	signer: { reservedAmount: '10.23', balance: '15', isBalanceSufficient: true },
	sender: { reservedAmount: '0', balance: '500', isBalanceSufficient: true }
};

const multisigInsufficientInfo = {
	isMultisigTransaction: true,
	isBalanceSufficient: false,
	signer: { reservedAmount: '10.23', balance: '3', isBalanceSufficient: false },
	sender: { reservedAmount: '0', balance: '500', isBalanceSufficient: true }
};

const createDefaultProps = (overrides = {}) => ({
	feeTiers: FEE_TIERS_DEFAULT,
	value: FeeTierLevel.MEDIUM,
	onChange: jest.fn(),
	ticker: 'XYM',
	...overrides
});

const changeFeeSelectorValue = (renderer, sliderValue) => {
	const slider = renderer.UNSAFE_getByType(Slider);
	fireEvent(slider, 'onValueChange', sliderValue);
};

describe('components/FeeSelector', () => {
	beforeEach(() => {
		mockLocalization();
	});

	runRenderTextTest(FeeSelector, {
		props: createDefaultProps(),
		textToRender: [
			{ type: 'text', value: SCREEN_TEXT.textTitleFeeSpeed }
		]
	});

	describe('fee display', () => {
		const runFeeDisplayTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				const props = createDefaultProps(config.props);

				// Act:
				const { getByText } = render(<FeeSelector {...props} />);

				// Assert:
				expect(getByText(expected.displayText)).toBeTruthy();
			});
		};

		const feeDisplayTests = [
			{
				description: 'displays slow fee when value is slow',
				config: { props: { value: FeeTierLevel.SLOW } },
				expected: { displayText: `${SCREEN_TEXT.textFeeSlow} | 0.1 XYM` }
			},
			{
				description: 'displays medium fee when value is medium',
				config: { props: { value: FeeTierLevel.MEDIUM } },
				expected: { displayText: `${SCREEN_TEXT.textFeeMedium} | 0.5 XYM` }
			},
			{
				description: 'displays fast fee when value is fast',
				config: { props: { value: FeeTierLevel.FAST } },
				expected: { displayText: `${SCREEN_TEXT.textFeeFast} | 1.0 XYM` }
			}
		];

		feeDisplayTests.forEach(test => {
			runFeeDisplayTest(test.description, test.config, test.expected);
		});
	});

	describe('onChange', () => {
		const runOnChangeTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				const onChangeMock = jest.fn();
				const props = createDefaultProps({ 
					value: config.initialValue, 
					onChange: onChangeMock 
				});
				const renderer = render(<FeeSelector {...props} />);

				// Act:
				changeFeeSelectorValue(renderer, config.sliderValue);

				// Assert:
				expect(onChangeMock).toHaveBeenCalledWith(expected.selectedLevel);
			});
		};

		const onChangeTests = [
			{
				description: 'calls onChange with slow when slider moved to 0',
				config: { initialValue: FeeTierLevel.MEDIUM, sliderValue: SliderValue.SLOW },
				expected: { selectedLevel: FeeTierLevel.SLOW }
			},
			{
				description: 'calls onChange with medium when slider moved to 1',
				config: { initialValue: FeeTierLevel.SLOW, sliderValue: SliderValue.MEDIUM },
				expected: { selectedLevel: FeeTierLevel.MEDIUM }
			},
			{
				description: 'calls onChange with fast when slider moved to 2',
				config: { initialValue: FeeTierLevel.SLOW, sliderValue: SliderValue.FAST },
				expected: { selectedLevel: FeeTierLevel.FAST }
			}
		];

		onChangeTests.forEach(test => {
			runOnChangeTest(test.description, test.config, test.expected);
		});
	});

	describe('fee tiers array', () => {
		it('sums fee amounts when feeTiers is an array', () => {
			// Arrange:
			const props = createDefaultProps({ 
				feeTiers: FEE_TIERS_ARRAY, 
				value: FeeTierLevel.SLOW 
			});
			const expectedText = `${SCREEN_TEXT.textFeeSlow} | 0.3 XYM`;

			// Act:
			const { getByText } = render(<FeeSelector {...props} />);

			// Assert:
			expect(getByText(expectedText)).toBeTruthy();
		});
	});

	describe('fee alert', () => {
		const runFeeAlertTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				mockLocalization((key, params) => (params ? `${key} ${Object.values(params).join(' ')}` : key));
				const props = createDefaultProps({ reservedAmountsInfo: config.reservedAmountsInfo });

				// Act:
				const screenTester = new ScreenTester(FeeSelector, props);

				// Assert:
				if (expected.alertText)
					screenTester.expectText([expected.alertText]);
				else
					screenTester.notExpectText([SCREEN_TEXT.textAnyAlert]);
			});
		};

		const feeAlertTests = [
			{
				description: 'shows no alert for a regular transaction when the balance is sufficient',
				config: { reservedAmountsInfo: regularSufficientInfo },
				expected: { alertText: null }
			},
			{
				description: 'shows the insufficient balance alert for a regular transaction',
				config: { reservedAmountsInfo: regularInsufficientInfo },
				expected: { alertText: SCREEN_TEXT.textAlertInsufficientBalance }
			},
			{
				description: 'shows the multisig alert for a multisig transaction when the signer balance is sufficient',
				config: { reservedAmountsInfo: multisigSufficientInfo },
				expected: { alertText: SCREEN_TEXT.textAlertMultisig }
			},
			{
				description: 'shows the insufficient balance and multisig alert for a multisig transaction',
				config: { reservedAmountsInfo: multisigInsufficientInfo },
				expected: { alertText: SCREEN_TEXT.textAlertMultisigInsufficientBalance }
			}
		];

		feeAlertTests.forEach(test => {
			runFeeAlertTest(test.description, test.config, test.expected);
		});
	});
});
