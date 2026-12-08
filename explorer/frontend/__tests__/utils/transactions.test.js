import { harvestingAccount } from '../../__fixtures__/local/account';
import { aggregateMosaicSupplyRevocationConfirmedTransaction } from '../../__fixtures__/local/symbol/transaction';
import { transactionListConfirmed } from '../../__fixtures__/local/transaction-list-confirmed';
import { runTestCases } from '../test-utils/page';
import { createAccountStateChange, createAccountTransaction } from '@/app/utils/transactions';
import { TRANSACTION_TYPE } from '@/variant/transaction/transaction-types';

// Constants

const transferListItem = transactionListConfirmed.find(transaction => transaction.type === TRANSACTION_TYPE.TRANSFER);
const { senderAddress, recipientAddress } = transferListItem;
const otherAddress = harvestingAccount.address;
const selfTransferListItem = {
	...transferListItem,
	recipientAddress: senderAddress
};
const firstMosaic = {
	id: 'first.mosaic',
	name: 'first.mosaic',
	amount: 0.1
};
const secondMosaic = {
	id: 'second.mosaic',
	name: 'second.mosaic',
	amount: 5
};
const transferBodyItem = {
	type: TRANSACTION_TYPE.TRANSFER,
	senderAddress,
	recipientAddress,
	mosaics: [firstMosaic, secondMosaic],
	message: null
};
const returnTransferBodyItem = {
	type: TRANSACTION_TYPE.TRANSFER,
	senderAddress: recipientAddress,
	recipientAddress: senderAddress,
	mosaics: [firstMosaic],
	message: null
};
const accountKeyLinkBodyItem = {
	type: TRANSACTION_TYPE.ACCOUNT_KEY_LINK,
	senderAddress
};

// Symbol specific constants

const symbolRevocationBody = aggregateMosaicSupplyRevocationConfirmedTransaction.body;

// Tests

describe('utils/transactions', () => {
	describe('createAccountTransaction', () => {
		const runCreateAccountTransactionTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = createAccountTransaction(config.transaction, config.address);

				// Assert:
				expect(result).toStrictEqual({
					...config.transaction,
					direction: expected.direction,
					accountAddress: expected.accountAddress
				});
			});
		};

		const createAccountTransactionCases = [
			{
				description: 'returns the outgoing direction and the recipient address when the account is the sender',
				config: {
					transaction: transferListItem,
					address: senderAddress
				},
				expected: {
					direction: 'outgoing',
					accountAddress: recipientAddress
				}
			},
			{
				description: 'returns the incoming direction and the sender address when the account is the recipient',
				config: {
					transaction: transferListItem,
					address: recipientAddress
				},
				expected: {
					direction: 'incoming',
					accountAddress: senderAddress
				}
			},
			{
				description: 'returns the outgoing direction and the same address when the account is the sender and the recipient',
				config: {
					transaction: selfTransferListItem,
					address: senderAddress
				},
				expected: {
					direction: 'outgoing',
					accountAddress: senderAddress
				}
			},
			{
				description: 'returns no direction and the sender address when the account is not in the transaction',
				config: {
					transaction: transferListItem,
					address: otherAddress
				},
				expected: {
					direction: null,
					accountAddress: senderAddress
				}
			}
		];

		runTestCases(runCreateAccountTransactionTest, createAccountTransactionCases);
	});

	describe('createAccountStateChange', () => {
		const runCreateAccountStateChangeTest = (description, config, expected) => {
			it(description, () => {
				// Act:
				const result = createAccountStateChange(config.body);

				// Assert:
				expect(result).toStrictEqual(expected.result);
			});
		};

		const createAccountStateChangeCases = [
			{
				description: 'returns the sender and the recipient changes when the body has a transfer',
				config: { body: [transferBodyItem] },
				expected: {
					result: [
						{
							address: senderAddress,
							action: ['send', 'send'],
							mosaic: [
								{
									...firstMosaic,
									amount: -0.1
								},
								{
									...secondMosaic,
									amount: -5
								}
							]
						},
						{
							address: recipientAddress,
							action: ['receive', 'receive'],
							mosaic: [firstMosaic, secondMosaic]
						}
					]
				}
			},
			{
				description: 'returns the summed and rounded changes when the body has several transfers',
				config: {
					body: [
						transferBodyItem,
						transferBodyItem,
						transferBodyItem
					]
				},
				expected: {
					result: [
						{
							address: senderAddress,
							action: ['send', 'send'],
							mosaic: [
								{
									...firstMosaic,
									amount: -0.3
								},
								{
									...secondMosaic,
									amount: -15
								}
							]
						},
						{
							address: recipientAddress,
							action: ['receive', 'receive'],
							mosaic: [
								{
									...firstMosaic,
									amount: 0.3
								},
								{
									...secondMosaic,
									amount: 15
								}
							]
						}
					]
				}
			},
			{
				description: 'returns the none action for a mosaic when the transfers cancel out',
				config: { body: [transferBodyItem, returnTransferBodyItem] },
				expected: {
					result: [
						{
							address: senderAddress,
							action: ['none', 'send'],
							mosaic: [
								{
									...firstMosaic,
									amount: 0
								},
								{
									...secondMosaic,
									amount: -5
								}
							]
						},
						{
							address: recipientAddress,
							action: ['none', 'receive'],
							mosaic: [
								{
									...firstMosaic,
									amount: 0
								},
								secondMosaic
							]
						}
					]
				}
			},
			{
				description: 'returns an empty list when the body moves no mosaics',
				config: { body: [accountKeyLinkBodyItem] },
				expected: { result: [] }
			},
			{
				description: 'returns the source and the sender changes when the body has a mosaic supply revocation',
				variants: ['symbol'],
				config: { body: symbolRevocationBody },
				expected: {
					result: [
						{
							address: 'TAHB5KPLP5BHLKOVOS3TZP44CBHGBQARPCASRFA',
							action: ['send', 'receive'],
							mosaic: [
								{
									id: '7D8C6B32AC25D160',
									name: '7D8C6B32AC25D160',
									amount: -100
								},
								{
									id: '406FE5941F06BCBE',
									name: '406FE5941F06BCBE',
									amount: 1
								}
							]
						},
						{
							address: 'TB4VO2VMNCLN7EJQB26XG55GPDKR27DHWIHD7QY',
							action: ['receive', 'send'],
							mosaic: [
								{
									id: '7D8C6B32AC25D160',
									name: '7D8C6B32AC25D160',
									amount: 100
								},
								{
									id: '406FE5941F06BCBE',
									name: '406FE5941F06BCBE',
									amount: -1
								}
							]
						}
					]
				}
			}
		];

		runTestCases(runCreateAccountStateChangeTest, createAccountStateChangeCases);
	});
});
