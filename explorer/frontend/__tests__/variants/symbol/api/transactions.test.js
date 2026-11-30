import {
	accountAddressRestrictionConfirmedTransactionResponse,
	accountKeyLinkConfirmedTransactionResponse,
	accountMetadataConfirmedTransactionResponse,
	accountMosaicRestrictionConfirmedTransactionResponse,
	accountOperationRestrictionConfirmedTransactionResponse,
	addressAliasConfirmedTransactionResponse,
	aggregateBondedConfirmedTransactionResponse,
	aggregateCompleteConfirmedTransactionResponse,
	childNamespaceRegistrationConfirmedTransactionResponse,
	hashLockConfirmedTransactionResponse,
	mosaicAddressRestrictionConfirmedTransactionResponse,
	mosaicAliasConfirmedTransactionResponse,
	mosaicDefinitionConfirmedTransactionResponse,
	mosaicGlobalRestrictionConfirmedTransactionResponse,
	mosaicMetadataConfirmedTransactionResponse,
	mosaicSupplyChangeConfirmedTransactionResponse,
	mosaicSupplyRevocationConfirmedTransactionResponse,
	multisigAccountModificationConfirmedTransactionResponse,
	namespaceMetadataConfirmedTransactionResponse,
	namespaceRegistrationConfirmedTransactionResponse,
	nodeKeyLinkConfirmedTransactionResponse,
	secretLockConfirmedTransactionResponse,
	secretProofConfirmedTransactionResponse,
	transferConfirmedTransactionResponse,
	votingKeyLinkConfirmedTransactionResponse,
	vrfKeyLinkConfirmedTransactionResponse
} from '../../../../__fixtures__/api/symbol/transaction-list-confirmed';
import {
	aggregateBondedUnconfirmedTransactionResponse,
	transferUnconfirmedTransactionResponse
} from '../../../../__fixtures__/api/symbol/transaction-list-unconfirmed';
import { runApiRequestTests, runApiResultTests } from '../../../test-utils/api';
import config from '@/app/config';
import { MESSAGE_TYPE, TRANSACTION_DIRECTION, TRANSACTION_GROUP } from '@/app/constants';
import * as serverUtils from '@/app/utils/server';
import { fetchTransactionPage } from '@/app/variants/symbol/api/transactions';

// Mocks

jest.mock('@/app/utils/server', () => {
	return {
		__esModule: true,
		...jest.requireActual('@/app/utils/server')
	};
});

// Constants

const baseTransactionURL = 'https://explorer.backend/transactions';
const unconfirmedTransactionsURL = `${baseTransactionURL}/unconfirmed`;
const confirmedTransactionsURL = `${baseTransactionURL}?limit=10&offset=0`;
const nativeMosaicId = '72C0212E67A08BCE';
const pendingTransfer = transferUnconfirmedTransactionResponse;
const pendingParams = { group: TRANSACTION_GROUP.UNCONFIRMED };
const senderAddress = pendingTransfer.fromAddress;
const recipientAddress = pendingTransfer.toAddress;
const nativeMosaic = { id: nativeMosaicId, name: nativeMosaicId, amount: 123 };
const transferUnconfirmedTransaction = {
	type: 'TRANSFER',
	group: TRANSACTION_GROUP.UNCONFIRMED,
	hash: pendingTransfer.transactionHash,
	signer: senderAddress,
	sender: senderAddress,
	recipient: recipientAddress,
	account: senderAddress,
	direction: null,
	timestamp: null,
	deadline: pendingTransfer.deadline,
	height: null,
	signature: pendingTransfer.signature,
	fee: null,
	amount: 123,
	value: [nativeMosaic],
	body: [
		{
			type: 'TRANSFER',
			sender: senderAddress,
			recipient: recipientAddress,
			mosaics: [nativeMosaic],
			message: { type: MESSAGE_TYPE.PLAIN, text: 'Hello' }
		}
	],
	size: pendingTransfer.size,
	version: pendingTransfer.version
};
const aggregateTransferBody = {
	type: 'TRANSFER',
	sender: senderAddress,
	recipient: recipientAddress,
	mosaics: [{ id: nativeMosaicId, name: nativeMosaicId, amount: 5 }],
	message: null
};

const confirmedSenderAddress = 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI';
const confirmedRecipientAddress = 'TBJU67Q5BITMUTRRN6IB4I7FLSDQDWZA34I2PMQ';
const customMosaicId = '1234567890ABCDEF';
const namespaceId = 'D748B092093AA7A1';
const linkedPublicKey = '01'.repeat(32);
const metadataKey = 'AB79F8932C207FF0';
const metadataValue = '6D65746164617461';
const confirmedNativeMosaic = { id: nativeMosaicId, name: 'symbol.xym', amount: 12.345678 };
const confirmedCustomMosaic = { id: customMosaicId, name: 'alpha', amount: 123.45 };
const confirmedTransferMosaics = [confirmedNativeMosaic, confirmedCustomMosaic];
const confirmedTransferBody = {
	type: 'TRANSFER',
	sender: confirmedSenderAddress,
	recipient: confirmedRecipientAddress,
	mosaics: confirmedTransferMosaics,
	message: { type: MESSAGE_TYPE.PLAIN, text: 'Hello' }
};

// Tests

describe('variants/symbol/api/transactions', () => {
	beforeEach(() => {
		jest.replaceProperty(config, 'PUBLIC_NATIVE_MOSAIC_ID', nativeMosaicId);
	});

	describe('fetchTransactionPage', () => {
		describe('request', () => {
			const requestCases = [
				{
					description: 'requests the first confirmed page by default',
					config: {},
					expected: { url: confirmedTransactionsURL }
				},
				{
					description: 'requests the given confirmed page without the group parameter',
					config: {
						params: {
							group: TRANSACTION_GROUP.CONFIRMED,
							pageNumber: 3,
							pageSize: 5
						}
					},
					expected: { url: `${baseTransactionURL}?limit=5&offset=10` }
				},
				{
					description: 'requests sender and recipient addresses when "from" and "to" are provided',
					config: {
						params: {
							from: senderAddress,
							to: recipientAddress
						}
					},
					expected: { url: `${confirmedTransactionsURL}&senderAddress=${senderAddress}&recipientAddress=${recipientAddress}` }
				},
				{
					description: 'requests transaction types when "types" is provided',
					config: {
						params: { types: ['TRANSFER', 'AGGREGATE_COMPLETE'] }
					},
					expected: { url: `${confirmedTransactionsURL}&transactionTypes=TRANSFER%2CAGGREGATE_COMPLETE` }
				},
				{
					description: 'requests confirmed transactions with height and mosaic filters',
					config: {
						params: {
							height: 1,
							mosaic: nativeMosaicId
						}
					},
					expected: { url: `${confirmedTransactionsURL}&height=1&mosaic=${nativeMosaicId}` }
				},
				{
					description: 'requests the address as is when "address" is provided',
					config: {
						params: { address: senderAddress }
					},
					expected: { url: `${confirmedTransactionsURL}&address=${senderAddress}` }
				},
				{
					description: 'requests confirmed transactions without empty "from", "to" and "types" parameters',
					config: {
						params: {
							from: '',
							to: '',
							types: ''
						}
					},
					expected: { url: confirmedTransactionsURL }
				},
				{
					description: 'uses "address" as the recipient when "from" is provided',
					config: {
						params: {
							address: recipientAddress,
							from: senderAddress
						}
					},
					expected: { url: `${confirmedTransactionsURL}&senderAddress=${senderAddress}&recipientAddress=${recipientAddress}` }
				},
				{
					description: 'uses "address" as the sender when "to" is provided',
					config: {
						params: {
							address: senderAddress,
							to: recipientAddress
						}
					},
					expected: { url: `${confirmedTransactionsURL}&senderAddress=${senderAddress}&recipientAddress=${recipientAddress}` }
				},
				{
					description: 'requests the unconfirmed endpoint when the unconfirmed "group" is provided',
					config: {
						params: { group: TRANSACTION_GROUP.UNCONFIRMED }
					},
					expected: { url: unconfirmedTransactionsURL }
				}
			];

			runApiRequestTests({
				functionToTest: fetchTransactionPage,
				response: [],
				cases: requestCases
			});
		});

		describe('result', () => {
			const confirmedTransactionResultCases = [
				{
					description: 'returns an empty confirmed page with the requested page number',
					config: {
						params: { pageNumber: 2 },
						response: []
					},
					expected: { result: { data: [], pageNumber: 2 } }
				},
				{
					description: 'maps confirmed transfer amounts, aliases and confirmation metadata',
					config: { response: [transferConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									group: TRANSACTION_GROUP.CONFIRMED,
									hash: 'AB'.repeat(32),
									amount: 12.345678,
									fee: 0.000001,
									height: 1,
									timestamp: '2026-01-01 00:00:00',
									value: confirmedTransferMosaics,
									body: [
										confirmedTransferBody
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps confirmed aggregate children into the parent without exposing embedded rows',
					config: { response: [aggregateCompleteConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'AGGREGATE_COMPLETE',
									amount: 12.345678,
									value: confirmedTransferMosaics,
									body: [
										confirmedTransferBody
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'prioritizes the selected mosaic and maps outgoing account direction',
					config: {
						params: {
							address: confirmedSenderAddress,
							mosaic: customMosaicId
						},
						response: [transferConfirmedTransactionResponse]
					},
					expected: {
						result: {
							data: [
								expect.objectContaining({
									direction: TRANSACTION_DIRECTION.OUTGOING,
									account: confirmedRecipientAddress,
									value: [
										confirmedCustomMosaic,
										confirmedNativeMosaic
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps incoming account direction',
					config: {
						params: { address: confirmedRecipientAddress },
						response: [transferConfirmedTransactionResponse]
					},
					expected: {
						result: {
							data: [
								expect.objectContaining({
									direction: TRANSACTION_DIRECTION.INCOMING,
									account: confirmedSenderAddress
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed account address restriction transaction',
					config: { response: [accountAddressRestrictionConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'ACCOUNT_ADDRESS_RESTRICTION',
									amount: 0,
									value: [],
									body: [
										{
											restrictionFlags: 32769,
											restrictionAdditions: [confirmedRecipientAddress],
											restrictionDeletions: [],
											type: 'ACCOUNT_ADDRESS_RESTRICTION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed account key link transaction',
					config: { response: [accountKeyLinkConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'ACCOUNT_KEY_LINK',
									body: [
										{
											linkAction: 1,
											linkedPublicKey: linkedPublicKey,
											type: 'ACCOUNT_KEY_LINK',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed account metadata transaction',
					config: { response: [accountMetadataConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'ACCOUNT_METADATA',
									body: [
										{
											targetAddress: confirmedRecipientAddress,
											scopedMetadataKey: metadataKey,
											value: metadataValue,
											valueSizeDelta: 8,
											valueSize: 8,
											type: 'ACCOUNT_METADATA',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed account mosaic restriction transaction',
					config: { response: [accountMosaicRestrictionConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'ACCOUNT_MOSAIC_RESTRICTION',
									body: [
										{
											restrictionFlags: 32770,
											restrictionAdditions: [customMosaicId],
											restrictionDeletions: [],
											type: 'ACCOUNT_MOSAIC_RESTRICTION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed account operation restriction transaction',
					config: { response: [accountOperationRestrictionConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'ACCOUNT_OPERATION_RESTRICTION',
									body: [
										{
											restrictionFlags: 49156,
											restrictionAdditions: [16724],
											restrictionDeletions: [],
											type: 'ACCOUNT_OPERATION_RESTRICTION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed address alias transaction',
					config: { response: [addressAliasConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'ADDRESS_ALIAS',
									body: [
										{
											namespaceId: namespaceId,
											aliasAction: 1,
											address: confirmedRecipientAddress,
											type: 'ADDRESS_ALIAS',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed aggregate bonded transaction',
					config: { response: [aggregateBondedConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'AGGREGATE_BONDED',
									amount: 12.345678,
									value: confirmedTransferMosaics,
									body: [
										confirmedTransferBody
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed child namespace registration transaction',
					config: { response: [childNamespaceRegistrationConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'NAMESPACE_REGISTRATION',
									body: [
										{
											id: '9B26A9460345E820',
											name: 'beta',
											registrationType: 1,
											parentId: namespaceId,
											type: 'NAMESPACE_REGISTRATION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed hash lock transaction',
					config: { response: [hashLockConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'HASH_LOCK',
									body: [
										{
											duration: '5760',
											hash: 'AA'.repeat(32),
											mosaicId: nativeMosaicId,
											amount: '12345678',
											type: 'HASH_LOCK',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed mosaic address restriction transaction',
					config: { response: [mosaicAddressRestrictionConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MOSAIC_ADDRESS_RESTRICTION',
									body: [
										{
											mosaicId: customMosaicId,
											restrictionKey: '00000000000056CE',
											targetAddress: confirmedRecipientAddress,
											previousRestrictionValue: '30',
											newRestrictionValue: '40',
											type: 'MOSAIC_ADDRESS_RESTRICTION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed mosaic alias transaction',
					config: { response: [mosaicAliasConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MOSAIC_ALIAS',
									body: [
										{
											namespaceId: namespaceId,
											aliasAction: 1,
											mosaicId: customMosaicId,
											type: 'MOSAIC_ALIAS',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed mosaic definition transaction',
					config: { response: [mosaicDefinitionConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MOSAIC_DEFINITION',
									body: [
										{
											id: customMosaicId,
											divisibility: 2,
											duration: '100',
											nonce: 123,
											flags: 15,
											type: 'MOSAIC_DEFINITION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed mosaic global restriction transaction',
					config: { response: [mosaicGlobalRestrictionConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MOSAIC_GLOBAL_RESTRICTION',
									body: [
										{
											mosaicId: customMosaicId,
											referenceMosaicId: '0000000000000000',
											restrictionKey: '00000000000056CE',
											previousRestrictionType: 0,
											previousRestrictionValue: '0',
											newRestrictionType: 6,
											newRestrictionValue: '20',
											type: 'MOSAIC_GLOBAL_RESTRICTION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed mosaic metadata transaction',
					config: { response: [mosaicMetadataConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MOSAIC_METADATA',
									body: [
										{
											targetAddress: confirmedRecipientAddress,
											scopedMetadataKey: metadataKey,
											value: metadataValue,
											valueSizeDelta: 8,
											valueSize: 8,
											targetMosaicId: customMosaicId,
											type: 'MOSAIC_METADATA',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed mosaic supply change transaction',
					config: { response: [mosaicSupplyChangeConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MOSAIC_SUPPLY_CHANGE',
									body: [
										{
											mosaicId: customMosaicId,
											action: 1,
											delta: '100000',
											type: 'MOSAIC_SUPPLY_CHANGE',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed mosaic supply revocation transaction',
					config: { response: [mosaicSupplyRevocationConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MOSAIC_SUPPLY_REVOCATION',
									body: [
										{
											sourceAddress: confirmedRecipientAddress,
											mosaicId: customMosaicId,
											amount: '12345',
											type: 'MOSAIC_SUPPLY_REVOCATION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed multisig account modification transaction',
					config: { response: [multisigAccountModificationConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'MULTISIG_ACCOUNT_MODIFICATION',
									body: [
										{
											minApprovalDelta: 1,
											minRemovalDelta: 1,
											addressAdditions: [confirmedRecipientAddress],
											addressDeletions: [],
											type: 'MULTISIG_ACCOUNT_MODIFICATION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed namespace metadata transaction',
					config: { response: [namespaceMetadataConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'NAMESPACE_METADATA',
									body: [
										{
											targetAddress: confirmedRecipientAddress,
											scopedMetadataKey: metadataKey,
											value: metadataValue,
											valueSizeDelta: 8,
											valueSize: 8,
											targetNamespaceId: namespaceId,
											type: 'NAMESPACE_METADATA',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed root namespace registration transaction',
					config: { response: [namespaceRegistrationConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'NAMESPACE_REGISTRATION',
									body: [
										{
											id: namespaceId,
											name: 'alpha',
											registrationType: 0,
											duration: '86400',
											type: 'NAMESPACE_REGISTRATION',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed node key link transaction',
					config: { response: [nodeKeyLinkConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'NODE_KEY_LINK',
									body: [
										{
											linkAction: 1,
											linkedPublicKey: linkedPublicKey,
											type: 'NODE_KEY_LINK',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed secret lock transaction',
					config: { response: [secretLockConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'SECRET_LOCK',
									body: [
										{
											duration: '100',
											secret: '02'.repeat(32),
											hashAlgorithm: 0,
											mosaicId: nativeMosaicId,
											amount: '12345678',
											type: 'SECRET_LOCK',
											sender: confirmedSenderAddress,
											recipient: confirmedRecipientAddress
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed secret proof transaction',
					config: { response: [secretProofConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'SECRET_PROOF',
									body: [
										{
											secret: '02'.repeat(32),
											proof: 'ABCD',
											hashAlgorithm: 0,
											type: 'SECRET_PROOF',
											sender: confirmedSenderAddress,
											recipient: confirmedRecipientAddress
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed voting key link transaction',
					config: { response: [votingKeyLinkConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'VOTING_KEY_LINK',
									body: [
										{
											linkAction: 1,
											linkedPublicKey: linkedPublicKey,
											startEpoch: 100,
											endEpoch: 150,
											type: 'VOTING_KEY_LINK',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				},
				{
					description: 'maps a confirmed vrf key link transaction',
					config: { response: [vrfKeyLinkConfirmedTransactionResponse] },
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'VRF_KEY_LINK',
									body: [
										{
											linkAction: 1,
											linkedPublicKey: linkedPublicKey,
											type: 'VRF_KEY_LINK',
											sender: confirmedSenderAddress,
											recipient: null
										}
									]
								})
							],
							pageNumber: 1
						}
					}
				}
			];

			const unconfirmedTransactionResultCases = [
				{
					description: 'maps an unconfirmed transfer to the shared transaction shape',
					config: { params: pendingParams, response: [pendingTransfer] },
					expected: { result: { data: [transferUnconfirmedTransaction], pageNumber: 1 } }
				},
				{
					description: 'sums unconfirmed aggregate bonded transfers and preserves their value and body order',
					config: {
						params: pendingParams,
						response: [
							{
								...aggregateBondedUnconfirmedTransactionResponse,
								embeddedTransactions: [
									aggregateBondedUnconfirmedTransactionResponse.embeddedTransactions[0],
									{
										...aggregateBondedUnconfirmedTransactionResponse.embeddedTransactions[0],
										value: pendingTransfer.value
									}
								]
							}
						]
					},
					expected: {
						result: {
							data: [
								expect.objectContaining({
									type: 'AGGREGATE_BONDED',
									group: TRANSACTION_GROUP.UNCONFIRMED,
									amount: 128,
									value: [...aggregateTransferBody.mosaics, nativeMosaic],
									body: [aggregateTransferBody, transferUnconfirmedTransaction.body[0]]
								})
							],
							pageNumber: 1
						}
					}
				}
			];

			runApiResultTests({ functionToTest: fetchTransactionPage, cases: confirmedTransactionResultCases });
			runApiResultTests({ functionToTest: fetchTransactionPage, cases: unconfirmedTransactionResultCases });
		});

		describe('error', () => {
			const runErrorTest = async params => {
				// Arrange:
				const expectedError = new Error('Symbol node data is unavailable');
				jest.spyOn(serverUtils, 'makeRequest').mockRejectedValue(expectedError);

				// Act + Assert:
				await expect(fetchTransactionPage(params)).rejects.toBe(expectedError);
			};

			it('propagates confirmed REST failures', async () => {
				await runErrorTest({ group: TRANSACTION_GROUP.CONFIRMED });
			});

			it('propagates unconfirmed REST failures', async () => {
				await runErrorTest(pendingParams);
			});
		});
	});
});
