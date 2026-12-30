import { CreateMosaic } from '@/brand/screens/mosaic/CreateMosaic';
import { DEFAULT_MOSAIC_DIVISIBILITY, MOSAIC_NEVER_EXPIRING_DURATION } from '@/brand/screens/mosaic/constants';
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
const VALID_SUPPLY = '100';

// Screen Text

const SCREEN_TEXT = {
	// Section titles and descriptions
	textMosaicTitle: 'screen_mosaic_title_mosaic',
	textMosaicDescription: 'screen_mosaic_description_mosaic',
	textCreatorTitle: 'screen_mosaic_title_sender',
	textQuantityTitle: 'screen_mosaic_title_quantity',
	textQuantityDescription: 'screen_mosaic_description_quantity',
	textDurationTitle: 'screen_mosaic_title_duration',
	textDurationDescription: 'screen_mosaic_description_duration',
	textFlagsTitle: 'screen_mosaic_title_flags',

	// Flag section titles and descriptions
	textSupplyMutableTitle: 'screen_mosaic_title_supplyMutable',
	textSupplyMutableDescription: 'screen_mosaic_description_supplyMutable',
	textTransferableTitle: 'screen_mosaic_title_transferable',
	textTransferableDescription: 'screen_mosaic_description_transferable',
	textRestrictableTitle: 'screen_mosaic_title_restrictable',
	textRestrictableDescription: 'screen_mosaic_description_restrictable',
	textRevokableTitle: 'screen_mosaic_title_revokable',
	textRevokableDescription: 'screen_mosaic_description_revokable',

	// Duration / expiration summary
	textExpirationPermanent: 'screen_mosaic_description_expirationPermanent',
	textDurationBlocksChip: 'screen_mosaic_chip_durationBlocks',
	textSmallestSendWhole: 'screen_mosaic_label_wholeTokensOnly',

	// Fee alert
	textAlertInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description',

	// Buttons
	buttonSend: 'button_send',
	buttonConfirm: 'button_confirm',

	// Checkboxes
	checkboxExpires: 'screen_mosaic_checkbox_expires',
	checkboxSupplyMutable: 'screen_mosaic_checkbox_supplyMutable',
	checkboxTransferable: 'screen_mosaic_checkbox_transferable',
	checkboxRestrictable: 'screen_mosaic_checkbox_restrictable',
	checkboxRevokable: 'screen_mosaic_checkbox_revokable',

	// Input labels (accessibility)
	inputTotalSupplyLabel: 'screen_mosaic_label_totalSupply',
	inputDurationBlocksLabel: 'screen_mosaic_inputLabel_durationBlocks',

	// Confirmation dialog
	textConfirmDialogTitle: 'screen_mosaic_create_dialog_confirm_title',
	textFieldTitleTokenId: 'fieldTitle_tokenId',

	// Validation errors
	errorFieldRequired: 'validationError_fieldRequired',
	errorSupplyLow: 'validationError_mosaicSupplyLow',
	errorSupplyHigh: 'validationError_mosaicSupplyHigh',
	errorSupplyWhole: 'validationError_mosaicSupplyWhole',
	errorSupplyDecimals: 'validationError_mosaicSupplyDecimals',
	errorDurationLow: 'validationError_mosaicDurationLow',
	errorDurationHigh: 'validationError_mosaicDurationHigh'
};

// Grouped error texts used to assert the absence of validation errors on valid input

const SUPPLY_ERROR_TEXTS = [
	SCREEN_TEXT.errorFieldRequired,
	SCREEN_TEXT.errorSupplyLow,
	SCREEN_TEXT.errorSupplyHigh,
	SCREEN_TEXT.errorSupplyWhole,
	SCREEN_TEXT.errorSupplyDecimals
];

const DURATION_ERROR_TEXTS = [
	SCREEN_TEXT.errorFieldRequired,
	SCREEN_TEXT.errorDurationLow,
	SCREEN_TEXT.errorDurationHigh
];

// The mosaic flag checkbox each flag is toggled with

const flagCheckboxLabels = {
	isSupplyMutable: SCREEN_TEXT.checkboxSupplyMutable,
	isTransferable: SCREEN_TEXT.checkboxTransferable,
	isRestrictable: SCREEN_TEXT.checkboxRestrictable,
	isRevokable: SCREEN_TEXT.checkboxRevokable
};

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

// Mock Mosaic Creation Transaction Bundle (returned by the token module)

const mosaicDefinitionTransaction = {
	type: 'mosaicDefinition',
	signerAddress: currentAccount.address,
	tokenId: TOKEN_ID,
	divisibility: 0,
	duration: MOSAIC_NEVER_EXPIRING_DURATION,
	isSupplyMutable: true,
	isTransferable: true,
	isRestrictable: false,
	isRevokable: false
};

const mosaicSupplyChangeTransaction = {
	type: 'mosaicSupplyChange',
	delta: '100'
};

const mosaicAggregateTransaction = {
	type: 'aggregateComplete',
	signerAddress: currentAccount.address,
	innerTransactions: [mosaicDefinitionTransaction, mosaicSupplyChangeTransaction],
	fee: { token: { amount: '0.1' } }
};

const mosaicTransactionBundle = {
	transactions: [mosaicAggregateTransaction],
	applyFeeTier: jest.fn()
};

// Signed Transaction Bundle Fixtures

const signedTransactionBundle = {
	transactions: [{ hash: 'SIGNED_TX_HASH' }]
};

// Module Mock Factories

const createMosaicModuleMock = () => ({
	createTransaction: jest.fn().mockReturnValue(mosaicTransactionBundle)
});

const createTransferModuleMock = () => ({
	calculateTransactionFees: jest.fn().mockResolvedValue(transactionFees)
});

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
		currentAccount,
		currentAccountInfo,
		accounts: {
			[NETWORK_IDENTIFIER]: walletAccounts
		},
		signTransactionBundle: jest.fn().mockResolvedValue(signedTransactionBundle),
		announceSignedTransactionBundle: jest.fn().mockResolvedValue({}),
		modules: {
			mosaic: createMosaicModuleMock(),
			transfer: createTransferModuleMock(),
			addressBook: createAddressBookMock([])
		}
	});

	return { walletControllerMock };
};

// Renders the screen and waits for the initial sender options to load

const renderCreateMosaicScreen = async () => {
	const screenTester = new ScreenTester(CreateMosaic);
	await screenTester.waitForTimer(); // sender options load

	return screenTester;
};

// Fills the mosaic form (divisibility, supply, duration and flags) from a form config

const fillMosaicForm = (screenTester, config) => {
	if (config.divisibility !== DEFAULT_MOSAIC_DIVISIBILITY)
		screenTester.pressButton(config.divisibility);

	screenTester.inputText(SCREEN_TEXT.inputTotalSupplyLabel, config.supply);

	if (config.isExpiring) {
		screenTester.pressButton(SCREEN_TEXT.checkboxExpires);
		screenTester.inputText(SCREEN_TEXT.inputDurationBlocksLabel, config.duration);
	}

	(config.flagsToToggle ?? []).forEach(flagName => screenTester.pressButton(flagCheckboxLabels[flagName]));
};

describe('screens/mosaic/CreateMosaic', () => {
	beforeEach(() => {
		jest.useFakeTimers();
		jest.clearAllMocks();
	});

	afterEach(() => {
		jest.clearAllTimers();
		jest.useRealTimers();
	});

	describe('render', () => {
		it('renders section titles and descriptions with the send button', async () => {
			// Arrange:
			setupMocks();
			const expectedTexts = [
				SCREEN_TEXT.textMosaicTitle,
				SCREEN_TEXT.textMosaicDescription,
				SCREEN_TEXT.textCreatorTitle,
				SCREEN_TEXT.textQuantityTitle,
				SCREEN_TEXT.textQuantityDescription,
				SCREEN_TEXT.textDurationTitle,
				SCREEN_TEXT.textDurationDescription,
				SCREEN_TEXT.textFlagsTitle,
				SCREEN_TEXT.textSupplyMutableTitle,
				SCREEN_TEXT.textSupplyMutableDescription,
				SCREEN_TEXT.textTransferableTitle,
				SCREEN_TEXT.textTransferableDescription,
				SCREEN_TEXT.textRestrictableTitle,
				SCREEN_TEXT.textRestrictableDescription,
				SCREEN_TEXT.textRevokableTitle,
				SCREEN_TEXT.textRevokableDescription,
				SCREEN_TEXT.buttonSend
			];

			// Act:
			const screenTester = await renderCreateMosaicScreen();

			// Assert:
			screenTester.expectText(expectedTexts);
		});
	});

	describe('quantity', () => {
		const runQuantityTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks();
				const screenTester = await renderCreateMosaicScreen();

				// Act:
				if (config.divisibility !== DEFAULT_MOSAIC_DIVISIBILITY)
					screenTester.pressButton(config.divisibility);

				screenTester.inputText(SCREEN_TEXT.inputTotalSupplyLabel, config.supply);
				await screenTester.waitForTimer(); // fee calculation

				// Assert:
				if (expected.errorText)
					screenTester.expectText([expected.errorText]);
				else
					screenTester.notExpectText(SUPPLY_ERROR_TEXTS);

				if (expected.visibleText)
					screenTester.expectText(expected.visibleText);
			});
		};

		const quantityTests = [
			{
				description: 'renders no error and the whole-token hint for a valid whole supply',
				config: { divisibility: '0', supply: '100' },
				expected: { errorText: null, visibleText: [SCREEN_TEXT.textSmallestSendWhole] }
			},
			{
				description: 'renders the required error for an empty supply',
				config: { divisibility: '0', supply: '' },
				expected: { errorText: SCREEN_TEXT.errorFieldRequired }
			},
			{
				description: 'renders the low error when the supply is below one atomic unit',
				config: { divisibility: '0', supply: '0' },
				expected: { errorText: SCREEN_TEXT.errorSupplyLow }
			},
			{
				description: 'renders the whole-number error when a zero-divisibility supply has decimals',
				config: { divisibility: '0', supply: '1.5' },
				expected: { errorText: SCREEN_TEXT.errorSupplyWhole }
			},
			{
				description: 'renders no error when the supply equals the maximum',
				config: { divisibility: '0', supply: '8999999999000000' },
				expected: { errorText: null }
			},
			{
				description: 'renders the high error when the supply exceeds the maximum',
				config: { divisibility: '0', supply: '8999999999000001' },
				expected: { errorText: SCREEN_TEXT.errorSupplyHigh }
			},
			{
				description: 'renders no error and the smallest-fraction hint for a valid fractional supply',
				config: { divisibility: '3', supply: '1.5' },
				expected: { errorText: null, visibleText: ['0.001'] }
			},
			{
				description: 'renders the decimals error when the supply has more decimals than the divisibility',
				config: { divisibility: '3', supply: '1.2345' },
				expected: { errorText: SCREEN_TEXT.errorSupplyDecimals }
			}
		];

		quantityTests.forEach(test => {
			runQuantityTest(test.description, test.config, test.expected);
		});
	});

	describe('duration', () => {
		describe('expiry checkbox', () => {
			const runExpiryCheckboxTest = (description, config, expected) => {
				it(description, async () => {
					// Arrange:
					setupMocks();
					const screenTester = await renderCreateMosaicScreen();

					// Act:
					for (let press = 0; press < config.pressCount; press++)
						screenTester.pressButton(SCREEN_TEXT.checkboxExpires);

					// Assert:
					screenTester.expectText(expected.visibleText);
					screenTester.notExpectText(expected.hiddenText);
					screenTester.expectAccessibilityValue(SCREEN_TEXT.checkboxExpires, { text: expected.checkboxState });
				});
			};

			const expiryCheckboxTests = [
				{
					description: 'shows the permanent note and hides the duration input by default',
					config: { pressCount: 0 },
					expected: {
						visibleText: [SCREEN_TEXT.textExpirationPermanent],
						hiddenText: [SCREEN_TEXT.textDurationBlocksChip, SCREEN_TEXT.inputDurationBlocksLabel],
						checkboxState: 'unchecked'
					}
				},
				{
					description: 'reveals the duration input and hides the permanent note when expiring is enabled',
					config: { pressCount: 1 },
					expected: {
						visibleText: [SCREEN_TEXT.textDurationBlocksChip, SCREEN_TEXT.inputDurationBlocksLabel],
						hiddenText: [SCREEN_TEXT.textExpirationPermanent],
						checkboxState: 'checked'
					}
				},
				{
					description: 'restores the permanent note when expiring is toggled off again',
					config: { pressCount: 2 },
					expected: {
						visibleText: [SCREEN_TEXT.textExpirationPermanent],
						hiddenText: [SCREEN_TEXT.textDurationBlocksChip, SCREEN_TEXT.inputDurationBlocksLabel],
						checkboxState: 'unchecked'
					}
				}
			];

			expiryCheckboxTests.forEach(test => {
				runExpiryCheckboxTest(test.description, test.config, test.expected);
			});
		});

		describe('duration input', () => {
			const runDurationInputTest = (description, config, expected) => {
				it(description, async () => {
					// Arrange:
					setupMocks();
					const screenTester = await renderCreateMosaicScreen();
					screenTester.inputText(SCREEN_TEXT.inputTotalSupplyLabel, VALID_SUPPLY); // isolate the duration validation
					screenTester.pressButton(SCREEN_TEXT.checkboxExpires); // reveal the duration input (prefills one year)

					// Act:
					screenTester.inputText(SCREEN_TEXT.inputDurationBlocksLabel, config.duration);
					await screenTester.waitForTimer(); // fee calculation

					// Assert:
					if (expected.errorText)
						screenTester.expectText([expected.errorText]);
					else
						screenTester.notExpectText(DURATION_ERROR_TEXTS);
				});
			};

			const durationInputTests = [
				{
					description: 'renders no error for a valid duration',
					config: { duration: '1000' },
					expected: { errorText: null }
				},
				{
					description: 'renders the required error for an empty duration',
					config: { duration: '' },
					expected: { errorText: SCREEN_TEXT.errorFieldRequired }
				},
				{
					description: 'renders the low error for a duration below the minimum',
					config: { duration: '0' },
					expected: { errorText: SCREEN_TEXT.errorDurationLow }
				},
				{
					description: 'renders the high error for a duration above the maximum',
					config: { duration: '99999999' },
					expected: { errorText: SCREEN_TEXT.errorDurationHigh }
				}
			];

			durationInputTests.forEach(test => {
				runDurationInputTest(test.description, test.config, test.expected);
			});
		});
	});

	describe('fee alert', () => {
		it('shows the insufficient balance alert when sender is current account and not enough balance', async () => {
			// Arrange:
			setupMocks({ currentAccountBalance: '0.19' });
			const screenTester = await renderCreateMosaicScreen();

			// Act:
			screenTester.inputText(SCREEN_TEXT.inputTotalSupplyLabel, VALID_SUPPLY);
			await screenTester.waitForTimer(); // fee calculation

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textAlertInsufficientBalance]);
			screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
		});
	});

	describe('send transaction flow', () => {
		const runSendTransactionTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const { walletControllerMock } = setupMocks();
				mockPasscode();
				mockRouter({ goToHome: jest.fn() });
				const screenTester = await renderCreateMosaicScreen();

				// Act:
				fillMosaicForm(screenTester, config);
				await screenTester.waitForTimer(); // fee calculation

				screenTester.pressButton(SCREEN_TEXT.buttonSend);
				await screenTester.waitForTimer(); // create transaction, open confirmation dialog
				screenTester.expectText([SCREEN_TEXT.textConfirmDialogTitle, SCREEN_TEXT.textFieldTitleTokenId, TOKEN_ID]);

				screenTester.pressButton(SCREEN_TEXT.buttonConfirm);
				await screenTester.waitForTimer(); // passcode success, send execution delay
				await screenTester.waitForTimer(); // sign transaction
				await screenTester.waitForTimer(); // announce transaction

				// Assert:
				expect(walletControllerMock.modules.mosaic.createTransaction)
					.toHaveBeenCalledWith(expect.objectContaining(expected.transactionOptions));
				expect(walletControllerMock.signTransactionBundle).toHaveBeenCalledWith(mosaicTransactionBundle, undefined);
				expect(walletControllerMock.announceSignedTransactionBundle).toHaveBeenCalledWith(signedTransactionBundle);
			});
		};

		const sendTransactionTests = [
			{
				description: 'creates and sends an unlimited-duration mosaic with the default flags',
				config: {
					divisibility: '0',
					supply: '100',
					isExpiring: false,
					flagsToToggle: []
				},
				expected: {
					transactionOptions: {
						initialSupply: '100',
						divisibility: 0,
						duration: MOSAIC_NEVER_EXPIRING_DURATION,
						isSupplyMutable: false,
						isTransferable: true,
						isRestrictable: false,
						isRevokable: false
					}
				}
			},
			{
				description: 'creates and sends a limited-duration mosaic with restrictable and revokable enabled',
				config: {
					divisibility: '3',
					supply: '500',
					isExpiring: true,
					duration: '1000',
					flagsToToggle: ['isRestrictable', 'isRevokable']
				},
				expected: {
					transactionOptions: {
						initialSupply: '500',
						divisibility: 3,
						duration: 1000,
						isSupplyMutable: false,
						isTransferable: true,
						isRestrictable: true,
						isRevokable: true
					}
				}
			},
			{
				description: 'creates and sends a limited-duration mosaic with supply mutable enabled and transferable disabled',
				config: {
					divisibility: '6',
					supply: '1',
					isExpiring: true,
					duration: '5000',
					flagsToToggle: ['isSupplyMutable', 'isTransferable']
				},
				expected: {
					transactionOptions: {
						initialSupply: '1',
						divisibility: 6,
						duration: 5000,
						isSupplyMutable: true,
						isTransferable: false,
						isRestrictable: false,
						isRevokable: false
					}
				}
			}
		];

		sendTransactionTests.forEach(test => {
			runSendTransactionTest(test.description, test.config, test.expected);
		});
	});
});
