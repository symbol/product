import { RevokeMosaic } from '@/brand/screens/mosaic/RevokeMosaic';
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
const TOKEN_NAME = 'my.revokable.mosaic';
const TOKEN_DIVISIBILITY = 0;
const TOKEN_SUPPLY = '750';

const HOLDER_A_BALANCE = '1000';
const HOLDER_B_BALANCE = '500';
const CREATOR_BALANCE = '250';
const TYPED_HOLDER_BALANCE = '20';
const VALID_AMOUNT = '5';
const EXCESSIVE_AMOUNT = '5000';

// Screen Text

const SCREEN_TEXT = {
	// Section titles and descriptions
	textScreenTitle: 'screenTitle_RevokeMosaic',
	textDescription: 'screen_mosaic_revoke_description_intro',
	textFromTitle: 'screen_mosaic_revoke_title_from',
	textFieldTitleTokenId: 'fieldTitle_tokenId',
	textDivisibilityTitle: 'fieldTitle_divisibility',
	textSupplyTitle: 'fieldTitle_supply',

	// Input labels (accessibility)
	inputAmountLabel: 'inputLabel_amount',
	inputAccountLabel: 'fieldTitle_account',

	// Picker icons (accessibility)
	iconHolderPicker: 'chevron-down',

	// Fee selector
	textFeeSpeedTitle: 'inputLabel_feeSpeed',
	textAlertInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description',

	// Buttons
	buttonSend: 'button_send',
	buttonConfirm: 'button_confirm',

	// Confirmation dialog
	textConfirmDialogTitle: 'component_transactionConfirmationDialog_title_confirmTransfer',

	// Validation errors
	errorBalanceNotEnough: 'validationError_balanceNotEnough',
	errorRevokeSender: 'validationError_mosaicRevokeSender',

	// Alerts
	textNoHoldersAlert: 'screen_mosaic_revoke_alert_noHolders_description'
};

// Account Fixtures

const currentAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
	.build();

const holderAccountA = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 1)
	.build();

const holderAccountB = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 2)
	.build();

const typedHolderAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 3)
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

// Token Info and Holders Fixtures

const tokenInfo = {
	id: TOKEN_ID,
	name: TOKEN_NAME,
	names: [TOKEN_NAME],
	divisibility: TOKEN_DIVISIBILITY,
	supply: TOKEN_SUPPLY
};

const creatorHolder = { address: currentAccount.address, amount: CREATOR_BALANCE };

const holders = [
	{ address: holderAccountA.address, amount: HOLDER_A_BALANCE },
	{ address: holderAccountB.address, amount: HOLDER_B_BALANCE }
];

const holdersIncludingCreator = [...holders, creatorHolder];

const creatorOnlyHolders = [creatorHolder];

// Mock Revocation Transaction Bundle (returned by the token module)

const revocationTransaction = {
	type: 'mosaicSupplyRevocation',
	signerAddress: currentAccount.address,
	sourceAddress: holderAccountA.address,
	token: { id: TOKEN_ID, amount: VALID_AMOUNT },
	fee: { token: { amount: '0.1' } }
};

const revokeTransactionBundle = {
	transactions: [revocationTransaction],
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
				fetchMosaicOwners: jest.fn().mockResolvedValue({ data: overrides.owners ?? holders, nextCursor: null }),
				// Balance of a holder outside the loaded list, reached only by typing its address
				fetchMosaicBalance: jest.fn().mockResolvedValue(TYPED_HOLDER_BALANCE),
				createRevocationTransaction: jest.fn().mockReturnValue(revokeTransactionBundle)
			},
			transfer: {
				calculateTransactionFees: jest.fn().mockResolvedValue(transactionFees)
			},
			addressBook: createAddressBookMock([])
		}
	});

	return { walletControllerMock };
};

// Renders the screen and waits for the initial loads (sender options, mosaic info, holders)

const renderRevokeMosaicScreen = async (routeParams = {}) => {
	const props = {
		route: {
			params: {
				chainName: CHAIN_NAME,
				mosaicId: TOKEN_ID,
				...routeParams
			}
		}
	};
	const screenTester = new ScreenTester(RevokeMosaic, props);
	await screenTester.waitForTimer(); // sender options, mosaic info and holders load

	return screenTester;
};

// Opens the holder picker and selects the holder with the given address

const selectSourceHolder = (screenTester, address) => {
	screenTester.presButtonByLabel(SCREEN_TEXT.iconHolderPicker);
	screenTester.pressButton(address);
};

// Types a source address and waits for the held amount fetch of an address outside the loaded holders

const inputSourceAddress = async (screenTester, address) => {
	screenTester.inputText(SCREEN_TEXT.inputAccountLabel, address);
	await screenTester.waitForTimer(); // holder fetch
};

describe('screens/mosaic/RevokeMosaic', () => {
	beforeEach(() => {
		jest.useFakeTimers();
		jest.clearAllMocks();
	});

	afterEach(() => {
		jest.clearAllTimers();
		jest.useRealTimers();
	});

	describe('render', () => {
		it('renders the title, description, section titles and the send button', async () => {
			// Arrange:
			setupMocks();
			const expectedTexts = [
				SCREEN_TEXT.textScreenTitle,
				SCREEN_TEXT.textDescription,
				SCREEN_TEXT.textFromTitle,
				SCREEN_TEXT.buttonSend
			];

			// Act:
			const screenTester = await renderRevokeMosaicScreen();

			// Assert:
			screenTester.expectText(expectedTexts);
		});

		it('shows the mosaic name, id, divisibility and total supply in the info card', async () => {
			// Arrange:
			setupMocks();
			const expectedTexts = [
				TOKEN_NAME,
				SCREEN_TEXT.textFieldTitleTokenId,
				TOKEN_ID,
				SCREEN_TEXT.textDivisibilityTitle,
				SCREEN_TEXT.textSupplyTitle,
				TOKEN_SUPPLY
			];
			const expectedDivisibilityText = String(TOKEN_DIVISIBILITY);

			// Act:
			const screenTester = await renderRevokeMosaicScreen();

			// Assert:
			screenTester.expectText(expectedTexts);
			screenTester.expectText([expectedDivisibilityText], true); // "0" is also the available balance before a holder is picked
		});

		it('shows a loading indicator until the wallet, mosaic and holders are ready', async () => {
			// Arrange:
			setupMocks({ isWalletReady: false });

			// Act:
			const screenTester = new ScreenTester(RevokeMosaic, {
				route: { params: { chainName: CHAIN_NAME, mosaicId: TOKEN_ID } }
			});

			// Assert:
			screenTester.expectLoadingIndicator();
		});
	});

	describe('source account', () => {
		const runSourceAccountTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks({ owners: config.owners });
				const screenTester = await renderRevokeMosaicScreen();

				// Act:
				screenTester.presButtonByLabel(SCREEN_TEXT.iconHolderPicker);

				// Assert:
				screenTester.notExpectText([currentAccount.address]);
				expected.sourceAddressList.forEach(address => screenTester.expectTextCount(address, 1));
			});
		};

		const sourceAccountTests = [
			{
				description: 'lists all mosaic holders as selectable options',
				config: { owners: holders },
				expected: { sourceAddressList: [holderAccountA.address, holderAccountB.address] }
			},
			{
				description: 'excludes the creator from the holder options when the creator also holds the mosaic',
				config: { owners: holdersIncludingCreator },
				expected: { sourceAddressList: [holderAccountA.address, holderAccountB.address] }
			}
		];

		sourceAccountTests.forEach(test => {
			runSourceAccountTest(test.description, test.config, test.expected);
		});
	});

	describe('no holders alert', () => {
		const runNoHoldersAlertTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks({ owners: config.owners });

				// Act:
				const screenTester = await renderRevokeMosaicScreen();

				// Assert:
				if (expected.isAlertRendered)
					screenTester.expectText([SCREEN_TEXT.textNoHoldersAlert]);
				else
					screenTester.notExpectText([SCREEN_TEXT.textNoHoldersAlert]);
			});
		};

		const noHoldersAlertTests = [
			{
				description: 'renders the no-holders alert when only the creator holds the mosaic',
				config: { owners: creatorOnlyHolders },
				expected: { isAlertRendered: true }
			},
			{
				description: 'renders the no-holders alert when nobody holds the mosaic',
				config: { owners: [] },
				expected: { isAlertRendered: true }
			},
			{
				description: 'does not render the no-holders alert when other accounts hold the mosaic',
				config: { owners: holders },
				expected: { isAlertRendered: false }
			}
		];

		noHoldersAlertTests.forEach(test => {
			runNoHoldersAlertTest(test.description, test.config, test.expected);
		});
	});

	describe('amount validation', () => {
		const runAmountValidationTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks();
				const screenTester = await renderRevokeMosaicScreen();
				selectSourceHolder(screenTester, holderAccountA.address); // available balance becomes the holder balance

				// Act:
				screenTester.inputText(SCREEN_TEXT.inputAmountLabel, config.amount);
				await screenTester.waitForTimer(); // fee calculation

				// Assert:
				if (expected.errorText)
					screenTester.expectText([expected.errorText]);
				else
					screenTester.notExpectText([SCREEN_TEXT.errorBalanceNotEnough]);
			});
		};

		const amountValidationTests = [
			{
				description: 'renders no error for an amount within the holder balance',
				config: { amount: VALID_AMOUNT },
				expected: { errorText: null }
			},
			{
				description: 'renders the balance-not-enough error when the amount exceeds the holder balance',
				config: { amount: EXCESSIVE_AMOUNT },
				expected: { errorText: SCREEN_TEXT.errorBalanceNotEnough }
			}
		];

		amountValidationTests.forEach(test => {
			runAmountValidationTest(test.description, test.config, test.expected);
		});
	});

	describe('fee selector', () => {
		it('hides the fee selector until a holder and an amount are provided', async () => {
			// Arrange:
			setupMocks();

			// Act:
			const screenTester = await renderRevokeMosaicScreen();

			// Assert:
			screenTester.notExpectText([SCREEN_TEXT.textFeeSpeedTitle]);
		});

		it('shows the fee selector after a holder and an amount trigger fee calculation', async () => {
			// Arrange:
			setupMocks();
			const screenTester = await renderRevokeMosaicScreen();

			// Act:
			selectSourceHolder(screenTester, holderAccountA.address);
			screenTester.inputText(SCREEN_TEXT.inputAmountLabel, VALID_AMOUNT);
			await screenTester.waitForTimer(); // fee calculation

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textFeeSpeedTitle]);
		});
	});

	describe('fee alert', () => {
		it('shows the insufficient balance alert when sender is current account and not enough balance', async () => {
			// Arrange:
			setupMocks({ currentAccountBalance: '0.19' });
			const screenTester = await renderRevokeMosaicScreen();

			// Act:
			selectSourceHolder(screenTester, holderAccountA.address);
			screenTester.inputText(SCREEN_TEXT.inputAmountLabel, VALID_AMOUNT);
			await screenTester.waitForTimer(); // fee calculation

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
				const screenTester = await renderRevokeMosaicScreen();

				// Act:
				if (config.selectHolder) {
					selectSourceHolder(screenTester, holderAccountA.address);
					screenTester.inputText(SCREEN_TEXT.inputAmountLabel, VALID_AMOUNT);
					await screenTester.waitForTimer(); // fee calculation
				}

				// Assert:
				if (expected.isDisabled)
					screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
				else
					screenTester.expectButtonEnabled(SCREEN_TEXT.buttonSend);
			});
		};

		const sendButtonTests = [
			{
				description: 'disables the send button when no holder is selected',
				config: { isNetworkConnectionReady: true, selectHolder: false },
				expected: { isDisabled: true }
			},
			{
				description: 'disables the send button when the network connection is not ready',
				config: { isNetworkConnectionReady: false, selectHolder: true },
				expected: { isDisabled: true }
			},
			{
				description: 'enables the send button once the network, a holder, a valid amount and fees are ready',
				config: { isNetworkConnectionReady: true, selectHolder: true },
				expected: { isDisabled: false }
			}
		];

		sendButtonTests.forEach(test => {
			runSendButtonStateTest(test.description, test.config, test.expected);
		});
	});

	describe('route params', () => {
		it('pre-fills the amount from the amount route param', async () => {
			// Arrange:
			setupMocks();

			// Act:
			const screenTester = await renderRevokeMosaicScreen({ amount: VALID_AMOUNT });

			// Assert:
			screenTester.expectInputValue(VALID_AMOUNT);
		});

		it('pre-selects the source holder from the sourceAddress route param', async () => {
			// Arrange:
			setupMocks();

			// Act:
			const screenTester = await renderRevokeMosaicScreen({ sourceAddress: holderAccountA.address });

			// Assert:
			screenTester.expectInputValue(holderAccountA.address);
		});
	});

	describe('typed source address', () => {
		it('fetches the held amount of a typed address outside the loaded holders', async () => {
			// Arrange:
			const { walletControllerMock } = setupMocks();
			const screenTester = await renderRevokeMosaicScreen();

			// Act:
			await inputSourceAddress(screenTester, typedHolderAccount.address);

			// Assert:
			expect(walletControllerMock.modules.mosaic.fetchMosaicBalance).toHaveBeenCalledWith(TOKEN_ID, typedHolderAccount.address);
		});

		it('does not fetch a typed address that is a loaded holder', async () => {
			// Arrange:
			const { walletControllerMock } = setupMocks();
			const screenTester = await renderRevokeMosaicScreen();

			// Act:
			await inputSourceAddress(screenTester, holderAccountA.address);

			// Assert:
			expect(walletControllerMock.modules.mosaic.fetchMosaicBalance).not.toHaveBeenCalled();
		});

		it('renders the sender error without fetching when the typed address is the creator account', async () => {
			// Arrange:
			const { walletControllerMock } = setupMocks();
			const screenTester = await renderRevokeMosaicScreen();

			// Act:
			await inputSourceAddress(screenTester, currentAccount.address);

			// Assert:
			screenTester.expectText([SCREEN_TEXT.errorRevokeSender]);
			expect(walletControllerMock.modules.mosaic.fetchMosaicBalance).not.toHaveBeenCalled();
		});

		describe('amount validation', () => {
			const runTypedAmountValidationTest = (description, config, expected) => {
				it(description, async () => {
					// Arrange:
					setupMocks();
					const screenTester = await renderRevokeMosaicScreen();
					await inputSourceAddress(screenTester, typedHolderAccount.address); // available balance becomes the fetched amount

					// Act:
					screenTester.inputText(SCREEN_TEXT.inputAmountLabel, config.amount);
					await screenTester.waitForTimer(); // fee calculation

					// Assert:
					if (expected.errorText)
						screenTester.expectText([expected.errorText]);
					else
						screenTester.notExpectText([SCREEN_TEXT.errorBalanceNotEnough]);
				});
			};

			const typedAmountValidationTests = [
				{
					description: 'renders no error for an amount within the fetched held amount',
					config: { amount: VALID_AMOUNT },
					expected: { errorText: null }
				},
				{
					description: 'renders the balance-not-enough error when the amount exceeds the fetched held amount',
					config: { amount: EXCESSIVE_AMOUNT },
					expected: { errorText: SCREEN_TEXT.errorBalanceNotEnough }
				}
			];

			typedAmountValidationTests.forEach(test => {
				runTypedAmountValidationTest(test.description, test.config, test.expected);
			});
		});
	});

	describe('send transaction flow', () => {
		const runSendTransactionTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				const { walletControllerMock } = setupMocks();
				mockPasscode();
				mockRouter({ goBack: jest.fn() });
				const screenTester = await renderRevokeMosaicScreen();

				// Act:
				if (config.isSourceAddressTyped)
					await inputSourceAddress(screenTester, config.sourceAddress);
				else
					selectSourceHolder(screenTester, config.sourceAddress);
				screenTester.inputText(SCREEN_TEXT.inputAmountLabel, config.amount);
				await screenTester.waitForTimer(); // fee calculation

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
				expect(walletControllerMock.modules.mosaic.createRevocationTransaction)
					.toHaveBeenCalledWith(expect.objectContaining(expected.transactionOptions));
				expect(walletControllerMock.signTransactionBundle).toHaveBeenCalledWith(revokeTransactionBundle, undefined);
				expect(walletControllerMock.announceSignedTransactionBundle).toHaveBeenCalledWith(signedTransactionBundle);
			});
		};

		const sendTransactionTests = [
			{
				description: 'revokes the mosaic from the selected holder on behalf of the current account',
				config: { sourceAddress: holderAccountA.address, amount: VALID_AMOUNT },
				expected: {
					transactionOptions: {
						mosaicId: TOKEN_ID,
						divisibility: TOKEN_DIVISIBILITY,
						amount: VALID_AMOUNT,
						sourceAddress: holderAccountA.address
					}
				}
			},
			{
				description: 'revokes the mosaic from a typed holder outside the loaded holders',
				config: { sourceAddress: typedHolderAccount.address, amount: VALID_AMOUNT, isSourceAddressTyped: true },
				expected: {
					transactionOptions: {
						mosaicId: TOKEN_ID,
						divisibility: TOKEN_DIVISIBILITY,
						amount: VALID_AMOUNT,
						sourceAddress: typedHolderAccount.address
					}
				}
			}
		];

		sendTransactionTests.forEach(test => {
			runSendTransactionTest(test.description, test.config, test.expected);
		});
	});
});
