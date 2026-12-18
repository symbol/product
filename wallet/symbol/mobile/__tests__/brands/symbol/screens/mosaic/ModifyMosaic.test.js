import { MosaicSupplyChangeAction } from '@/app/constants';
import { ModifyMosaic } from '@/brand/screens/mosaic/ModifyMosaic';
import { AccountFixtureBuilder } from '__fixtures__/local/AccountFixtureBuilder';
import { AccountInfoFixtureBuilder } from '__fixtures__/local/AccountInfoFixtureBuilder';
import { NetworkPropertiesFixtureBuilder } from '__fixtures__/local/NetworkPropertiesFixtureBuilder';
import { TransactionFeeFixtureBuilder } from '__fixtures__/local/TransactionFeeFixtureBuilder';
import { ScreenTester } from '__tests__/ScreenTester';
import { createAddressBookMock, mockLocalization, mockPasscode, mockRouter, mockWalletController } from '__tests__/mock-helpers';

// Constants

const CHAIN_NAME = 'symbol';
const NETWORK_IDENTIFIER = 'testnet';
const TICKER = 'XYM';
const DEFAULT_CURRENT_ACCOUNT_BALANCE = '1000';

const TOKEN_ID = '78C3CDF0896248DB';
const TOKEN_NAME = 'my.mutable.mosaic';
const TOKEN_DIVISIBILITY = 0;
const DIVISIBLE_TOKEN_DIVISIBILITY = 2;

const CURRENT_SUPPLY = '1000';
const CURRENT_SUPPLY_TEXT = '1 000';
const INCREASED_SUPPLY = '1500';
const INCREASE_DELTA = '500';
const INCREASE_DELTA_TEXT = '+500';
const DECREASED_SUPPLY = '400';
const DECREASE_DELTA = '600';
const DECREASE_DELTA_TEXT = '-600';
const EXCESSIVE_SUPPLY = '8999999999000001';
const FRACTIONAL_SUPPLY = '10.5';
const TOO_MANY_DECIMALS_SUPPLY = '1000.555';
const EMPTY_SUPPLY = '';

// Screen Text

const SCREEN_TEXT = {
	// Section titles and descriptions
	textScreenTitle: 'screenTitle_ModifyMosaic',
	textDescription: 'screen_mosaic_modify_description_intro',

	// Mosaic info card field titles
	textFieldTitleTokenId: 'fieldTitle_tokenId',
	textDivisibilityTitle: 'fieldTitle_divisibility',

	// Supply delta summary
	textCurrentSupplyLabel: 'screen_mosaic_label_currentSupply',
	textDeltaLabel: 'screen_mosaic_label_delta',

	// Input labels (accessibility)
	inputNewSupplyLabel: 'screen_mosaic_label_newSupply',

	// Fee selector
	textFeeSpeedTitle: 'inputLabel_feeSpeed',
	textAlertInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description',

	// Buttons
	buttonSend: 'button_send',
	buttonConfirm: 'button_confirm',

	// Confirmation dialog
	textConfirmDialogTitle: 'screen_mosaic_modify_dialog_confirm_title',

	// Validation errors
	errorSupplyUnchanged: 'validationError_mosaicSupplyUnchanged',
	errorSupplyHigh: 'validationError_mosaicSupplyHigh',
	errorSupplyWhole: 'validationError_mosaicSupplyWhole',
	errorSupplyDecimals: 'validationError_mosaicSupplyDecimals',
	errorFieldRequired: 'validationError_fieldRequired'
};

const validationErrors = [
	SCREEN_TEXT.errorSupplyUnchanged,
	SCREEN_TEXT.errorSupplyHigh,
	SCREEN_TEXT.errorSupplyWhole,
	SCREEN_TEXT.errorSupplyDecimals,
	SCREEN_TEXT.errorFieldRequired
];

// Account Fixtures

const currentAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
	.build();

const walletAccounts = [currentAccount];

// Network Properties Fixtures

const symbolNetworkProperties = NetworkPropertiesFixtureBuilder
	.createWithType(CHAIN_NAME, NETWORK_IDENTIFIER)
	.build();

// Transaction Fee Fixtures

const transactionFees = [
	TransactionFeeFixtureBuilder
		.createWithAmounts('0.1', '0.2', '0.3', CHAIN_NAME, NETWORK_IDENTIFIER)
		.build()
];

// Token Info Fixtures

const tokenInfo = {
	id: TOKEN_ID,
	name: TOKEN_NAME,
	names: [TOKEN_NAME],
	divisibility: TOKEN_DIVISIBILITY,
	supply: CURRENT_SUPPLY
};

const divisibleTokenInfo = {
	...tokenInfo,
	divisibility: DIVISIBLE_TOKEN_DIVISIBILITY
};

// Mock Supply Change Transaction Bundle (returned by the token module)

const supplyChangeTransaction = {
	type: 'mosaicSupplyChange',
	signerAddress: currentAccount.address,
	tokenId: TOKEN_ID,
	action: 'Increase',
	delta: INCREASE_DELTA,
	fee: { token: { amount: '0.1' } }
};

const supplyChangeTransactionBundle = {
	transactions: [supplyChangeTransaction],
	applyFeeTier: jest.fn()
};

// Signed Transaction Bundle Fixtures

const signedTransactionBundle = {
	transactions: [{ hash: 'SIGNED_TX_HASH' }]
};

// Setup

const setupMocks = (overrides = {}) => {
	mockLocalization();

	const currentAccountInfo = AccountInfoFixtureBuilder
		.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
		.setBalance(overrides.currentAccountBalance ?? DEFAULT_CURRENT_ACCOUNT_BALANCE)
		.build();
	const walletControllerMock = mockWalletController({
		chainName: CHAIN_NAME,
		networkIdentifier: NETWORK_IDENTIFIER,
		ticker: TICKER,
		networkProperties: symbolNetworkProperties,
		isWalletReady: overrides.isWalletReady ?? true,
		isNetworkConnectionReady: overrides.isNetworkConnectionReady ?? true,
		currentAccount,
		currentAccountInfo,
		accounts: {
			[NETWORK_IDENTIFIER]: walletAccounts
		},
		networkApi: {
			token: {
				fetchTokenInfo: jest.fn().mockResolvedValue(overrides.token ?? tokenInfo)
			}
		},
		signTransactionBundle: jest.fn().mockResolvedValue(signedTransactionBundle),
		announceSignedTransactionBundle: jest.fn().mockResolvedValue({}),
		modules: {
			mosaic: {
				createSupplyChangeTransaction: jest.fn().mockReturnValue(supplyChangeTransactionBundle)
			},
			transfer: {
				calculateTransactionFees: jest.fn().mockResolvedValue(transactionFees)
			},
			addressBook: createAddressBookMock([])
		}
	});

	return { walletControllerMock };
};

// Renders the screen and waits for the initial mosaic info load

const renderModifyMosaicScreen = async (routeParams = {}) => {
	const props = {
		route: {
			params: {
				chainName: CHAIN_NAME,
				mosaicId: TOKEN_ID,
				...routeParams
			}
		}
	};
	const screenTester = new ScreenTester(ModifyMosaic, props);
	await screenTester.waitForTimer(); // mosaic info load

	return screenTester;
};

// Enters a new total supply and waits for the debounced fee calculation

const enterNewSupply = async (screenTester, supply) => {
	screenTester.inputText(SCREEN_TEXT.inputNewSupplyLabel, supply);
	await screenTester.waitForTimer(); // fee calculation
};

describe('screens/mosaic/ModifyMosaic', () => {
	beforeEach(() => {
		jest.useFakeTimers();
		jest.clearAllMocks();
	});

	afterEach(() => {
		jest.clearAllTimers();
		jest.useRealTimers();
	});

	describe('render', () => {
		it('renders the title, description, supply labels and the send button', async () => {
			// Arrange:
			setupMocks();
			const expectedTexts = [
				SCREEN_TEXT.textScreenTitle,
				SCREEN_TEXT.textDescription,
				SCREEN_TEXT.textFieldTitleTokenId,
				SCREEN_TEXT.textDivisibilityTitle,
				SCREEN_TEXT.textCurrentSupplyLabel,
				SCREEN_TEXT.textDeltaLabel,
				SCREEN_TEXT.buttonSend
			];

			// Act:
			const screenTester = await renderModifyMosaicScreen();

			// Assert:
			screenTester.expectText(expectedTexts);
		});

		it('shows the mosaic name, id and divisibility in the info card', async () => {
			// Arrange:
			setupMocks();
			const expectedTexts = [TOKEN_NAME, TOKEN_ID];
			const expectedDivisibilityText = String(TOKEN_DIVISIBILITY);

			// Act:
			const screenTester = await renderModifyMosaicScreen();

			// Assert:
			screenTester.expectText(expectedTexts);
			screenTester.expectText([expectedDivisibilityText], true); // "0" is also the unchanged supply delta
		});

		it('shows a loading indicator until the wallet and mosaic are ready', async () => {
			// Arrange:
			setupMocks({ isWalletReady: false });

			// Act:
			const screenTester = new ScreenTester(ModifyMosaic, {
				route: { params: { chainName: CHAIN_NAME, mosaicId: TOKEN_ID } }
			});

			// Assert:
			screenTester.expectLoadingIndicator();
		});
	});

	describe('current supply', () => {
		it('pre-fills the new supply input with the current mosaic supply', async () => {
			// Arrange:
			setupMocks();

			// Act:
			const screenTester = await renderModifyMosaicScreen();

			// Assert:
			screenTester.expectInputValue(CURRENT_SUPPLY);
		});

		it('shows the grouped current supply in the delta summary', async () => {
			// Arrange:
			setupMocks();

			// Act:
			const screenTester = await renderModifyMosaicScreen();

			// Assert: both the current and the new supply row show the untouched supply
			screenTester.expectText([CURRENT_SUPPLY_TEXT], true);
		});
	});

	describe('supply delta', () => {
		const runSupplyDeltaTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks();
				const screenTester = await renderModifyMosaicScreen();

				// Act:
				await enterNewSupply(screenTester, config.newSupply);

				// Assert:
				screenTester.expectText([expected.deltaText]);
			});
		};

		const supplyDeltaTests = [
			{
				description: 'shows a positive delta when the supply is increased',
				config: { newSupply: INCREASED_SUPPLY },
				expected: { deltaText: INCREASE_DELTA_TEXT }
			},
			{
				description: 'shows a negative delta when the supply is decreased',
				config: { newSupply: DECREASED_SUPPLY },
				expected: { deltaText: DECREASE_DELTA_TEXT }
			}
		];

		supplyDeltaTests.forEach(test => {
			runSupplyDeltaTest(test.description, test.config, test.expected);
		});
	});

	describe('supply validation', () => {
		const runSupplyValidationTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks({ token: config.token });
				const screenTester = await renderModifyMosaicScreen();

				// Act:
				if (config.newSupply !== undefined)
					await enterNewSupply(screenTester, config.newSupply);

				// Assert:
				if (expected.errorText)
					screenTester.expectText([expected.errorText]);
				else
					screenTester.notExpectText(validationErrors);
			});
		};

		const supplyValidationTests = [
			{
				description: 'renders the unchanged error when the supply is left at its current value',
				config: {},
				expected: { errorText: SCREEN_TEXT.errorSupplyUnchanged }
			},
			{
				description: 'renders the required error when the supply is cleared',
				config: { newSupply: EMPTY_SUPPLY },
				expected: { errorText: SCREEN_TEXT.errorFieldRequired }
			},
			{
				description: 'renders the whole-number error when a fraction is entered for an indivisible mosaic',
				config: { newSupply: FRACTIONAL_SUPPLY },
				expected: { errorText: SCREEN_TEXT.errorSupplyWhole }
			},
			{
				description: 'renders the decimals error when more decimals than the divisibility are entered',
				config: { token: divisibleTokenInfo, newSupply: TOO_MANY_DECIMALS_SUPPLY },
				expected: { errorText: SCREEN_TEXT.errorSupplyDecimals }
			},
			{
				description: 'renders the supply-too-high error when the supply exceeds the network maximum',
				config: { newSupply: EXCESSIVE_SUPPLY },
				expected: { errorText: SCREEN_TEXT.errorSupplyHigh }
			},
			{
				description: 'renders no error for a valid supply change',
				config: { newSupply: INCREASED_SUPPLY },
				expected: { errorText: null }
			}
		];

		supplyValidationTests.forEach(test => {
			runSupplyValidationTest(test.description, test.config, test.expected);
		});
	});

	describe('fee selector', () => {
		it('hides the fee selector while the supply is unchanged', async () => {
			// Arrange:
			setupMocks();

			// Act:
			const screenTester = await renderModifyMosaicScreen();

			// Assert:
			screenTester.notExpectText([SCREEN_TEXT.textFeeSpeedTitle]);
		});

		it('shows the fee selector once a supply change triggers fee calculation', async () => {
			// Arrange:
			setupMocks();
			const screenTester = await renderModifyMosaicScreen();

			// Act:
			await enterNewSupply(screenTester, INCREASED_SUPPLY);

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textFeeSpeedTitle]);
		});
	});

	describe('fee alert', () => {
		it('shows the insufficient balance alert when sender is current account and not enough balance', async () => {
			// Arrange:
			setupMocks({ currentAccountBalance: '0.19' });
			const screenTester = await renderModifyMosaicScreen();

			// Act:
			await enterNewSupply(screenTester, INCREASED_SUPPLY);

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textAlertInsufficientBalance]);
			screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
		});
	});

	describe('send button', () => {
		const runSendButtonStateTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks({ isNetworkConnectionReady: config.isNetworkConnectionReady });
				const screenTester = await renderModifyMosaicScreen();

				// Act:
				if (config.newSupply)
					await enterNewSupply(screenTester, config.newSupply);

				// Assert:
				if (expected.isDisabled)
					screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
				else
					screenTester.expectButtonEnabled(SCREEN_TEXT.buttonSend);
			});
		};

		const sendButtonTests = [
			{
				description: 'disables the send button while the supply is unchanged',
				config: { isNetworkConnectionReady: true },
				expected: { isDisabled: true }
			},
			{
				description: 'disables the send button when the network connection is not ready',
				config: { isNetworkConnectionReady: false, newSupply: INCREASED_SUPPLY },
				expected: { isDisabled: true }
			},
			{
				description: 'enables the send button once the network, a valid supply change and fees are ready',
				config: { isNetworkConnectionReady: true, newSupply: INCREASED_SUPPLY },
				expected: { isDisabled: false }
			}
		];

		sendButtonTests.forEach(test => {
			runSendButtonStateTest(test.description, test.config, test.expected);
		});
	});

	describe('send transaction flow', () => {
		const runSendTransactionTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const { walletControllerMock } = setupMocks();
				mockPasscode();
				mockRouter({ goBack: jest.fn() });
				const screenTester = await renderModifyMosaicScreen();

				// Act:
				await enterNewSupply(screenTester, config.newSupply);

				screenTester.pressButton(SCREEN_TEXT.buttonSend);
				await screenTester.waitForTimer(); // create transaction, open confirmation dialog
				screenTester.expectText([SCREEN_TEXT.textConfirmDialogTitle]);
				screenTester.expectTextCount(SCREEN_TEXT.textFieldTitleTokenId, 2); // screen label + dialog row
				screenTester.expectTextCount(TOKEN_ID, 2);

				screenTester.pressButton(SCREEN_TEXT.buttonConfirm);
				await screenTester.waitForTimer(); // passcode success, send execution delay
				await screenTester.waitForTimer(); // sign transaction
				await screenTester.waitForTimer(); // announce transaction

				// Assert:
				expect(walletControllerMock.modules.mosaic.createSupplyChangeTransaction)
					.toHaveBeenCalledWith(expect.objectContaining(expected.transactionOptions));
				expect(walletControllerMock.signTransactionBundle).toHaveBeenCalledWith(supplyChangeTransactionBundle, undefined);
				expect(walletControllerMock.announceSignedTransactionBundle).toHaveBeenCalledWith(signedTransactionBundle);
			});
		};

		const sendTransactionTests = [
			{
				description: 'increases the supply on behalf of the current account',
				config: { newSupply: INCREASED_SUPPLY },
				expected: {
					transactionOptions: {
						mosaicId: TOKEN_ID,
						divisibility: TOKEN_DIVISIBILITY,
						delta: INCREASE_DELTA,
						action: MosaicSupplyChangeAction.Increase
					}
				}
			},
			{
				description: 'decreases the supply on behalf of the current account',
				config: { newSupply: DECREASED_SUPPLY },
				expected: {
					transactionOptions: {
						mosaicId: TOKEN_ID,
						divisibility: TOKEN_DIVISIBILITY,
						delta: DECREASE_DELTA,
						action: MosaicSupplyChangeAction.Decrease
					}
				}
			}
		];

		sendTransactionTests.forEach(test => {
			runSendTransactionTest(test.description, test.config, test.expected);
		});
	});
});
