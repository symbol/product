import { harvestingAccount } from '../../__fixtures__/local/account';
import { transferConfirmedListItem } from '../../__fixtures__/local/transaction-list-confirmed';
import { runTestCases } from '../test-utils/page';
import { createAccountStateChange, createAccountTransaction } from '@/app/utils/transactions';
import { TRANSACTION_TYPE } from '@/variant/transaction/transaction-types';

// Constants

const { senderAddress, recipientAddress } = transferConfirmedListItem;
const otherAddress = harvestingAccount.address;

// Fixtures

const selfTransferListItem = {
	...transferConfirmedListItem,
	recipientAddress: senderAddress
};

const createFirstMosaic = amount => ({
	id: 'first.mosaic',
	name: 'first.mosaic',
	amount
});

const createSecondMosaic = amount => ({
	id: 'second.mosaic',
	name: 'second.mosaic',
	amount
});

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
				description: 'returns the outgoing direction when the account is the sender',
				config: {
					transaction: transferConfirmedListItem,
					address: senderAddress
				},
				expected: {
					direction: 'outgoing',
					accountAddress: recipientAddress
				}
			},
			{
				description: 'returns the incoming direction when the account is the recipient',
				config: {
					transaction: transferConfirmedListItem,
					address: recipientAddress
				},
				expected: {
					direction: 'incoming',
					accountAddress: senderAddress
				}
			},
			{
				description: 'returns the outgoing direction when the account sends to itself',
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
				description: 'returns no direction when the account is not in the transaction',
				config: {
					transaction: transferConfirmedListItem,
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
				description: 'returns a change per mosaic when the transfer has several mosaics',
				config: {
					body: [
						{
							type: TRANSACTION_TYPE.TRANSFER,
							senderAddress,
							recipientAddress,
							mosaics: [createFirstMosaic(10), createSecondMosaic(5)]
						}
					]
				},
				expected: {
					result: [
						{
							address: senderAddress,
							action: ['send', 'send'],
							mosaic: [createFirstMosaic(-10), createSecondMosaic(-5)]
						},
						{
							address: recipientAddress,
							action: ['receive', 'receive'],
							mosaic: [createFirstMosaic(10), createSecondMosaic(5)]
						}
					]
				}
			},
			{
				description: 'returns the rounded sums when the body has several transfers',
				config: {
					body: [
						{
							type: TRANSACTION_TYPE.TRANSFER,
							senderAddress,
							recipientAddress,
							mosaics: [createFirstMosaic(0.1)]
						},
						{
							type: TRANSACTION_TYPE.TRANSFER,
							senderAddress,
							recipientAddress,
							mosaics: [createFirstMosaic(0.2)]
						}
					]
				},
				expected: {
					result: [
						{
							address: senderAddress,
							action: ['send'],
							mosaic: [createFirstMosaic(-0.3)]
						},
						{
							address: recipientAddress,
							action: ['receive'],
							mosaic: [createFirstMosaic(0.3)]
						}
					]
				}
			},
			{
				description: 'returns the none action when a previously sent mosaic is sent back',
				config: {
					body: [
						{
							type: TRANSACTION_TYPE.TRANSFER,
							senderAddress,
							recipientAddress,
							mosaics: [createFirstMosaic(10)]
						},
						{
							type: TRANSACTION_TYPE.TRANSFER,
							senderAddress: recipientAddress,
							recipientAddress: senderAddress,
							mosaics: [createFirstMosaic(10)]
						}
					]
				},
				expected: {
					result: [
						{
							address: senderAddress,
							action: ['none'],
							mosaic: [createFirstMosaic(0)]
						},
						{
							address: recipientAddress,
							action: ['none'],
							mosaic: [createFirstMosaic(0)]
						}
					]
				}
			},
			{
				description: 'returns the account changes when the body has a revocation',
				variants: ['symbol'],
				config: {
					body: [
						{
							type: TRANSACTION_TYPE.MOSAIC_SUPPLY_REVOCATION,
							senderAddress,
							sourceAddress: otherAddress,
							mosaic: createFirstMosaic(10)
						}
					]
				},
				expected: {
					result: [
						{
							address: otherAddress,
							action: ['send'],
							mosaic: [createFirstMosaic(-10)]
						},
						{
							address: senderAddress,
							action: ['receive'],
							mosaic: [createFirstMosaic(10)]
						}
					]
				}
			},
			{
				description: 'returns an empty list when the body moves no mosaics',
				config: {
					body: [
						{
							type: TRANSACTION_TYPE.ACCOUNT_KEY_LINK,
							senderAddress
						}
					]
				},
				expected: { result: [] }
			}
		];

		runTestCases(runCreateAccountStateChangeTest, createAccountStateChangeCases);
	});
});
