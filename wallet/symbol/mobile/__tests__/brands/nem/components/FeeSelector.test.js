import { FeeSelector } from '../../../../src/brands/nem/components/FeeSelector';
import { ScreenTester } from '__tests__/ScreenTester';
import { mockLocalization } from '__tests__/mock-helpers';

// Screen Text

const SCREEN_TEXT = {
	textTitleFee: 'inputLabel_fee',
	textTransferFee: '0.05 XEM',
	textMultisigTransferFee: '0.2 XEM',
	textAnyAlert: /^component_feeSelector_alert_/,
	textAlertMultisigFee: 'component_feeSelector_alert_multisigFee_description 0.15 XEM',
	textAlertMultisigInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description 0.35 0.1 XEM '
		+ 'component_feeSelector_alert_multisigFee_description 0.15 XEM'
};

// Fixtures

const networkProperties = {
	networkIdentifier: 'testnet',
	networkCurrency: { name: 'XEM', id: 'nem.xem', divisibility: 6 }
};

const transferFee = {
	token: { amount: '0.05', divisibility: 6 },
	transactionFee: '0.05',
	innerTransactionFee: null
};

const multisigTransferFee = {
	token: { amount: '0.2', divisibility: 6 },
	transactionFee: '0.15',
	innerTransactionFee: '0.05'
};

const createFeeTiers = fee => [{ slow: fee, medium: fee, fast: fee }];

const regularSufficientInfo = {
	isMultisigTransaction: false,
	isBalanceSufficient: true,
	signer: { reservedAmount: '0.05', balance: '0.05', isBalanceSufficient: true },
	sender: { reservedAmount: '0.05', balance: '0.05', isBalanceSufficient: true }
};

const multisigSufficientInfo = {
	isMultisigTransaction: true,
	isBalanceSufficient: true,
	signer: { reservedAmount: '0', balance: '5', isBalanceSufficient: true },
	sender: { reservedAmount: '0.35', balance: '500', isBalanceSufficient: true }
};

const multisigInsufficientInfo = {
	isMultisigTransaction: true,
	isBalanceSufficient: false,
	signer: { reservedAmount: '0', balance: '5', isBalanceSufficient: true },
	sender: { reservedAmount: '0.35', balance: '0.1', isBalanceSufficient: false }
};

const createDefaultProps = ({ feeTiers, reservedAmountsInfo }) => ({
	feeTiers,
	value: 'medium',
	ticker: 'XEM',
	networkProperties,
	reservedAmountsInfo,
	onChange: jest.fn()
});

describe('brands/nem/components/FeeSelector', () => {
	beforeEach(() => {
		mockLocalization((key, params) => (params ? `${key} ${Object.values(params).join(' ')}` : key));
	});

	describe('fee alert', () => {
		const runFeeAlertTest = (description, config, expected) => {
			it(description, () => {
				// Arrange:
				const props = createDefaultProps(config);

				// Act:
				const screenTester = new ScreenTester(FeeSelector, props);

				// Assert:
				screenTester.expectText([SCREEN_TEXT.textTitleFee, expected.feeText]);

				if (expected.alertText)
					screenTester.expectText([expected.alertText]);
				else
					screenTester.notExpectText([SCREEN_TEXT.textAnyAlert]);
			});
		};

		const feeAlertTests = [
			{
				description: 'shows only the fee for a transfer from the current account',
				config: {
					feeTiers: createFeeTiers(transferFee),
					reservedAmountsInfo: regularSufficientInfo
				},
				expected: {
					feeText: SCREEN_TEXT.textTransferFee,
					alertText: null
				}
			},
			{
				description: 'shows the fee and the multisig fee alert for a multisig transfer',
				config: {
					feeTiers: createFeeTiers(multisigTransferFee),
					reservedAmountsInfo: multisigSufficientInfo
				},
				expected: {
					feeText: SCREEN_TEXT.textMultisigTransferFee,
					alertText: SCREEN_TEXT.textAlertMultisigFee
				}
			},
			{
				description: 'shows the insufficient balance and multisig fee alert for a multisig transfer',
				config: {
					feeTiers: createFeeTiers(multisigTransferFee),
					reservedAmountsInfo: multisigInsufficientInfo
				},
				expected: {
					feeText: SCREEN_TEXT.textMultisigTransferFee,
					alertText: SCREEN_TEXT.textAlertMultisigInsufficientBalance
				}
			}
		];

		feeAlertTests.forEach(test => {
			runFeeAlertTest(test.description, test.config, test.expected);
		});
	});
});
