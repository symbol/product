const senderAddress = 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI';
const recipientAddress = 'TBJU67Q5BITMUTRRN6IB4I7FLSDQDWZA34I2PMQ';
const nativeMosaic = { id: '72C0212E67A08BCE', name: 'symbol.xym', amount: 12.345678 };
const customMosaic = { id: '1234567890ABCDEF', name: 'alpha', amount: 123.45 };
const namespaceId = 'D748B092093AA7A1';
const linkedPublicKey = '01'.repeat(32);
const secret = '02'.repeat(32);
const metadataKey = 'AB79F8932C207FF0';

const createConfirmedTransaction = (type, hashByte, { payload = {}, mosaics = [], recipient = null } = {}) => ({
	transactionHash: hashByte.repeat(32),
	transactionType: type,
	fromAddress: senderAddress,
	toAddress: recipient,
	value: [...(Object.keys(payload).length ? [payload] : []), ...mosaics],
	embeddedTransactions: null,
	fee: 0.000001,
	height: 1,
	timestamp: '2026-01-01 00:00:00',
	deadline: '2026-01-01 00:01:00',
	signature: 'CD'.repeat(64),
	size: 176,
	version: 1
});

export const transferConfirmedTransactionResponse = createConfirmedTransaction(
	'TRANSFER',
	'AB',
	{
		payload: { message: { type: 0, payload: '48656C6C6F' } },
		mosaics: [nativeMosaic, customMosaic],
		recipient: recipientAddress
	}
);

export const mosaicDefinitionConfirmedTransactionResponse = createConfirmedTransaction(
	'MOSAIC_DEFINITION',
	'01',
	{
		payload: { id: customMosaic.id, divisibility: 2, duration: '100', nonce: 123, flags: 15 }
	}
);
export const mosaicSupplyChangeConfirmedTransactionResponse = createConfirmedTransaction(
	'MOSAIC_SUPPLY_CHANGE',
	'02',
	{
		payload: { mosaicId: customMosaic.id, action: 1, delta: '100000' }
	}
);
export const mosaicSupplyRevocationConfirmedTransactionResponse = createConfirmedTransaction(
	'MOSAIC_SUPPLY_REVOCATION',
	'03',
	{
		payload: { sourceAddress: recipientAddress, mosaicId: customMosaic.id, amount: '12345' }
	}
);
export const namespaceRegistrationConfirmedTransactionResponse = createConfirmedTransaction(
	'NAMESPACE_REGISTRATION',
	'04',
	{
		payload: { id: namespaceId, name: 'alpha', registrationType: 0, duration: '86400' }
	}
);
export const childNamespaceRegistrationConfirmedTransactionResponse = createConfirmedTransaction(
	'NAMESPACE_REGISTRATION',
	'17',
	{
		payload: { id: '9B26A9460345E820', name: 'beta', registrationType: 1, parentId: namespaceId }
	}
);
export const multisigAccountModificationConfirmedTransactionResponse = createConfirmedTransaction(
	'MULTISIG_ACCOUNT_MODIFICATION',
	'05',
	{
		payload: { minApprovalDelta: 1, minRemovalDelta: 1, addressAdditions: [recipientAddress], addressDeletions: [] }
	}
);

const keyLinkPayload = { linkAction: 1, linkedPublicKey };

export const accountKeyLinkConfirmedTransactionResponse = createConfirmedTransaction(
	'ACCOUNT_KEY_LINK',
	'06',
	{
		payload: keyLinkPayload
	}
);
export const nodeKeyLinkConfirmedTransactionResponse = createConfirmedTransaction(
	'NODE_KEY_LINK',
	'07',
	{
		payload: keyLinkPayload
	}
);
export const vrfKeyLinkConfirmedTransactionResponse = createConfirmedTransaction(
	'VRF_KEY_LINK',
	'08',
	{
		payload: keyLinkPayload
	}
);
export const votingKeyLinkConfirmedTransactionResponse = createConfirmedTransaction(
	'VOTING_KEY_LINK',
	'09',
	{
		payload: { ...keyLinkPayload, startEpoch: 100, endEpoch: 150 }
	}
);
export const hashLockConfirmedTransactionResponse = createConfirmedTransaction(
	'HASH_LOCK',
	'0A',
	{
		payload: { duration: '5760', hash: 'AA'.repeat(32), mosaicId: nativeMosaic.id, amount: '12345678' }
	}
);
export const secretLockConfirmedTransactionResponse = createConfirmedTransaction(
	'SECRET_LOCK',
	'0B',
	{
		payload: { duration: '100', secret, hashAlgorithm: 0, mosaicId: nativeMosaic.id, amount: '12345678' },
		recipient: recipientAddress
	}
);
export const secretProofConfirmedTransactionResponse = createConfirmedTransaction(
	'SECRET_PROOF',
	'0C',
	{
		payload: { secret, proof: 'ABCD', hashAlgorithm: 0 },
		recipient: recipientAddress
	}
);
export const addressAliasConfirmedTransactionResponse = createConfirmedTransaction(
	'ADDRESS_ALIAS',
	'0D',
	{
		payload: { namespaceId, aliasAction: 1, address: recipientAddress }
	}
);
export const mosaicAliasConfirmedTransactionResponse = createConfirmedTransaction(
	'MOSAIC_ALIAS',
	'0E',
	{
		payload: { namespaceId, aliasAction: 1, mosaicId: customMosaic.id }
	}
);

const metadataPayload = {
	targetAddress: recipientAddress,
	scopedMetadataKey: metadataKey,
	value: '6D65746164617461',
	valueSizeDelta: 8,
	valueSize: 8
};

export const accountMetadataConfirmedTransactionResponse = createConfirmedTransaction(
	'ACCOUNT_METADATA',
	'0F',
	{
		payload: metadataPayload
	}
);
export const mosaicMetadataConfirmedTransactionResponse = createConfirmedTransaction(
	'MOSAIC_METADATA',
	'10',
	{
		payload: { ...metadataPayload, targetMosaicId: customMosaic.id }
	}
);
export const namespaceMetadataConfirmedTransactionResponse = createConfirmedTransaction(
	'NAMESPACE_METADATA',
	'11',
	{
		payload: { ...metadataPayload, targetNamespaceId: namespaceId }
	}
);
export const accountAddressRestrictionConfirmedTransactionResponse = createConfirmedTransaction(
	'ACCOUNT_ADDRESS_RESTRICTION',
	'12',
	{
		payload: { restrictionFlags: 32769, restrictionAdditions: [recipientAddress], restrictionDeletions: [] }
	}
);
export const accountMosaicRestrictionConfirmedTransactionResponse = createConfirmedTransaction(
	'ACCOUNT_MOSAIC_RESTRICTION',
	'13',
	{
		payload: { restrictionFlags: 32770, restrictionAdditions: [customMosaic.id], restrictionDeletions: [] }
	}
);
export const accountOperationRestrictionConfirmedTransactionResponse = createConfirmedTransaction(
	'ACCOUNT_OPERATION_RESTRICTION',
	'14',
	{
		payload: { restrictionFlags: 49156, restrictionAdditions: [16724], restrictionDeletions: [] }
	}
);
export const mosaicAddressRestrictionConfirmedTransactionResponse = createConfirmedTransaction(
	'MOSAIC_ADDRESS_RESTRICTION',
	'15',
	{
		payload: {
			mosaicId: customMosaic.id,
			restrictionKey: '00000000000056CE',
			targetAddress: recipientAddress,
			previousRestrictionValue: '30',
			newRestrictionValue: '40'
		}
	}
);
export const mosaicGlobalRestrictionConfirmedTransactionResponse = createConfirmedTransaction(
	'MOSAIC_GLOBAL_RESTRICTION',
	'16',
	{
		payload: {
			mosaicId: customMosaic.id,
			referenceMosaicId: '0000000000000000',
			restrictionKey: '00000000000056CE',
			previousRestrictionType: 0,
			previousRestrictionValue: '0',
			newRestrictionType: 6,
			newRestrictionValue: '20'
		}
	}
);

const createAggregateTransaction = (type, hashByte) => ({
	...createConfirmedTransaction(type, hashByte, { payload: { transactionsHash: 'BB'.repeat(32), cosignatures: [] } }),
	embeddedTransactions: [
		{
			...transferConfirmedTransactionResponse,
			transactionHash: null,
			deadline: null,
			fee: null,
			signature: null,
			size: null
		}
	]
});

export const aggregateCompleteConfirmedTransactionResponse = createAggregateTransaction(
	'AGGREGATE_COMPLETE',
	'AA'
);
export const aggregateBondedConfirmedTransactionResponse = createAggregateTransaction(
	'AGGREGATE_BONDED',
	'BB'
);

export const transactionListConfirmedResponse = [
	transferConfirmedTransactionResponse,
	aggregateCompleteConfirmedTransactionResponse,
	aggregateBondedConfirmedTransactionResponse,
	mosaicDefinitionConfirmedTransactionResponse,
	mosaicSupplyChangeConfirmedTransactionResponse,
	mosaicSupplyRevocationConfirmedTransactionResponse,
	namespaceRegistrationConfirmedTransactionResponse,
	childNamespaceRegistrationConfirmedTransactionResponse,
	multisigAccountModificationConfirmedTransactionResponse,
	accountKeyLinkConfirmedTransactionResponse,
	nodeKeyLinkConfirmedTransactionResponse,
	vrfKeyLinkConfirmedTransactionResponse,
	votingKeyLinkConfirmedTransactionResponse,
	hashLockConfirmedTransactionResponse,
	secretLockConfirmedTransactionResponse,
	secretProofConfirmedTransactionResponse,
	addressAliasConfirmedTransactionResponse,
	mosaicAliasConfirmedTransactionResponse,
	accountMetadataConfirmedTransactionResponse,
	mosaicMetadataConfirmedTransactionResponse,
	namespaceMetadataConfirmedTransactionResponse,
	accountAddressRestrictionConfirmedTransactionResponse,
	accountMosaicRestrictionConfirmedTransactionResponse,
	accountOperationRestrictionConfirmedTransactionResponse,
	mosaicAddressRestrictionConfirmedTransactionResponse,
	mosaicGlobalRestrictionConfirmedTransactionResponse
];
