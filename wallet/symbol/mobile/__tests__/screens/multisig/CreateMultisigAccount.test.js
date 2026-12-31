import { SymbolTransactionType } from '@/app/constants';
import { CreateMultisigAccount } from '@/app/screens/multisig/CreateMultisigAccount';
import { AccountFixtureBuilder } from '__fixtures__/local/AccountFixtureBuilder';
import { NetworkPropertiesFixtureBuilder } from '__fixtures__/local/NetworkPropertiesFixtureBuilder';
import { TransactionFeeFixtureBuilder } from '__fixtures__/local/TransactionFeeFixtureBuilder';
import { ScreenTester } from '__tests__/ScreenTester';
import { createAddressBookMock, mockLocalization, mockPasscode, mockRouter, mockWalletController } from '__tests__/mock-helpers';
import { ACTION_TYPE, addCosignatory, applyCounterAction } from '__tests__/screens/multisig/multisig-test-helper';

// Mocks

jest.mock('@/app/hooks/useAccountBalances', () => ({
	useAccountBalances: jest.fn()
}));

jest.mock('@/app/hooks/useAccountMultisigStates', () => ({
	useAccountMultisigStates: jest.fn()
}));

// Constants

const CHAIN_NAME = 'symbol';
const NETWORK_IDENTIFIER = 'testnet';
const TICKER = 'XYM';

const DEFAULT_BALANCE = '1000';
const HASH_LOCK_AMOUNT = '10';

// Screen Text

const SCREEN_TEXT = {
	// Screen titles
	textScreenTitle: 'screen_multisig_create_title_intro',
	textScreenDescription: 'screen_multisig_create_description_intro',

	// Account selector
	labelSelectAccount: 'screen_multisig_create_inputLabel_accountToConvert',
	textSharedAccountWarning: 'screen_multisig_create_alert_sharedAccountWarning_description',
	checkboxSharedAccountConfirm: 'screen_multisig_create_checkbox_sharedAccountConfirm',
	textCurrentAccountName: 'My Account',
	textWalletAccountName: 'Savings',
	textMultisigAccountName: 'Cosigner 2',
	textCosignatoryAccountName: 'Cosigner 3',

	// Fee alert
	textAlertInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description',

	// Cosignatory section
	textCosignatoryTitle: 'screen_multisig_title_cosignatory',
	textCosignatoryDescription: 'screen_multisig_create_description_cosignatory',
	textCosignatoryWarning: 'screen_multisig_alert_currentAccountWarning_description',

	// Cosignatory input errors
	textErrorCosignatorySelf: 'screen_multisig_validationError_cosignatorySelf',
	textErrorCosignatoryDuplicate: 'screen_multisig_validationError_cosignatoryDuplicate',
	textErrorCosignatoryMultisig: 'screen_multisig_validationError_cosignatoryMultisig',

	// Approvals section
	textApprovalsTitle: 'screen_multisig_title_approvals',
	textApprovalsDescription: 'screen_multisig_description_approvals screen_multisig_description_minRemoval',
	textMinApprovals: 'fieldTitle_minApprovals',
	textMinRemovals: 'fieldTitle_minRemovals',
	textMinApprovalWarning: 'screen_multisig_alert_minApprovalWarning_description',

	// Buttons (text)
	buttonSend: 'button_send',
	buttonAdd: 'button_add',
	buttonConfirm: 'button_confirm',

	// Button labels (accessibility)
	labelButtonDelete: 'delete',
	labelButtonPlus: 'plus',
	labelButtonMinus: 'minus',

	// Input labels
	labelInputAddress: 'inputLabel_address',

	// Dialog
	textDialogAddCosignatoryTitle: 'screen_multisig_dialog_addCosignatory_title',
	textDialogConfirmTitle: 'screen_multisig_create_dialog_confirm_title',
	textDialogConfirmText: 'screen_multisig_create_dialog_confirm_description'
};

// Account Fixtures

const currentAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
	.build();

const cosignerAccount1 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 1)
	.setName('Cosigner 1')
	.build();

const cosignerAccount2 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 2)
	.setName('Cosigner 2')
	.build();

const cosignerAccount3 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 3)
	.setName('Cosigner 3')
	.build();

const walletAccount = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 4)
	.setName('Savings')
	.build();

const walletAccounts = [currentAccount, cosignerAccount1, cosignerAccount2, cosignerAccount3, walletAccount];

// Network Properties Fixtures

const networkProperties = NetworkPropertiesFixtureBuilder
	.createWithType(CHAIN_NAME, NETWORK_IDENTIFIER)
	.build();

// Transaction Fee Fixtures

const bundleTransactionFees = TransactionFeeFixtureBuilder
	.createWithAmounts('0.1', '0.2', '0.3', CHAIN_NAME, NETWORK_IDENTIFIER)
	.build();

const transactionFees = [bundleTransactionFees, bundleTransactionFees];

// Mock Transaction Bundle

const mockInnerTransaction = {
	type: 'multisigAccountModification',
	signerAddress: walletAccount.address,
	minApprovalDelta: 1,
	minRemovalDelta: 1,
	addressAdditions: [currentAccount.address],
	addressDeletions: []
};

const mockHashLockTransaction = {
	type: SymbolTransactionType.HASH_LOCK,
	signerPublicKey: walletAccount.publicKey,
	signerAddress: walletAccount.address,
	token: { amount: HASH_LOCK_AMOUNT },
	lockedAmount: HASH_LOCK_AMOUNT,
	duration: 1000,
	fee: { token: { amount: '0.2' } }
};

const mockAggregateTransaction = {
	type: 'aggregateBonded',
	signerPublicKey: walletAccount.publicKey,
	signerAddress: walletAccount.address,
	innerTransactions: [mockInnerTransaction],
	fee: { token: { amount: '0.2' } }
};

const mockTransactionBundle = {
	transactions: [mockHashLockTransaction, mockAggregateTransaction],
	applyFeeTier: jest.fn()
};

// Route Props

const routeProps = {
	route: {
		params: {
			chainName: CHAIN_NAME
		}
	}
};

// Multisig Module Mock Factory

const createMultisigModuleMock = multisigCosignerAddresses => ({
	fetchAccountInfo: jest.fn(async address => ({ address, isMultisig: multisigCosignerAddresses.includes(address) })),
	createConversionTransaction: jest.fn().mockReturnValue(mockTransactionBundle)
});

// Transfer Module Mock Factory

const createTransferModuleMock = () => ({
	calculateTransactionFees: jest.fn().mockResolvedValue(transactionFees)
});

// Account State Mocks

const createAccountStates = accountsWithState => Object.fromEntries(walletAccounts.map(account => [
	account.publicKey,
	accountsWithState.includes(account)
]));

const createAccountBalances = walletAccountBalance => Object.fromEntries(walletAccounts.map(account => [
	account.publicKey,
	{ balance: account === walletAccount ? walletAccountBalance : DEFAULT_BALANCE }
]));

// Setup

const setupMocks = (config = {}) => {
	const {
		multisigAccounts = [],
		cosignatoryAccounts = [],
		multisigCosignerAddresses = [],
		walletAccountBalance = DEFAULT_BALANCE
	} = config;
	const { useAccountBalances, useAccountMultisigStates } = require('@/app/hooks');

	mockLocalization();
	useAccountBalances.mockReturnValue({
		accountBalances: createAccountBalances(walletAccountBalance)
	});
	useAccountMultisigStates.mockReturnValue({
		accountMultisigStates: createAccountStates(multisigAccounts),
		accountCosignatoryStates: createAccountStates(cosignatoryAccounts)
	});

	const walletControllerMock = mockWalletController({
		chainName: CHAIN_NAME,
		networkIdentifier: NETWORK_IDENTIFIER,
		networkProperties,
		ticker: TICKER,
		currentAccount,
		accounts: {
			[NETWORK_IDENTIFIER]: walletAccounts
		},
		signTransactionBundle: jest.fn().mockResolvedValue({
			transactions: [{ hash: 'SIGNED_TX_HASH' }]
		}),
		announceSignedTransactionBundle: jest.fn().mockResolvedValue({}),
		modules: {
			addressBook: createAddressBookMock(),
			multisig: createMultisigModuleMock(multisigCosignerAddresses),
			transfer: createTransferModuleMock()
		}
	});

	return { walletControllerMock };
};

const selectWalletAccount = async screenTester => {
	screenTester.selectDropdownOption(SCREEN_TEXT.labelSelectAccount, SCREEN_TEXT.textWalletAccountName);
	await screenTester.waitForTimer(); // fee calculation
};

describe('screens/multisig/CreateMultisigAccount', () => {
	beforeEach(() => {
		jest.useFakeTimers();
		jest.clearAllMocks();
	});

	afterEach(() => {
		jest.clearAllTimers();
		jest.useRealTimers();
	});

	describe('render', () => {
		it('renders screen text with titles, descriptions, account selector and send button', () => {
			// Arrange:
			setupMocks();
			const expectedTexts = [
				SCREEN_TEXT.textScreenTitle,
				SCREEN_TEXT.textScreenDescription,
				SCREEN_TEXT.labelSelectAccount,
				SCREEN_TEXT.textSharedAccountWarning,
				SCREEN_TEXT.checkboxSharedAccountConfirm,
				SCREEN_TEXT.textCosignatoryTitle,
				SCREEN_TEXT.textCosignatoryDescription,
				SCREEN_TEXT.textApprovalsTitle,
				SCREEN_TEXT.textApprovalsDescription,
				SCREEN_TEXT.textMinApprovals,
				SCREEN_TEXT.textMinRemovals,
				SCREEN_TEXT.buttonSend
			];

			// Act:
			const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

			// Assert:
			screenTester.expectText(expectedTexts);
		});
	});

	describe('account selector', () => {
		it('disables multisig and cosignatory accounts', () => {
			// Arrange:
			setupMocks({
				multisigAccounts: [cosignerAccount2],
				cosignatoryAccounts: [cosignerAccount3]
			});
			const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

			// Act:
			screenTester.pressButton(SCREEN_TEXT.labelSelectAccount);

			// Assert:
			screenTester.expectButtonDisabled(SCREEN_TEXT.textMultisigAccountName);
			screenTester.expectButtonDisabled(SCREEN_TEXT.textCosignatoryAccountName);
			screenTester.expectButtonEnabled(SCREEN_TEXT.textWalletAccountName);
		});
	});

	describe('fee alert', () => {
		it('shows the insufficient balance alert when sender is selected account and not enough balance', async () => {
			// Arrange:
			setupMocks({ walletAccountBalance: '10.39' });
			const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

			// Act:
			await selectWalletAccount(screenTester);
			screenTester.pressButton(SCREEN_TEXT.checkboxSharedAccountConfirm);

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textAlertInsufficientBalance]);
			screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
		});
	});

	describe('cosignatory section', () => {
		it('renders current account as default cosigner', () => {
			// Arrange:
			setupMocks();

			// Act:
			const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

			// Assert:
			screenTester.expectText([currentAccount.address]);
		});

		it('removes the current account from the cosigners when it is selected for the conversion', async () => {
			// Arrange:
			setupMocks();
			const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

			// Act:
			screenTester.pressButton(SCREEN_TEXT.labelSelectAccount);
			screenTester.pressButton(SCREEN_TEXT.textCurrentAccountName, 0); // selector row, rendered before the cosigner row
			await screenTester.waitForTimer(); // fee calculation

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textCurrentAccountName]);
			screenTester.notExpectText([currentAccount.address, SCREEN_TEXT.textCosignatoryWarning]);
		});

		describe('modifying cosignatory list', () => {
			const runCosignatoryModificationTest = (description, config, expected) => {
				it(description, async () => {
					// Arrange:
					setupMocks();
					const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

					// Act:
					for (const action of config.actions) {
						if (action.type === ACTION_TYPE.ADD_COSIGNATORY) 
							await addCosignatory(screenTester, SCREEN_TEXT, action.address);
						 else if (action.type === ACTION_TYPE.REMOVE_COSIGNATORY) 
							screenTester.presButtonByLabel(SCREEN_TEXT.labelButtonDelete, action.index);
						
					}

					// Assert:
					screenTester.expectText(expected.visibleAddresses);
					if (expected.notVisibleAddresses?.length)
						screenTester.notExpectText(expected.notVisibleAddresses);
					
					if (expected.warningVisible)
						screenTester.expectText([SCREEN_TEXT.textCosignatoryWarning]);
					else
						screenTester.notExpectText([SCREEN_TEXT.textCosignatoryWarning]);
				});
			};

			const cosignatoryModificationTests = [
				{
					description: 'adds new cosigner when pressing add and inserting address',
					config: {
						actions: [
							{ type: ACTION_TYPE.ADD_COSIGNATORY, address: cosignerAccount1.address }
						]
					},
					expected: {
						visibleAddresses: [currentAccount.address, cosignerAccount1.address],
						warningVisible: false
					}
				},
				{
					description: 'removes cosigner when pressing delete button',
					config: {
						actions: [
							{ type: ACTION_TYPE.ADD_COSIGNATORY, address: cosignerAccount1.address },
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 1 } // remove cosignerAccount1
						]
					},
					expected: {
						visibleAddresses: [currentAccount.address],
						notVisibleAddresses: [cosignerAccount1.address],
						warningVisible: false
					}
				},
				{
					description: 'shows warning when current account is removed from list',
					config: {
						actions: [
							{ type: ACTION_TYPE.ADD_COSIGNATORY, address: cosignerAccount1.address },
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 0 } // remove current account
						]
					},
					expected: {
						visibleAddresses: [cosignerAccount1.address],
						notVisibleAddresses: [currentAccount.address],
						warningVisible: true
					}
				}
			];

			cosignatoryModificationTests.forEach(test => {
				runCosignatoryModificationTest(test.description, test.config, test.expected);
			});
		});
	});

	describe('cosignatory validation', () => {
		const runCosignatoryValidationTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks({ multisigCosignerAddresses: config.multisigCosignerAddresses });
				const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);
				await selectWalletAccount(screenTester);

				// Act:
				await addCosignatory(screenTester, SCREEN_TEXT, config.address);

				// Assert:
				screenTester.expectText([expected.errorText, SCREEN_TEXT.textDialogAddCosignatoryTitle]);
			});
		};

		const cosignatoryValidationTests = [
			{
				description: 'renders the self error when the account is the one being converted',
				config: {
					address: walletAccount.address,
					multisigCosignerAddresses: []
				},
				expected: {
					errorText: SCREEN_TEXT.textErrorCosignatorySelf
				}
			},
			{
				description: 'renders the duplicate error when a listed address ends with a space',
				config: {
					address: `${currentAccount.address} `,
					multisigCosignerAddresses: []
				},
				expected: {
					errorText: SCREEN_TEXT.textErrorCosignatoryDuplicate
				}
			},
			{
				description: 'renders the multisig error when the account is a multisig account',
				config: {
					address: cosignerAccount1.address,
					multisigCosignerAddresses: [cosignerAccount1.address]
				},
				expected: {
					errorText: SCREEN_TEXT.textErrorCosignatoryMultisig
				}
			}
		];

		cosignatoryValidationTests.forEach(test => {
			runCosignatoryValidationTest(test.description, test.config, test.expected);
		});
	});

	describe('minimum approval alert', () => {
		const runMinApprovalAlertTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks();
				const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

				// Act:
				for (const address of config.cosignersToAdd)
					await addCosignatory(screenTester, SCREEN_TEXT, address);

				// Assert:
				if (expected.isAlertVisible)
					screenTester.expectText([SCREEN_TEXT.textMinApprovalWarning]);
				else
					screenTester.notExpectText([SCREEN_TEXT.textMinApprovalWarning]);
			});
		};

		const minApprovalAlertTests = [
			{
				description: 'hides the minimum approval alert when the only cosigner must approve',
				config: {
					cosignersToAdd: []
				},
				expected: {
					isAlertVisible: false
				}
			},
			{
				description: 'shows the minimum approval alert when one of two cosigners can approve',
				config: {
					cosignersToAdd: [cosignerAccount1.address]
				},
				expected: {
					isAlertVisible: true
				}
			}
		];

		minApprovalAlertTests.forEach(test => {
			runMinApprovalAlertTest(test.description, test.config, test.expected);
		});
	});

	describe('approvals section', () => {
		const runApprovalsTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks();
				const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

				// Add cosigners to have multiple options
				for (const address of config.cosignersToAdd || [])
					await addCosignatory(screenTester, SCREEN_TEXT, address);

				// Act:
				for (const action of config.actions)
					applyCounterAction(screenTester, SCREEN_TEXT, action);

				// Assert:
				screenTester.expectText([expected.approvalsText], true);
				screenTester.expectText([expected.removalsText], true);
			});
		};

		const approvalsTests = [
			{
				description: 'starts with 1 of 1 for approvals and removals with single cosigner',
				config: {
					cosignersToAdd: [],
					actions: []
				},
				expected: {
					approvalsText: '1 of 1',
					removalsText: '1 of 1'
				}
			},
			{
				description: 'increments approval when pressing plus for approvals',
				config: {
					cosignersToAdd: [cosignerAccount1.address, cosignerAccount2.address, cosignerAccount3.address],
					actions: [
						{ type: ACTION_TYPE.INCREMENT_APPROVAL }
					]
				},
				expected: {
					approvalsText: '2 of 4',
					removalsText: '1 of 4'
				}
			},
			{
				description: 'increments removal when pressing plus for removals',
				config: {
					cosignersToAdd: [cosignerAccount1.address, cosignerAccount2.address, cosignerAccount3.address],
					actions: [
						{ type: ACTION_TYPE.INCREMENT_REMOVAL }
					]
				},
				expected: {
					approvalsText: '1 of 4',
					removalsText: '2 of 4'
				}
			},
			{
				description: 'decrements approval when pressing minus for approvals',
				config: {
					cosignersToAdd: [cosignerAccount1.address, cosignerAccount2.address, cosignerAccount3.address],
					actions: [
						{ type: ACTION_TYPE.INCREMENT_APPROVAL },
						{ type: ACTION_TYPE.INCREMENT_APPROVAL },
						{ type: ACTION_TYPE.DECREMENT_APPROVAL }
					]
				},
				expected: {
					approvalsText: '2 of 4',
					removalsText: '1 of 4'
				}
			},
			{
				description: 'decrements removal when pressing minus for removals',
				config: {
					cosignersToAdd: [cosignerAccount1.address, cosignerAccount2.address, cosignerAccount3.address],
					actions: [
						{ type: ACTION_TYPE.INCREMENT_REMOVAL },
						{ type: ACTION_TYPE.INCREMENT_REMOVAL },
						{ type: ACTION_TYPE.DECREMENT_REMOVAL }
					]
				},
				expected: {
					approvalsText: '1 of 4',
					removalsText: '2 of 4'
				}
			}
		];

		approvalsTests.forEach(test => {
			runApprovalsTest(test.description, test.config, test.expected);
		});
	});

	describe('send button availability', () => {
		const runSendButtonTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks();
				const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);

				// Act:
				if (config.isAccountSelected)
					await selectWalletAccount(screenTester);

				if (config.isSharedAccountConfirmed)
					screenTester.pressButton(SCREEN_TEXT.checkboxSharedAccountConfirm);

				if (config.isOnlyCosignerRemoved)
					screenTester.presButtonByLabel(SCREEN_TEXT.labelButtonDelete);

				await screenTester.waitForTimer(); // fee recalculation

				// Assert:
				if (expected.isDisabled)
					screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
				else
					screenTester.expectButtonEnabled(SCREEN_TEXT.buttonSend);
			});
		};

		const sendButtonTests = [
			{
				description: 'send button is enabled when the form is complete and the warning is confirmed',
				config: {
					isAccountSelected: true,
					isSharedAccountConfirmed: true,
					isOnlyCosignerRemoved: false
				},
				expected: {
					isDisabled: false
				}
			},
			{
				description: 'send button is disabled when no account is selected',
				config: {
					isAccountSelected: false,
					isSharedAccountConfirmed: true,
					isOnlyCosignerRemoved: false
				},
				expected: {
					isDisabled: true
				}
			},
			{
				description: 'send button is disabled when the shared account warning is not confirmed',
				config: {
					isAccountSelected: true,
					isSharedAccountConfirmed: false,
					isOnlyCosignerRemoved: false
				},
				expected: {
					isDisabled: true
				}
			},
			{
				description: 'send button is disabled when no cosigners on the list',
				config: {
					isAccountSelected: true,
					isSharedAccountConfirmed: true,
					isOnlyCosignerRemoved: true
				},
				expected: {
					isDisabled: true
				}
			}
		];

		sendButtonTests.forEach(test => {
			runSendButtonTest(test.description, test.config, test.expected);
		});
	});

	describe('send transaction flow', () => {
		it('shows conversion wording in the confirmation dialog', async () => {
			// Arrange:
			setupMocks();
			const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);
			await selectWalletAccount(screenTester);
			screenTester.pressButton(SCREEN_TEXT.checkboxSharedAccountConfirm);

			// Act:
			screenTester.pressButton(SCREEN_TEXT.buttonSend);
			await screenTester.waitForTimer(); // dialog

			// Assert:
			screenTester.expectText([
				SCREEN_TEXT.textDialogConfirmTitle,
				SCREEN_TEXT.textDialogConfirmText
			]);
		});

		it('sends transaction when send button is pressed and confirmed', async () => {
			// Arrange:
			const { walletControllerMock } = setupMocks();
			const expectedTransactionOptions = {
				multisigAccount: expect.objectContaining({ publicKey: walletAccount.publicKey, address: walletAccount.address }),
				cosignatories: [currentAccount.address],
				minApproval: 1,
				minRemoval: 1
			};
			mockPasscode();
			mockRouter({ goToHome: jest.fn() });
			const screenTester = new ScreenTester(CreateMultisigAccount, routeProps);
			await selectWalletAccount(screenTester);
			screenTester.pressButton(SCREEN_TEXT.checkboxSharedAccountConfirm);

			// Act:
			screenTester.pressButton(SCREEN_TEXT.buttonSend);
			await screenTester.waitForTimer(); // dialog
			screenTester.pressButton(SCREEN_TEXT.buttonConfirm);
			await screenTester.waitForTimer(); // passcode
			await screenTester.waitForTimer(); // sign
			await screenTester.waitForTimer(); // announce

			// Assert:
			expect(walletControllerMock.modules.multisig.createConversionTransaction).toHaveBeenCalledWith(expectedTransactionOptions);
			expect(walletControllerMock.signTransactionBundle).toHaveBeenCalledWith(mockTransactionBundle, walletAccount.publicKey);
			expect(walletControllerMock.announceSignedTransactionBundle).toHaveBeenCalledWith({
				transactions: [{ hash: 'SIGNED_TX_HASH' }]
			});
		});
	});
});
