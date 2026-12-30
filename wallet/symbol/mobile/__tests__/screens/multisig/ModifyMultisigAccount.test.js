import { ModifyMultisigAccount } from '@/app/screens/multisig/ModifyMultisigAccount';
import { AccountFixtureBuilder } from '__fixtures__/local/AccountFixtureBuilder';
import { AccountInfoFixtureBuilder } from '__fixtures__/local/AccountInfoFixtureBuilder';
import { NetworkPropertiesFixtureBuilder } from '__fixtures__/local/NetworkPropertiesFixtureBuilder';
import { TransactionFeeFixtureBuilder } from '__fixtures__/local/TransactionFeeFixtureBuilder';
import { ScreenTester } from '__tests__/ScreenTester';
import { createAddressBookMock, mockLocalization, mockPasscode, mockRouter, mockWalletController } from '__tests__/mock-helpers';
import { ACTION_TYPE, addCosignatory, applyCounterAction } from '__tests__/screens/multisig/multisig-test-helper';

// Mocks

jest.mock('@react-navigation/native', () => ({
	...jest.requireActual('@react-navigation/native'),
	useIsFocused: () => true
}));

// Constants

const CHAIN_NAME = 'symbol';
const NETWORK_IDENTIFIER = 'testnet';
const TICKER = 'XYM';
const MULTISIG_ACCOUNT_BALANCE = '1500';
const DEFAULT_CURRENT_ACCOUNT_BALANCE = '1000';

// Screen Text

const SCREEN_TEXT = {
	// Screen titles
	textScreenTitle: 'screen_multisig_modify_title_intro',
	textScreenDescription: 'screen_multisig_modify_description_intro',

	// Cosignatory section
	textCosignatoryTitle: 'screen_multisig_title_cosignatory',
	textCosignatoryDescription: 'screen_multisig_modify_description_cosignatory',
	textCosignatoryWarning: 'screen_multisig_alert_currentAccountWarning_description',

	// Cosignatory input errors
	textErrorCosignatoryDuplicate: 'screen_multisig_validationError_cosignatoryDuplicate',

	// Approvals section
	textApprovalsTitle: 'screen_multisig_title_approvals',
	textApprovalsDescription: 'screen_multisig_description_approvals screen_multisig_description_minRemoval',
	textMinApprovals: 'fieldTitle_minApprovals',
	textMinRemovals: 'fieldTitle_minRemovals',
	textMinApprovalWarning: 'screen_multisig_alert_minApprovalWarning_description',

	// Fee alerts
	textAlertMultisigInsufficientBalance: 'component_feeSelector_alert_insufficientBalance_description '
		+ 'component_feeSelector_alert_multisigHashLock_description',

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
	textDialogConfirmTitle: 'screen_multisig_modify_dialog_confirm_title',
	textDialogConfirmText: 'screen_multisig_modify_dialog_confirm_description',

	// Default name
	textDefaultAccountName: 'screen_multisig_title_defaultAccountName'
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

const cosignerAccount4 = AccountFixtureBuilder
	.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 4)
	.setName('Cosigner 4')
	.build();

const walletAccounts = [currentAccount, cosignerAccount1, cosignerAccount2, cosignerAccount3, cosignerAccount4];

// Multisig Account Address

const MULTISIG_ACCOUNT_ADDRESS = 'TMULTISIG-ACCO-UNTA-DDRE-SSFI-XTURE-XXX';

// Multisig Account Info Fixtures

const multisigAccountInfo = AccountInfoFixtureBuilder
	.createEmpty(CHAIN_NAME, NETWORK_IDENTIFIER)
	.override({
		address: MULTISIG_ACCOUNT_ADDRESS,
		publicKey: 'MULTISIG_ACCOUNT_PUBLIC_KEY_1234567890ABCDEF1234567890ABCDEF',
		cosignatories: [currentAccount.address, cosignerAccount1.address, cosignerAccount2.address]
	})
	.setBalance(MULTISIG_ACCOUNT_BALANCE)
	.setMinApproval(2)
	.setMinRemoval(2)
	.build();

const singleCosignerMultisigAccountInfo = AccountInfoFixtureBuilder
	.createEmpty(CHAIN_NAME, NETWORK_IDENTIFIER)
	.override({
		address: MULTISIG_ACCOUNT_ADDRESS,
		publicKey: 'MULTISIG_ACCOUNT_PUBLIC_KEY_1234567890ABCDEF1234567890ABCDEF',
		cosignatories: [currentAccount.address]
	})
	.setBalance(MULTISIG_ACCOUNT_BALANCE)
	.setMinApproval(1)
	.setMinRemoval(1)
	.build();

// Network Properties Fixtures

const networkProperties = NetworkPropertiesFixtureBuilder
	.createWithType(CHAIN_NAME, NETWORK_IDENTIFIER)
	.build();

// Transaction Fee Fixtures

const transactionFees = [
	TransactionFeeFixtureBuilder
		.createWithAmounts('0.1', '0.2', '0.3', CHAIN_NAME, NETWORK_IDENTIFIER)
		.build()
];

// Mock Transaction Bundle

const mockDeltas = {
	minApprovalDelta: 1,
	minRemovalDelta: -1,
	addressAdditions: [cosignerAccount3.address],
	addressDeletions: []
};

const mockInnerTransaction = {
	type: 'multisigAccountModification',
	signerAddress: multisigAccountInfo.address,
	...mockDeltas
};

const mockAggregateTransaction = {
	type: 'aggregateBonded',
	signerAddress: currentAccount.address,
	innerTransactions: [mockInnerTransaction],
	fee: { token: { amount: '0.1' } }
};

const mockTransactionBundle = {
	transactions: [mockAggregateTransaction],
	applyFeeTier: jest.fn()
};

// Route Props Factory

const createRouteProps = (accountAddress, preloadedData = null) => ({
	route: {
		params: {
			chainName: CHAIN_NAME,
			accountAddress,
			preloadedData
		}
	}
});

// Multisig Module Mock Factory

const createMultisigModuleMock = (accountInfo = multisigAccountInfo) => ({
	fetchAccountInfo: jest.fn(async address => (address === accountInfo.address
		? accountInfo
		: { address, isMultisig: false })),
	calculateDeltas: jest.fn().mockReturnValue(mockDeltas),
	createModificationTransaction: jest.fn().mockReturnValue(mockTransactionBundle)
});

// Transfer Module Mock Factory

const createTransferModuleMock = () => ({
	calculateTransactionFees: jest.fn().mockResolvedValue(transactionFees)
});

// Setup

const setupMocks = (config = {}) => {
	const {
		multisigAccountInfoOverride = multisigAccountInfo,
		currentAccountBalance = DEFAULT_CURRENT_ACCOUNT_BALANCE
	} = config;

	mockLocalization();

	const currentAccountInfo = AccountInfoFixtureBuilder
		.createWithAccount(CHAIN_NAME, NETWORK_IDENTIFIER, 0)
		.setBalance(currentAccountBalance)
		.build();
	const multisigModuleMock = createMultisigModuleMock(multisigAccountInfoOverride);

	const walletControllerMock = mockWalletController({
		chainName: CHAIN_NAME,
		networkIdentifier: NETWORK_IDENTIFIER,
		networkProperties,
		ticker: TICKER,
		currentAccount,
		currentAccountInfo,
		accounts: {
			[NETWORK_IDENTIFIER]: walletAccounts
		},
		signTransactionBundle: jest.fn().mockResolvedValue({
			transactions: [{ hash: 'SIGNED_TX_HASH' }]
		}),
		announceSignedTransactionBundle: jest.fn().mockResolvedValue({}),
		modules: {
			addressBook: createAddressBookMock(),
			multisig: multisigModuleMock,
			transfer: createTransferModuleMock()
		}
	});

	return { walletControllerMock, multisigModuleMock };
};

describe('screens/multisig/ModifyMultisigAccount', () => {
	beforeEach(() => {
		jest.useFakeTimers();
		jest.clearAllMocks();
	});

	afterEach(() => {
		jest.clearAllTimers();
		jest.useRealTimers();
	});

	describe('render', () => {
		it('renders screen text with titles, descriptions and send button', async () => {
			// Arrange:
			setupMocks();
			const props = createRouteProps(multisigAccountInfo.address);
			const expectedTexts = [
				SCREEN_TEXT.textScreenTitle,
				SCREEN_TEXT.textScreenDescription,
				SCREEN_TEXT.textCosignatoryTitle,
				SCREEN_TEXT.textCosignatoryDescription,
				SCREEN_TEXT.textApprovalsTitle,
				SCREEN_TEXT.textApprovalsDescription,
				SCREEN_TEXT.textMinApprovals,
				SCREEN_TEXT.textMinRemovals,
				SCREEN_TEXT.buttonSend
			];

			// Act:
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer(); // fetch account info

			// Assert:
			screenTester.expectText(expectedTexts);
		});
	});

	describe('multisig account info', () => {
		it('renders account from route params with address and balance', async () => {
			// Arrange:
			setupMocks();
			const props = createRouteProps(multisigAccountInfo.address);

			// Act:
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer(); // fetch account info

			// Assert:
			screenTester.expectText([
				multisigAccountInfo.address,
				MULTISIG_ACCOUNT_BALANCE
			]);
		});

		it('uses preloaded data when provided in route params', async () => {
			// Arrange:
			setupMocks();
			const props = createRouteProps(multisigAccountInfo.address, multisigAccountInfo);

			// Act:
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);

			// Assert:
			screenTester.expectText([
				multisigAccountInfo.address,
				MULTISIG_ACCOUNT_BALANCE
			]);
		});
	});

	describe('account info fetching', () => {
		it('fetches account info by address on mount', async () => {
			// Arrange:
			const { multisigModuleMock } = setupMocks();
			const props = createRouteProps(multisigAccountInfo.address);

			// Act:
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer();

			// Assert:
			expect(multisigModuleMock.fetchAccountInfo).toHaveBeenCalledWith(multisigAccountInfo.address);
			expect(multisigModuleMock.fetchAccountInfo).toHaveBeenCalledTimes(1);
		});
	});

	describe('cosignatory section', () => {
		it('renders cosigner list from account info', async () => {
			// Arrange:
			setupMocks();
			const props = createRouteProps(multisigAccountInfo.address);

			// Act:
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer(); // fetch account info

			// Assert:
			// Account info has cosignatories: [currentAccount, cosigner1, cosigner2]
			screenTester.expectText([
				currentAccount.address,
				cosignerAccount1.address,
				cosignerAccount2.address
			]);
		});

		describe('modifying cosignatory list', () => {
			const runCosignatoryModificationTest = (description, config, expected) => {
				it(description, async () => {
					// Arrange:
					setupMocks();
					const props = createRouteProps(multisigAccountInfo.address);
					const screenTester = new ScreenTester(ModifyMultisigAccount, props);
					await screenTester.waitForTimer(); // fetch account info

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
							{ type: ACTION_TYPE.ADD_COSIGNATORY, address: cosignerAccount3.address }
						]
					},
					expected: {
						visibleAddresses: [
							currentAccount.address,
							cosignerAccount1.address,
							cosignerAccount2.address,
							cosignerAccount3.address
						],
						warningVisible: false
					}
				},
				{
					description: 'removes cosigner when pressing delete button',
					config: {
						actions: [
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 2 } // remove cosignerAccount2
						]
					},
					expected: {
						visibleAddresses: [currentAccount.address, cosignerAccount1.address],
						notVisibleAddresses: [cosignerAccount2.address],
						warningVisible: false
					}
				},
				{
					description: 'shows warning when current account is removed from list',
					config: {
						actions: [
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 0 } // remove current account
						]
					},
					expected: {
						visibleAddresses: [cosignerAccount1.address, cosignerAccount2.address],
						notVisibleAddresses: [currentAccount.address],
						warningVisible: true
					}
				},
				{
					description: 'locks the other existing cosigners after one of them is removed',
					config: {
						actions: [
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 1 }, // remove cosignerAccount1
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 1 } // try to remove cosignerAccount2
						]
					},
					expected: {
						visibleAddresses: [currentAccount.address, cosignerAccount2.address],
						notVisibleAddresses: [cosignerAccount1.address],
						warningVisible: false
					}
				},
				{
					description: 'keeps a new cosigner removable after an existing one is removed',
					config: {
						actions: [
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 1 }, // remove cosignerAccount1
							{ type: ACTION_TYPE.ADD_COSIGNATORY, address: cosignerAccount3.address },
							{ type: ACTION_TYPE.REMOVE_COSIGNATORY, index: 2 } // remove cosignerAccount3
						]
					},
					expected: {
						visibleAddresses: [currentAccount.address, cosignerAccount2.address],
						notVisibleAddresses: [cosignerAccount1.address, cosignerAccount3.address],
						warningVisible: false
					}
				}
			];

			cosignatoryModificationTests.forEach(test => {
				runCosignatoryModificationTest(test.description, test.config, test.expected);
			});
		});
	});

	describe('cosignatory validation', () => {
		it('renders the duplicate error when the account is already in the list', async () => {
			// Arrange:
			setupMocks();
			const props = createRouteProps(multisigAccountInfo.address);
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer(); // fetch account info

			// Act:
			await addCosignatory(screenTester, SCREEN_TEXT, cosignerAccount1.address);

			// Assert:
			screenTester.expectText([
				SCREEN_TEXT.textErrorCosignatoryDuplicate,
				SCREEN_TEXT.textDialogAddCosignatoryTitle
			]);
		});
	});

	describe('minimum approval alert', () => {
		const runMinApprovalAlertTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks();
				const props = createRouteProps(multisigAccountInfo.address);
				const screenTester = new ScreenTester(ModifyMultisigAccount, props);
				await screenTester.waitForTimer(); // fetch account info

				// Act:
				for (const action of config.actions)
					applyCounterAction(screenTester, SCREEN_TEXT, action);

				// Assert:
				if (expected.isAlertVisible)
					screenTester.expectText([SCREEN_TEXT.textMinApprovalWarning]);
				else
					screenTester.notExpectText([SCREEN_TEXT.textMinApprovalWarning]);
			});
		};

		const minApprovalAlertTests = [
			{
				description: 'shows the minimum approval alert when two of three cosigners can approve',
				config: {
					actions: []
				},
				expected: {
					isAlertVisible: true
				}
			},
			{
				description: 'hides the minimum approval alert when all three cosigners must approve',
				config: {
					actions: [{ type: ACTION_TYPE.INCREMENT_APPROVAL }]
				},
				expected: {
					isAlertVisible: false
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
				const props = createRouteProps(multisigAccountInfo.address);
				const screenTester = new ScreenTester(ModifyMultisigAccount, props);
				await screenTester.waitForTimer(); // fetch account info

				// Add cosigners if needed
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
				description: 'shows initial approval and removal values from account info (2 of 3)',
				config: {
					cosignersToAdd: [],
					actions: []
				},
				expected: {
					approvalsText: '2 of 3',
					removalsText: '2 of 3'
				}
			},
			{
				description: 'increments approval when pressing plus for approvals',
				config: {
					cosignersToAdd: [cosignerAccount3.address],
					actions: [
						{ type: ACTION_TYPE.INCREMENT_APPROVAL }
					]
				},
				expected: {
					approvalsText: '3 of 4',
					removalsText: '2 of 4'
				}
			},
			{
				description: 'increments removal when pressing plus for removals',
				config: {
					cosignersToAdd: [cosignerAccount3.address],
					actions: [
						{ type: ACTION_TYPE.INCREMENT_REMOVAL }
					]
				},
				expected: {
					approvalsText: '2 of 4',
					removalsText: '3 of 4'
				}
			},
			{
				description: 'decrements approval when pressing minus for approvals',
				config: {
					cosignersToAdd: [],
					actions: [
						{ type: ACTION_TYPE.DECREMENT_APPROVAL }
					]
				},
				expected: {
					approvalsText: '1 of 3',
					removalsText: '2 of 3'
				}
			},
			{
				description: 'decrements removal when pressing minus for removals',
				config: {
					cosignersToAdd: [],
					actions: [
						{ type: ACTION_TYPE.DECREMENT_REMOVAL }
					]
				},
				expected: {
					approvalsText: '2 of 3',
					removalsText: '1 of 3'
				}
			}
		];

		approvalsTests.forEach(test => {
			runApprovalsTest(test.description, test.config, test.expected);
		});
	});

	describe('fee alert', () => {
		it('shows the insufficient balance alert when sender is multisig account and not enough balance', async () => {
			// Arrange:
			setupMocks({ currentAccountBalance: '0.19' });
			const props = createRouteProps(multisigAccountInfo.address);

			// Act:
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer(); // fetch account info
			await screenTester.waitForTimer(); // fee calculation

			// Assert:
			screenTester.expectText([SCREEN_TEXT.textAlertMultisigInsufficientBalance]);
			screenTester.expectButtonDisabled(SCREEN_TEXT.buttonSend);
		});
	});

	describe('send button availability', () => {
		const runSendButtonTest = (description, config, expected) => {
			it(description, async () => {
				// Arrange:
				setupMocks({ multisigAccountInfoOverride: config.accountInfo });
				const props = createRouteProps(config.accountInfo.address);
				const screenTester = new ScreenTester(ModifyMultisigAccount, props);
				await screenTester.waitForTimer(); // fetch account info
				await screenTester.waitForTimer(); // fee calculation

				// Act:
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
				description: 'send button is enabled when cosigners are present',
				config: {
					accountInfo: multisigAccountInfo,
					isOnlyCosignerRemoved: false
				},
				expected: {
					isDisabled: false
				}
			},
			{
				description: 'send button is disabled when no cosigners on the list',
				config: {
					accountInfo: singleCosignerMultisigAccountInfo,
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
		it('shows modification wording in the confirmation dialog', async () => {
			// Arrange:
			setupMocks();
			const props = createRouteProps(multisigAccountInfo.address);
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer(); // fetch account info
			await screenTester.waitForTimer(); // fee calculation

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
			const { walletControllerMock, multisigModuleMock } = setupMocks();
			const expectedDeltaOptions = {
				multisigAccountInfo,
				updatedValues: {
					cosignatories: [...multisigAccountInfo.cosignatories, cosignerAccount3.address],
					minApproval: 3,
					minRemoval: 1
				}
			};
			const expectedTransactionOptions = { ...mockDeltas, multisigAccount: multisigAccountInfo };
			mockPasscode();
			mockRouter({ goToHome: jest.fn() });
			const props = createRouteProps(multisigAccountInfo.address);
			const screenTester = new ScreenTester(ModifyMultisigAccount, props);
			await screenTester.waitForTimer(); // fetch account info
			await addCosignatory(screenTester, SCREEN_TEXT, cosignerAccount3.address);
			applyCounterAction(screenTester, SCREEN_TEXT, { type: ACTION_TYPE.INCREMENT_APPROVAL });
			applyCounterAction(screenTester, SCREEN_TEXT, { type: ACTION_TYPE.DECREMENT_REMOVAL });
			await screenTester.waitForTimer(); // fee calculation

			// Act:
			screenTester.pressButton(SCREEN_TEXT.buttonSend);
			await screenTester.waitForTimer(); // dialog
			screenTester.pressButton(SCREEN_TEXT.buttonConfirm);
			await screenTester.waitForTimer(); // passcode
			await screenTester.waitForTimer(); // sign
			await screenTester.waitForTimer(); // announce

			// Assert:
			expect(multisigModuleMock.calculateDeltas).toHaveBeenLastCalledWith(expectedDeltaOptions);
			expect(multisigModuleMock.createModificationTransaction).toHaveBeenLastCalledWith(expectedTransactionOptions);
			expect(walletControllerMock.signTransactionBundle).toHaveBeenCalledWith(mockTransactionBundle, undefined);
			expect(walletControllerMock.announceSignedTransactionBundle).toHaveBeenCalledWith({
				transactions: [{ hash: 'SIGNED_TX_HASH' }]
			});
		});
	});
});
