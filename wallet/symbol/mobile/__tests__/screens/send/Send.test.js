import * as hooks from '@/app/hooks';
import { Send } from '@/app/screens/send/Send';
import { AccountFixtureBuilder } from '__fixtures__/local/AccountFixtureBuilder';
import { AccountInfoFixtureBuilder } from '__fixtures__/local/AccountInfoFixtureBuilder';
import { NetworkPropertiesFixtureBuilder } from '__fixtures__/local/NetworkPropertiesFixtureBuilder';
import { TokenFixtureBuilder } from '__fixtures__/local/TokenFixtureBuilder';
import { ScreenTester } from '__tests__/ScreenTester';
import { mockLocalization, mockPasscode, mockRouter, mockWalletController } from '__tests__/mock-helpers';

// Constants

const CHAIN_NAME = 'symbol';
const NETWORK_IDENTIFIER = 'testnet';
const TICKER = 'XYM';
const CHAIN_HEIGHT = 1319595;
const PRICE = { value: 0.05, currency: 'USD' };

// Screen Text

const SCREEN_TEXT = {
	// Screen content
	textTitle: 'screen_send_title_intro',
	textDescription: 'screen_send_description_intro',

	// Input labels
	inputRecipientLabel: 'inputLabel_recipient',
	inputTokenLabel: 'inputLabel_token',
	inputAmountLabel: 'inputLabel_amount',
	inputMessageLabel: 'inputLabel_message',

	// Sender selector tabs
	senderTabCurrentAccount: 'component_selectTransactionSender_tab_currentAccount',
	senderTabMultisigAccount: 'component_selectTransactionSender_tab_multisigAccount',

	// Token names
	textCustomTokenDisplay: 'Testnet Symbol Token 1',
	textActiveTokenDisplay: 'Testnet Symbol Token 2',
	textExpiredTokenDisplay: 'Testnet Symbol Token 3',

	// Available balance
	textAvailableBalanceWithoutFee: 'component_inputAmount_label_available: 999999999.8',
	textAvailableBalanceFull: 'component_inputAmount_label_available: 1000000000',
	textAvailableBalanceCustomToken: 'component_inputAmount_label_available: 500000',
	textAvailableBalanceZero: 'component_inputAmount_label_available: 0',

	// Fiat value
	textFiatValue: '~0.50 USD',

	// Fee alerts
	textAlertInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description',
	textAlertMultisigInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description '
		+ 'component_feeSelector_alert_multisigHashLock_description',

	// Checkbox
	checkboxEncrypted: 'inputLabel_encrypted',

	// Buttons
	buttonSend: 'button_send',
	buttonConfirm: 'button_confirm'
};

// Account Fixtures

const currentAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
	.build();

const recipientAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 2)
	.build();

const multisigAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 3)
	.build();

// Token Fixtures

const nativeToken = TokenFixtureBuilder
	.createWithToken(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
	.setAmount('1000000000')
	.override({ duration: 0 })
	.build();

const customToken = TokenFixtureBuilder
	.createWithToken(CHAIN_NAME, NETWORK_IDENTIFIER, 1)
	.setAmount('500000')
	.override({ duration: 0 })
	.build();

const activeToken = TokenFixtureBuilder
	.createWithToken(CHAIN_NAME, NETWORK_IDENTIFIER, 2)
	.setAmount('100')
	.setStartHeight(CHAIN_HEIGHT - 1000)
	.setEndHeight(CHAIN_HEIGHT + 1000)
	.override({ duration: 2000 })
	.build();

const expiredToken = TokenFixtureBuilder
	.createWithToken(CHAIN_NAME, NETWORK_IDENTIFIER, 3)
	.setAmount('100')
	.setStartHeight(CHAIN_HEIGHT - 2000)
	.setEndHeight(CHAIN_HEIGHT - 1000)
	.override({ duration: 1000 })
	.build();

const TOKEN_LIST = [nativeToken, customToken];

// Network Properties Fixtures

const NETWORK_PROPERTIES = NetworkPropertiesFixtureBuilder
	.createWithType(CHAIN_NAME, NETWORK_IDENTIFIER)
	.setNetworkCurrency({ ...nativeToken })
	.setChainHeight(CHAIN_HEIGHT)
	.build();


// Account Info Fixtures

const regularAccountInfo = AccountInfoFixtureBuilder
	.createEmpty(CHAIN_NAME, NETWORK_IDENTIFIER)
	.override({
		address: currentAccount.address,
		publicKey: currentAccount.publicKey,
		tokens: TOKEN_LIST,
		isMultisig: false,
		cosignatories: [],
		multisigAddresses: []
	})
	.build();

const cosignatoryAccountInfo = AccountInfoFixtureBuilder
	.createEmpty(CHAIN_NAME, NETWORK_IDENTIFIER)
	.override({
		address: currentAccount.address,
		publicKey: currentAccount.publicKey,
		tokens: TOKEN_LIST,
		isMultisig: false,
		cosignatories: [],
		multisigAddresses: [multisigAccount.address]
	})
	.build();

const multisigAccountInfo = AccountInfoFixtureBuilder
	.createEmpty(CHAIN_NAME, NETWORK_IDENTIFIER)
	.override({
		address: multisigAccount.address,
		publicKey: multisigAccount.publicKey,
		balance: '5000000',
		isMultisig: true
	})
	.build();

// Transaction Fees Fixtures

const TRANSACTION_FEE_TIER = {
	slow: { 
		fee: '100000', 
		feeFormatted: '0.1',
		token: { amount: '0.1', divisibility: 6 }
	},
	medium: { 
		fee: '200000', 
		feeFormatted: '0.2',
		token: { amount: '0.2', divisibility: 6 }
	},
	fast: { 
		fee: '300000', 
		feeFormatted: '0.3',
		token: { amount: '0.3', divisibility: 6 }
	}
};

const TRANSACTION_FEES = [TRANSACTION_FEE_TIER];

// Mock Modules

const createMockAddressBook = (overrides = {}) => ({
	getAddressName: jest.fn(),
	getContactByAddress: jest.fn(),
	...overrides
});

const createMockTransactionBundle = (transactions = [{ type: 16724 }]) => ({
	transactions,
	isComposite: false,
	applyFeeTier: jest.fn()
});

const createMockTransferModule = (overrides = {}) => ({
	createTransaction: jest.fn().mockResolvedValue(createMockTransactionBundle()),
	...overrides
});

const createMockMultisigModule = (overrides = {}) => ({
	multisigAccounts: [],
	fetchData: jest.fn().mockResolvedValue([]),
	...overrides
});

// Wallet Controller Mock

const mockWalletControllerConfigured = (overrides = {}) => {
	return mockWalletController({
		chainName: overrides.chainName ?? CHAIN_NAME,
		ticker: TICKER,
		networkIdentifier: NETWORK_IDENTIFIER,
		currentAccount: overrides.currentAccount ?? currentAccount,
		currentAccountInfo: overrides.currentAccountInfo ?? regularAccountInfo,
		networkProperties: overrides.networkProperties ?? NETWORK_PROPERTIES,
		isStateReady: overrides.isStateReady ?? true,
		isWalletReady: overrides.isWalletReady ?? true,
		isNetworkConnectionReady: overrides.isNetworkConnectionReady ?? true,
		signTransactionBundle: jest.fn().mockResolvedValue({
			transactions: [{ hash: 'mockHash' }]
		}),
		announceSignedTransactionBundle: jest.fn().mockResolvedValue({}),
		...overrides,
		modules: {
			addressBook: createMockAddressBook(overrides.addressBook),
			market: { price: PRICE },
			transfer: createMockTransferModule(overrides.transfer),
			multisig: createMockMultisigModule(overrides.multisig),
			...overrides.modules
		}
	});
};

// Route Props

const createRouteProps = (overrides = {}) => ({
	route: {
		params: {
			chainName: CHAIN_NAME,
			...overrides
		}
	}
});

// Transaction Fees Mock

const mockTransactionFees = (data = TRANSACTION_FEES, isReady = true, reservedAmounts = null) => {
	jest.spyOn(hooks, 'useTransactionFees').mockReturnValue({ data, reservedAmounts, isReady });
};

describe('screens/send/Send', () => {
	beforeEach(() => {
		jest.useFakeTimers();
		jest.clearAllMocks();
		mockLocalization();
		mockTransactionFees(null, false);
	});

	afterEach(() => {
		jest.clearAllTimers();
		jest.useRealTimers();
	});

	describe('render', () => {
		it('renders send form elements', async () => {
			// Arrange:
			mockWalletControllerConfigured();
			const expectedTexts = [
				SCREEN_TEXT.textTitle,
				SCREEN_TEXT.textDescription,
				SCREEN_TEXT.inputRecipientLabel,
				SCREEN_TEXT.inputTokenLabel,
				SCREEN_TEXT.inputAmountLabel,
				SCREEN_TEXT.inputMessageLabel,
				SCREEN_TEXT.checkboxEncrypted,
				SCREEN_TEXT.buttonSend
			];
			const props = createRouteProps();

			// Act:
			const screenTester = new ScreenTester(Send, props);
			await screenTester.waitForTimer();

			// Assert:
			screenTester.expectText(expectedTexts);
		});
	});

	describe('message field visibility', () => {
		const runMessageFieldTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				mockWalletControllerConfigured({ chainName: config.chainName });
				const props = createRouteProps({ chainName: config.chainName });

				// Act:
				const screenTester = new ScreenTester(Send, props);
				await screenTester.waitForTimer();

				// Assert:
				if (expected.hasMessageField) {
					screenTester.expectText([SCREEN_TEXT.inputMessageLabel]);
					screenTester.expectText([SCREEN_TEXT.checkboxEncrypted]);
				} else {
					screenTester.notExpectText([SCREEN_TEXT.inputMessageLabel]);
					screenTester.notExpectText([SCREEN_TEXT.checkboxEncrypted]);
				}
			});
		};

		const messageFieldTests = [
			{
				description: 'shows message field for symbol chain',
				config: { chainName: 'symbol' },
				expected: { hasMessageField: true }
			},
			{
				description: 'hides message field for ethereum chain',
				config: { chainName: 'ethereum' },
				expected: { hasMessageField: false }
			}
		];

		messageFieldTests.forEach(test => {
			runMessageFieldTest(test.description, test.config, test.expected);
		});
	});

	describe('multisig account', () => {
		it('shows sender tab selector when account is cosignatory of multisig', async () => {
			// Arrange:
			mockWalletControllerConfigured({
				currentAccountInfo: cosignatoryAccountInfo,
				multisig: { multisigAccounts: [multisigAccountInfo] }
			});
			const props = createRouteProps();

			// Act:
			const screenTester = new ScreenTester(Send, props);
			await screenTester.waitForTimer();

			// Assert:
			screenTester.expectText([SCREEN_TEXT.senderTabCurrentAccount, SCREEN_TEXT.senderTabMultisigAccount]);
			screenTester.expectText([currentAccount.name]);
		});

		it('does not show sender tab selector for regular account', async () => {
			// Arrange:
			mockWalletControllerConfigured({
				currentAccountInfo: regularAccountInfo
			});
			const props = createRouteProps();

			// Act:
			const screenTester = new ScreenTester(Send, props);
			await screenTester.waitForTimer();

			// Assert:
			screenTester.notExpectText([SCREEN_TEXT.senderTabCurrentAccount, SCREEN_TEXT.senderTabMultisigAccount]);
			screenTester.expectText([currentAccount.name]);
		});

		it('renders without crashing on a chain that has no multisig module', async () => {
			// Arrange:
			mockWalletControllerConfigured({
				chainName: 'ethereum',
				currentAccountInfo: regularAccountInfo,
				modules: { market: undefined, multisig: undefined }
			});
			const props = createRouteProps({ chainName: 'ethereum' });

			// Act:
			const screenTester = new ScreenTester(Send, props);
			await screenTester.waitForTimer();

			// Assert:
			screenTester.expectText([currentAccount.name]);
			screenTester.notExpectText([SCREEN_TEXT.senderTabCurrentAccount, SCREEN_TEXT.senderTabMultisigAccount]);
		});
	});

	describe('token list', () => {
		it('lists the active token and hides the expired token', async () => {
			// Arrange:
			mockWalletControllerConfigured({
				currentAccountInfo: { ...regularAccountInfo, tokens: [nativeToken, activeToken, expiredToken] }
			});
			const screenTester = new ScreenTester(Send, createRouteProps());
			await screenTester.waitForTimer(); // complete the initial load

			// Act:
			screenTester.pressButton(SCREEN_TEXT.inputTokenLabel);

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textActiveTokenDisplay]);
			screenTester.notExpectText([SCREEN_TEXT.textExpiredTokenDisplay]);
		});
	});

	describe('token selection on sender change', () => {
		const runTokenSelectionTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				mockWalletControllerConfigured({
					currentAccountInfo: cosignatoryAccountInfo,
					multisig: { multisigAccounts: [{ ...multisigAccountInfo, tokens: config.multisigAccountTokens }] }
				});
				const props = createRouteProps({ tokenId: customToken.id });

				// Act:
				const screenTester = new ScreenTester(Send, props);
				await screenTester.waitForTimer(); // complete the initial load
				screenTester.pressButton(SCREEN_TEXT.senderTabMultisigAccount);
				await screenTester.waitForTimer(); // open the sender dropdown
				screenTester.pressButton(multisigAccount.address);

				// Assert:
				screenTester.expectText([expected.displayedName, expected.availableBalanceText]);
			});
		};

		const tokenSelectionTests = [
			{
				description: 'keeps the selected token when the multisig account owns it',
				config: { multisigAccountTokens: [nativeToken, customToken] },
				expected: {
					displayedName: SCREEN_TEXT.textCustomTokenDisplay,
					availableBalanceText: SCREEN_TEXT.textAvailableBalanceCustomToken
				}
			},
			{
				description: 'keeps the selected token with zero balance when the multisig account does not own it',
				config: { multisigAccountTokens: [nativeToken] },
				expected: {
					displayedName: customToken.id,
					availableBalanceText: SCREEN_TEXT.textAvailableBalanceZero
				}
			}
		];

		tokenSelectionTests.forEach(test => {
			runTokenSelectionTest(test.description, test.config, test.expected);
		});
	});

	describe('available balance', () => {
		const runAvailableBalanceTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				mockWalletControllerConfigured({
					currentAccountInfo: cosignatoryAccountInfo,
					multisig: { multisigAccounts: [{ ...multisigAccountInfo, tokens: TOKEN_LIST }] }
				});
				mockTransactionFees(TRANSACTION_FEES, true, config.reservedAmounts);
				const props = createRouteProps({ senderAddress: config.senderAddress });

				// Act:
				const screenTester = new ScreenTester(Send, props);
				await screenTester.waitForTimer(); // complete the initial load

				// Assert:
				screenTester.expectText([expected.availableBalanceText]);
			});
		};

		const availableBalanceTests = [
			{
				description: 'subtracts the fee from the available balance when the current account sends',
				config: {
					senderAddress: currentAccount.address,
					reservedAmounts: { [currentAccount.address]: '0.2' }
				},
				expected: { availableBalanceText: SCREEN_TEXT.textAvailableBalanceWithoutFee }
			},
			{
				description: 'shows the full balance when a multisig account sends',
				config: {
					senderAddress: multisigAccount.address,
					reservedAmounts: { [currentAccount.address]: '10.4' }
				},
				expected: { availableBalanceText: SCREEN_TEXT.textAvailableBalanceFull }
			}
		];

		availableBalanceTests.forEach(test => {
			runAvailableBalanceTest(test.description, test.config, test.expected);
		});
	});

	describe('fiat value', () => {
		it('shows the fiat value of the native token amount on mainnet', async () => {
			// Arrange:
			mockWalletControllerConfigured({ networkIdentifier: 'mainnet' });
			const props = createRouteProps({ amount: '10' });

			// Act:
			const screenTester = new ScreenTester(Send, props);
			await screenTester.waitForTimer(); // complete the initial load

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textFiatValue]);
		});
	});

	describe('route params initialization', () => {
		const runRouteParamsTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				mockWalletControllerConfigured();
				const props = createRouteProps(config.routeParams);

				// Act:
				const screenTester = new ScreenTester(Send, props);
				await screenTester.waitForTimer();

				// Assert:
				expected.inputValues.forEach(value => {
					screenTester.expectInputValue(value);
				});
			});
		};

		const routeParamsTests = [
			{
				description: 'initializes with recipient address from route params',
				config: {
					routeParams: { recipientAddress: recipientAccount.address }
				},
				expected: {
					inputValues: [recipientAccount.address]
				}
			},
			{
				description: 'initializes with amount from route params',
				config: {
					routeParams: { amount: '10.5' }
				},
				expected: {
					inputValues: ['10.5']
				}
			},
			{
				description: 'initializes with message from route params',
				config: {
					routeParams: { message: { text: 'Hello World' } }
				},
				expected: {
					inputValues: ['Hello World']
				}
			}
		];

		routeParamsTests.forEach(test => {
			runRouteParamsTest(test.description, test.config, test.expected);
		});
	});

	describe('loading state', () => {
		const runLoadingStateTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				mockWalletControllerConfigured({
					isWalletReady: config.isWalletReady
				});
				const props = createRouteProps();

				// Act:
				const screenTester = new ScreenTester(Send, props);

				// Assert:
				if (expected.isLoading)
					screenTester.expectElement('loading-indicator');
				else
					screenTester.notExpectElement('loading-indicator');
			});
		};

		const loadingStateTests = [
			{
				description: 'shows loading indicator when wallet is not ready',
				config: { isWalletReady: false },
				expected: { isLoading: true }
			},
			{
				description: 'hides loading indicator when wallet is ready',
				config: { isWalletReady: true },
				expected: { isLoading: false }
			}
		];

		loadingStateTests.forEach(test => {
			runLoadingStateTest(test.description, test.config, test.expected);
		});
	});

	describe('send button state', () => {
		const runSendButtonStateTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				mockWalletControllerConfigured({
					isNetworkConnectionReady: config.isNetworkConnectionReady,
					currentAccountInfo: { ...regularAccountInfo, balance: '0.2' }
				});
				mockTransactionFees(config.transactionFees, config.isFeesReady, { [currentAccount.address]: '0.2' });
				const props = createRouteProps(config.routeParams);

				// Act:
				const screenTester = new ScreenTester(Send, props);
				await screenTester.waitForTimer(); // complete the initial load

				// Assert:
				if (expected.isDisabled)
					screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
				else
					screenTester.expectButtonEnabled(SCREEN_TEXT.buttonSend);
			});
		};

		const sendButtonStateTests = [
			{
				description: 'send button is enabled when the form is complete and the balance covers the fee',
				config: {
					isNetworkConnectionReady: true,
					transactionFees: TRANSACTION_FEES,
					isFeesReady: true,
					routeParams: { recipientAddress: recipientAccount.address, amount: '1' }
				},
				expected: { isDisabled: false }
			},
			{
				description: 'send button is disabled when network is not connected',
				config: {
					isNetworkConnectionReady: false,
					transactionFees: TRANSACTION_FEES,
					isFeesReady: true,
					routeParams: { recipientAddress: recipientAccount.address, amount: '1' }
				},
				expected: { isDisabled: true }
			},
			{
				description: 'send button is disabled when transaction fees are not loaded',
				config: {
					isNetworkConnectionReady: true,
					transactionFees: null,
					isFeesReady: false,
					routeParams: { recipientAddress: recipientAccount.address, amount: '1' }
				},
				expected: { isDisabled: true }
			},
			{
				description: 'send button is disabled when transaction fees are not ready',
				config: {
					isNetworkConnectionReady: true,
					transactionFees: TRANSACTION_FEES,
					isFeesReady: false,
					routeParams: { recipientAddress: recipientAccount.address, amount: '1' }
				},
				expected: { isDisabled: true }
			},
			{
				description: 'send button is disabled when recipient is empty',
				config: {
					isNetworkConnectionReady: true,
					transactionFees: TRANSACTION_FEES,
					isFeesReady: true,
					routeParams: { recipientAddress: '', amount: '1' }
				},
				expected: { isDisabled: true }
			},
			{
				description: 'send button is disabled when amount exceeds the balance',
				config: {
					isNetworkConnectionReady: true,
					transactionFees: TRANSACTION_FEES,
					isFeesReady: true,
					routeParams: { recipientAddress: recipientAccount.address, amount: '1000000001' }
				},
				expected: { isDisabled: true }
			},
			{
				description: 'send button is disabled when the account does not own the requested token',
				config: {
					isNetworkConnectionReady: true,
					transactionFees: TRANSACTION_FEES,
					isFeesReady: true,
					routeParams: { recipientAddress: recipientAccount.address, amount: '0', tokenId: activeToken.id }
				},
				expected: { isDisabled: true }
			}
		];

		sendButtonStateTests.forEach(test => {
			runSendButtonStateTest(test.description, test.config, test.expected);
		});
	});

	describe('fee alert', () => {
		const runFeeAlertTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				mockWalletControllerConfigured({
					currentAccountInfo: { ...cosignatoryAccountInfo, balance: config.currentAccountBalance },
					multisig: { multisigAccounts: [{ ...multisigAccountInfo, tokens: TOKEN_LIST }] }
				});
				mockTransactionFees(TRANSACTION_FEES, true, config.reservedAmounts);
				const props = createRouteProps({
					senderAddress: config.senderAddress,
					recipientAddress: recipientAccount.address,
					amount: '1'
				});

				// Act:
				const screenTester = new ScreenTester(Send, props);
				await screenTester.waitForTimer(); // complete the initial load

				// Assert:
				screenTester.expectText([expected.alertText]);
				screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
			});
		};

		const feeAlertTests = [
			{
				description: 'shows the insufficient balance alert when sender is current account and not enough balance',
				config: {
					senderAddress: currentAccount.address,
					currentAccountBalance: '0.19',
					reservedAmounts: { [currentAccount.address]: '0.2' }
				},
				expected: { alertText: SCREEN_TEXT.textAlertInsufficientBalance }
			},
			{
				description: 'shows the insufficient balance alert when sender is multisig account and not enough balance',
				config: {
					senderAddress: multisigAccount.address,
					currentAccountBalance: '10.39',
					reservedAmounts: { [currentAccount.address]: '10.4' }
				},
				expected: { alertText: SCREEN_TEXT.textAlertMultisigInsufficientBalance }
			}
		];

		feeAlertTests.forEach(test => {
			runFeeAlertTest(test.description, test.config, test.expected);
		});
	});

	describe('send transaction flow', () => {
		it('initiates transaction when send button is pressed with valid data', async () => {
			// Arrange:
			const createTransactionMock = jest.fn().mockResolvedValue(createMockTransactionBundle());
			mockWalletControllerConfigured({
				transfer: { createTransaction: createTransactionMock }
			});
			mockTransactionFees(TRANSACTION_FEES, true);
			const props = createRouteProps({ recipientAddress: recipientAccount.address, amount: '1' });
			const screenTester = new ScreenTester(Send, props);
			await screenTester.waitForTimer(); // complete the initial load

			// Act:
			screenTester.pressButton(SCREEN_TEXT.buttonSend);
			await screenTester.waitForTimer(); // dialog

			// Assert:
			expect(createTransactionMock).toHaveBeenCalled();
		});

		it('fills form and submits transaction successfully', async () => {
			// Arrange:
			const transactionBundle = createMockTransactionBundle();
			const createTransactionMock = jest.fn().mockResolvedValue(transactionBundle);
			const walletControllerMock = mockWalletControllerConfigured({
				transfer: { createTransaction: createTransactionMock }
			});
			const expectedTransactionOptions = {
				senderPublicKey: currentAccount.publicKey,
				recipientAddress: recipientAccount.address,
				tokens: [{ ...nativeToken, amount: '10' }],
				messageText: 'Test transaction message',
				isMessageEncrypted: false
			};
			mockTransactionFees(TRANSACTION_FEES, true);
			mockPasscode();
			mockRouter();
			const screenTester = new ScreenTester(Send, createRouteProps());
			await screenTester.waitForTimer(); // complete the initial load

			// Act:
			screenTester.inputText(SCREEN_TEXT.inputRecipientLabel, recipientAccount.address);
			screenTester.inputText(SCREEN_TEXT.inputAmountLabel, '10');
			screenTester.inputText(SCREEN_TEXT.inputMessageLabel, 'Test transaction message');
			await screenTester.waitForTimer(); // form validation
			screenTester.pressButton(SCREEN_TEXT.buttonSend);
			await screenTester.waitForTimer(); // dialog
			screenTester.pressButton(SCREEN_TEXT.buttonConfirm);
			await screenTester.waitForTimer(); // passcode
			await screenTester.waitForTimer(); // sign
			await screenTester.waitForTimer(); // announce

			// Assert:
			expect(createTransactionMock).toHaveBeenCalledWith(expectedTransactionOptions);
			expect(walletControllerMock.signTransactionBundle).toHaveBeenCalledWith(transactionBundle, undefined);
			expect(walletControllerMock.announceSignedTransactionBundle).toHaveBeenCalledWith({
				transactions: [{ hash: 'mockHash' }]
			});
		});
	});
});
