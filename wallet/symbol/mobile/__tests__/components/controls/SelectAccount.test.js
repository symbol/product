import { SelectAccount } from '@/app/components/controls/SelectAccount';
import { AccountFixtureBuilder } from '__fixtures__/local/AccountFixtureBuilder';
import { ScreenTester } from '__tests__/ScreenTester';
import { runDropdownSelectTest, runRenderTextTest } from '__tests__/component-tests';
import { createAddressBookMock, mockLocalization, mockWalletController } from '__tests__/mock-helpers';

// Constants

const CHAIN_NAME = 'symbol';
const NETWORK_IDENTIFIER = 'testnet';
const TICKER = 'XYM';

// Screen Text

const SCREEN_TEXT = {
	inputSelectAccountLabel: 'select_account',
	textSelectedAccountName: 'My Account',
	textOtherAccountName: 'Seed Account 1',
	textDisabledAccountName: 'Seed Account 2'
};

// Account Fixtures

const selectedAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
	.build();

const otherAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 1)
	.build();

const disabledAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 2)
	.build();

// Account Options

const ACCOUNT_OPTIONS = [
	{
		publicKey: selectedAccount.publicKey,
		address: selectedAccount.address,
		balance: '100'
	},
	{
		publicKey: otherAccount.publicKey,
		address: otherAccount.address,
		balance: '250'
	},
	{
		publicKey: disabledAccount.publicKey,
		address: disabledAccount.address,
		balance: '75',
		isDisabled: true
	}
];

// Dropdown Items

const DROPDOWN_ITEMS = [
	{ value: selectedAccount.publicKey, label: SCREEN_TEXT.textSelectedAccountName },
	{ value: otherAccount.publicKey, label: SCREEN_TEXT.textOtherAccountName }
];

// Props Factory

const createDefaultProps = (overrides = {}) => ({
	label: SCREEN_TEXT.inputSelectAccountLabel,
	value: selectedAccount.publicKey,
	accounts: ACCOUNT_OPTIONS,
	chainName: CHAIN_NAME,
	onChange: jest.fn(),
	...overrides
});

// Tests

describe('components/SelectAccount', () => {
	beforeEach(() => {
		mockLocalization();
		mockWalletController({
			chainName: CHAIN_NAME,
			networkIdentifier: NETWORK_IDENTIFIER,
			ticker: TICKER,
			accounts: { [NETWORK_IDENTIFIER]: [selectedAccount, otherAccount, disabledAccount] },
			modules: { addressBook: createAddressBookMock() }
		});
	});

	runRenderTextTest(SelectAccount, {
		props: createDefaultProps(),
		textToRender: [
			{ type: 'text', value: SCREEN_TEXT.inputSelectAccountLabel },
			{ type: 'text', value: SCREEN_TEXT.textSelectedAccountName }
		]
	});

	runDropdownSelectTest(SelectAccount, {
		props: createDefaultProps(),
		textToPress: SCREEN_TEXT.textSelectedAccountName,
		items: DROPDOWN_ITEMS,
		testDisabledState: true
	});

	describe('selected account', () => {
		it('renders no account name when no account is selected', () => {
			// Arrange:
			const props = createDefaultProps({ value: null });

			// Act:
			const screenTester = new ScreenTester(SelectAccount, props);

			// Assert:
			screenTester.notExpectText([
				SCREEN_TEXT.textSelectedAccountName,
				SCREEN_TEXT.textOtherAccountName,
				SCREEN_TEXT.textDisabledAccountName
			]);
		});
	});

	describe('account list', () => {
		it('renders all accounts with their addresses in dropdown when opened', () => {
			// Arrange:
			const props = createDefaultProps();
			const screenTester = new ScreenTester(SelectAccount, props);

			// Act:
			screenTester.pressButton(SCREEN_TEXT.textSelectedAccountName);

			// Assert:
			screenTester.expectText([
				SCREEN_TEXT.textOtherAccountName,
				SCREEN_TEXT.textDisabledAccountName,
				selectedAccount.address,
				otherAccount.address,
				disabledAccount.address
			]);
		});

		it('disables the account that cannot be selected', () => {
			// Arrange:
			const props = createDefaultProps();
			const screenTester = new ScreenTester(SelectAccount, props);

			// Act:
			screenTester.pressButton(SCREEN_TEXT.textSelectedAccountName);

			// Assert:
			screenTester.expectButtonDisabled(SCREEN_TEXT.textDisabledAccountName);
			screenTester.expectButtonEnabled(SCREEN_TEXT.textOtherAccountName);
		});
	});
});
