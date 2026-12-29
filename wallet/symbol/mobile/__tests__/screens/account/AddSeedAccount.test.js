import { AddSeedAccount } from '@/app/screens/account/AddSeedAccount';
import { AccountFixtureBuilder } from '__fixtures__/local/AccountFixtureBuilder';
import { NetworkPropertiesFixtureBuilder } from '__fixtures__/local/NetworkPropertiesFixtureBuilder';
import { ScreenTester } from '__tests__/ScreenTester';
import { mockLocalization, mockRouter, mockWalletController } from '__tests__/mock-helpers';
import { WalletAccountType } from 'wallet-common-core/src/constants';

// Mocks

jest.mock('@/app/lib/platform/PlatformUtils', () => ({
	PlatformUtils: {
		getOS: jest.fn(() => 'android'),
		vibrate: jest.fn()
	}
}));

jest.mock('@/app/screens/account/hooks', () => ({
	...jest.requireActual('@/app/screens/account/hooks'),
	useSeedAccountBalances: jest.fn(() => ({
		accountBalances: {},
		refetch: jest.fn()
	}))
}));

// Constants

const CHAIN_NAME = 'symbol';
const CURRENT_NETWORK_IDENTIFIER = 'testnet';
const TICKER = 'XYM';
const VALID_ACCOUNT_NAME = 'My Account';
const LONG_ACCOUNT_NAME = 'This name is way too long for validation';
const VALID_PRIVATE_KEY = '40C56A968FB0E551966FD958055EB6634D3AC0372745AFF442460FF20FA13202';

// Screen Text

const SCREEN_TEXT = {
	// Titles & Labels
	textNameTitle: 'screen_account_title_accountName',
	textSelectTitle: 'screen_account_title_selectAccount',
	textDescription: 'screen_account_description_seedAccount',
	inputNameLabel: 'inputLabel_name',

	// Account Card
	textCardTitleAccount: 'fieldTitle_account',
	textCardTitleBalance: 'fieldTitle_balance',
	textCardTitleAddress: 'fieldTitle_address',

	// Buttons
	buttonImportAccount: 'button_importAccount',
	buttonConfirm: 'button_confirm',

	// Default Account Names (with index placeholder)
	textDefaultAccountName: 'screen_account_title_seedAccount',

	// Import Account Dialog
	textImportAccountDialogTitle: 'screen_account_dialog_importPrivateKey_title',
	inputPrivateKeyLabel: 'inputLabel_privateKey',

	// Validation Errors
	textValidationNameTooLong: 'validationError_accountNameLong'
};


// Seed Account Fixtures

const seedAccount0 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, CURRENT_NETWORK_IDENTIFIER, 0)
	.setAccountType(WalletAccountType.MNEMONIC)
	.build();

const seedAccount1 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, CURRENT_NETWORK_IDENTIFIER, 1)
	.setAccountType(WalletAccountType.MNEMONIC)
	.build();

const seedAccount2 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, CURRENT_NETWORK_IDENTIFIER, 2)
	.setAccountType(WalletAccountType.MNEMONIC)
	.build();

const seedAccount3 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, CURRENT_NETWORK_IDENTIFIER, 3)
	.setAccountType(WalletAccountType.MNEMONIC)
	.build();

const seedAccount4 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, CURRENT_NETWORK_IDENTIFIER, 4)
	.setAccountType(WalletAccountType.MNEMONIC)
	.build();

// Network Properties Fixtures

const networkPropertiesTestnet = NetworkPropertiesFixtureBuilder
	.createWithType(CHAIN_NAME, CURRENT_NETWORK_IDENTIFIER)
	.build();

// Seed Address Lists

const ALL_SEED_ACCOUNTS = [seedAccount0, seedAccount1, seedAccount2, seedAccount3, seedAccount4];
const ALREADY_ADDED_SEED_ACCOUNTS = [seedAccount0, seedAccount1];

// Account Balances

const MOCK_SEED_BALANCES = {
	[seedAccount2.publicKey]: { balance: '100', isLoading: false },
	[seedAccount3.publicKey]: { balance: '250', isLoading: false },
	[seedAccount4.publicKey]: { balance: '0', isLoading: false }
};

// Wallet Controller Mock

const mockWalletControllerConfigured = (overrides = {}) => {
	return mockWalletController({
		chainName: CHAIN_NAME,
		ticker: TICKER,
		networkProperties: networkPropertiesTestnet,
		networkIdentifier: CURRENT_NETWORK_IDENTIFIER,
		accounts: {
			mainnet: [],
			testnet: ALREADY_ADDED_SEED_ACCOUNTS
		},
		seedAddresses: {
			mainnet: [],
			testnet: ALL_SEED_ACCOUNTS
		},
		networkApi: {
			account: {
				fetchAccountBalance: jest.fn().mockResolvedValue('0')
			}
		},
		addSeedAccount: overrides.addSeedAccount ?? jest.fn().mockResolvedValue(),
		addExternalAccount: overrides.addExternalAccount ?? jest.fn().mockResolvedValue(),
		hasAccountByPrivateKey: overrides.hasAccountByPrivateKey ?? jest.fn().mockReturnValue(false)
	});
};

const mockSeedAccountBalances = (balances = MOCK_SEED_BALANCES) => {
	const { useSeedAccountBalances } = require('@/app/screens/account/hooks');
	useSeedAccountBalances.mockReturnValue({
		accountBalances: balances,
		refetch: jest.fn()
	});
};

describe('screens/account/AddSeedAccount', () => {
	beforeEach(() => {
		jest.useFakeTimers();
		mockLocalization();
		mockRouter();
		mockSeedAccountBalances();
		jest.clearAllMocks();
	});

	afterEach(() => {
		jest.clearAllTimers();
		jest.useRealTimers();
	});

	describe('render', () => {
		it('renders screen with name input and account selection', () => {
			// Arrange:
			mockWalletControllerConfigured();
			const expectedTexts = [
				SCREEN_TEXT.textNameTitle,
				SCREEN_TEXT.textSelectTitle,
				SCREEN_TEXT.textDescription,
				SCREEN_TEXT.buttonImportAccount
			];

			// Act:
			const screenTester = new ScreenTester(AddSeedAccount);

			// Assert:
			screenTester.expectText(expectedTexts);
		});

		it('renders available seed accounts that are not already added', () => {
			// Arrange:
			mockWalletControllerConfigured();
			const expectedAddresses = [
				seedAccount2.address,
				seedAccount3.address,
				seedAccount4.address
			];
			const notExpectedAddresses = [
				seedAccount0.address,
				seedAccount1.address
			];

			// Act:
			const screenTester = new ScreenTester(AddSeedAccount);

			// Assert:
			screenTester.expectText(expectedAddresses);
			screenTester.notExpectText(notExpectedAddresses);
		});

		it('renders account card field titles', () => {
			// Arrange:
			mockWalletControllerConfigured();
			const expectedTexts = [
				SCREEN_TEXT.textCardTitleAccount,
				SCREEN_TEXT.textCardTitleBalance,
				SCREEN_TEXT.textCardTitleAddress
			];

			// Act:
			const screenTester = new ScreenTester(AddSeedAccount);

			// Assert:
			screenTester.expectText(expectedTexts, true);
		});

		describe('account balances display', () => {
			it('displays account balances when loaded', () => {
				// Arrange:
				mockWalletControllerConfigured();
				mockSeedAccountBalances();

				// Act:
				const screenTester = new ScreenTester(AddSeedAccount);

				// Assert:
				screenTester.expectText(['100', '250']);
			});
		});
	});

	describe('account name input', () => {
		it('allows entering a custom account name', () => {
			// Arrange:
			mockWalletControllerConfigured();
			const screenTester = new ScreenTester(AddSeedAccount);

			// Act:
			screenTester.inputText(SCREEN_TEXT.inputNameLabel, VALID_ACCOUNT_NAME);

			// Assert:
			screenTester.expectInputValue(VALID_ACCOUNT_NAME);
		});

		describe('name validation', () => {
			const runNameValidationTest = (description, config, expected) => {
				it(description, () => {
					// Arrange:
					mockWalletControllerConfigured();
					const screenTester = new ScreenTester(AddSeedAccount);

					// Act:
					screenTester.inputText(SCREEN_TEXT.inputNameLabel, config.name);

					// Assert:
					if (expected.shouldThrowError)
						screenTester.expectText([SCREEN_TEXT.textValidationNameTooLong]);
					else
						screenTester.notExpectText([SCREEN_TEXT.textValidationNameTooLong]);
				});
			};

			const nameValidationTests = [
				{
					description: 'shows no error for valid account name',
					config: { name: VALID_ACCOUNT_NAME },
					expected: { shouldThrowError: false }
				},
				{
					description: 'shows error when account name is too long',
					config: { name: LONG_ACCOUNT_NAME },
					expected: { shouldThrowError: true }
				},
				{
					description: 'shows no error for empty name (uses default)',
					config: { name: '' },
					expected: { shouldThrowError: false }
				}
			];

			nameValidationTests.forEach(test => {
				runNameValidationTest(test.description, test.config, test.expected);
			});
		});
	});

	describe('account selection', () => {
		const runAccountSelectionTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const addSeedAccountMock = jest.fn().mockResolvedValue(undefined);
				const routerMock = mockRouter();
				mockWalletControllerConfigured({
					addSeedAccount: addSeedAccountMock
				});
				const screenTester = new ScreenTester(AddSeedAccount);

				// Act:
				screenTester.inputText(SCREEN_TEXT.inputNameLabel, config.nameToType);
				screenTester.pressButton(seedAccount2.address);
				await screenTester.waitForTimer();

				// Assert:
				expect(addSeedAccountMock).toHaveBeenCalledWith({
					type: WalletAccountType.MNEMONIC,
					name: expected.accountName,
					networkIdentifier: CURRENT_NETWORK_IDENTIFIER,
					index: seedAccount2.index
				});
				expect(routerMock.goBack).toHaveBeenCalled();
			});
		};

		const tests = [
			{
				description: 'adds seed account with custom name when account is pressed',
				config: { nameToType: VALID_ACCOUNT_NAME },
				expected: { accountName: VALID_ACCOUNT_NAME }
			},
			{
				description: 'adds seed account with default name when no custom name is provided',
				config: { nameToType: '' },
				expected: { accountName: SCREEN_TEXT.textDefaultAccountName }
			},
			{
				description: 'adds seed account with default name when name is only whitespace',
				config: { nameToType: '   ' },
				expected: { accountName: SCREEN_TEXT.textDefaultAccountName }
			},
			{
				description: 'trims whitespace from custom account name',
				config: { nameToType: '  Test  ' },
				expected: { accountName: 'Test' }
			}
		];

		tests.forEach(test => {
			runAccountSelectionTest(test.description, test.config, test.expected);
		});
	});

	describe('import account dialog', () => {
		const runImportAccountDialogTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const addExternalAccountMock = jest.fn().mockResolvedValue();
				mockWalletControllerConfigured({
					addExternalAccount: addExternalAccountMock,
					hasAccountByPrivateKey: jest.fn().mockReturnValue(config.isAccountInWallet)
				});
				const screenTester = new ScreenTester(AddSeedAccount);

				// Act:
				screenTester.pressButton(SCREEN_TEXT.buttonImportAccount);
				screenTester.inputText(SCREEN_TEXT.inputNameLabel, config.nameToEnter, 1);
				screenTester.inputText(SCREEN_TEXT.inputPrivateKeyLabel, config.privateKeyToEnter);

				// Assert:
				if (expected.isConfirmDisabled) {
					screenTester.expectButtonDisabled(SCREEN_TEXT.buttonConfirm);
				} else {
					screenTester.pressButton(SCREEN_TEXT.buttonConfirm);
					await screenTester.waitForTimer(); // complete the account save
					expect(addExternalAccountMock).toHaveBeenCalledWith(expected.account);
					screenTester.notExpectText([SCREEN_TEXT.textImportAccountDialogTitle]);
				}
			});
		};

		const importAccountDialogTests = [
			{
				description: 'submits imported account with valid name and private key',
				config: { 
					nameToEnter: VALID_ACCOUNT_NAME, 
					privateKeyToEnter: VALID_PRIVATE_KEY,
					isAccountInWallet: false
				},
				expected: {
					isConfirmDisabled: false,
					account: {
						type: WalletAccountType.EXTERNAL,
						name: VALID_ACCOUNT_NAME,
						privateKey: VALID_PRIVATE_KEY,
						networkIdentifier: CURRENT_NETWORK_IDENTIFIER
					}
				}
			},
			{
				description: 'disables confirm button when account name is too long',
				config: { 
					nameToEnter: LONG_ACCOUNT_NAME, 
					privateKeyToEnter: VALID_PRIVATE_KEY,
					isAccountInWallet: false
				},
				expected: { isConfirmDisabled: true }
			},
			{
				description: 'disables confirm button when private key is invalid',
				config: { 
					nameToEnter: VALID_ACCOUNT_NAME, 
					privateKeyToEnter: 'INVALID_KEY',
					isAccountInWallet: false
				},
				expected: { isConfirmDisabled: true }
			},
			{
				description: 'disables confirm button when account is already in the wallet',
				config: {
					nameToEnter: VALID_ACCOUNT_NAME,
					privateKeyToEnter: VALID_PRIVATE_KEY,
					isAccountInWallet: true
				},
				expected: { isConfirmDisabled: true }
			}
		];

		importAccountDialogTests.forEach(test => {
			runImportAccountDialogTest(test.description, test.config, test.expected);
		});
	});
});
