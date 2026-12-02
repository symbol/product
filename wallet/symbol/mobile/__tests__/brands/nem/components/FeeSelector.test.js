import { FeeSelector } from '../../../../src/brands/nem/components/FeeSelector';
import { ScreenTester } from '__tests__/ScreenTester';
import { mockLocalization } from '__tests__/mock-helpers';

// Screen Text

const SCREEN_TEXT = {
	textTitleFee: 'inputLabel_fee',
	textTransferFee: '0.05 XEM',
	textMultisigTransferFee: '0.2 XEM',
	textAlertMultisigFee: 'component_feeSelector_alert_multisigFee_description 0.15 XEM'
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

const createDefaultProps = feeTiers => ({
	feeTiers,
	value: 'medium',
	ticker: 'XEM',
	networkProperties,
	onChange: jest.fn()
});

describe('brands/nem/components/FeeSelector', () => {
	beforeEach(() => {
		mockLocalization((key, params) => (params ? `${key} ${Object.values(params).join(' ')}` : key));
	});

	it('shows only the fee for a transfer from the current account', () => {
		// Arrange:
		const props = createDefaultProps(createFeeTiers(transferFee));

		// Act:
		const screenTester = new ScreenTester(FeeSelector, props);

		// Assert:
		screenTester.expectText([SCREEN_TEXT.textTitleFee, SCREEN_TEXT.textTransferFee]);
		screenTester.notExpectText([SCREEN_TEXT.textAlertMultisigFee]);
	});

	it('shows the fee and the multisig fee alert for a multisig transfer', () => {
		// Arrange:
		const props = createDefaultProps(createFeeTiers(multisigTransferFee));

		// Act:
		const screenTester = new ScreenTester(FeeSelector, props);

		// Assert:
		screenTester.expectText([
			SCREEN_TEXT.textTitleFee,
			SCREEN_TEXT.textMultisigTransferFee,
			SCREEN_TEXT.textAlertMultisigFee
		]);
	});
});
