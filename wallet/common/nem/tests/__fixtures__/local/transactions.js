import { createFee, networkProperties } from './network';
import { tokenInfos } from './token';
import { accounts } from './wallet';

const { alice, bob, carol } = accounts;
const { networkCurrency } = networkProperties;

const NAMESPACE_FEE_SINK = 'TAMESPACEWH4MKFMBCVFERDPOOP4FK7MTDJEYP35';
const MOSAIC_FEE_SINK = 'TBMOSAICOD4F54EE5CDMR23CCBGOAM2XSJBR5OLC';

// Outgoing XEM transfer: the native amount is negated because the current account is the sender.
// The message payload is the raw on-chain message bytes (no type marker).
export const outgoingTransfer = {
	type: 257,
	timestamp: 1682039643000,
	deadline: {
		timestamp: 1682043243000,
		adjusted: { timestamp: 254452058, deadline: 254455658 }
	},
	height: 4368990,
	hash: 'a1b2c3',
	fee: createFee('0.1'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	recipientAddress: bob.address,
	message: {
		type: 1,
		kind: 'plain',
		text: 'Good luck!',
		payload: '476f6f64206c75636b21'
	},
	tokens: [{
		id: 'nem.xem',
		name: 'XEM',
		amount: '10',
		divisibility: 6
	}],
	amount: '-10'
};

// Incoming XEM transfer: the native amount is positive because the current account is the recipient.
export const incomingTransfer = {
	type: 257,
	timestamp: 1682039685000,
	deadline: {
		timestamp: 1682043285000,
		adjusted: { timestamp: 254452100, deadline: 254455700 }
	},
	height: 4368991,
	hash: 'd4e5f6',
	fee: createFee('0.1'),
	signerAddress: bob.address,
	signerPublicKey: bob.publicKey,
	recipientAddress: alice.address,
	tokens: [{
		id: 'nem.xem',
		name: 'XEM',
		amount: '5',
		divisibility: 6
	}],
	amount: '5'
};

// Mosaic transfer: the resolved token carries the full TokenInfo (divisibility, supply, flags)
// plus the relative amount. The native XEM amount is '0', so the directed amount is '0'.
export const mosaicTransfer = {
	type: 257,
	timestamp: 1682039785000,
	deadline: {
		timestamp: 1682043385000,
		adjusted: { timestamp: 254452200, deadline: 254455800 }
	},
	height: 4368992,
	hash: 'aa11bb',
	fee: createFee('0.15'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	recipientAddress: bob.address,
	tokens: [{
		id: 'test.token',
		name: 'test.token',
		divisibility: 2,
		creator: alice.address,
		supply: 10000,
		isSupplyMutable: false,
		isTransferable: true,
		amount: '5'
	}],
	amount: '0'
};

// Encrypted transfer: text is null for encrypted messages; payload is the raw on-chain encrypted bytes.
export const encryptedTransfer = {
	type: 257,
	timestamp: 1682039885000,
	deadline: {
		timestamp: 1682043485000,
		adjusted: { timestamp: 254452300, deadline: 254455900 }
	},
	height: 4368993,
	hash: 'cc22dd',
	fee: createFee('0.2'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	recipientAddress: bob.address,
	message: {
		type: 2,
		kind: 'encrypted',
		text: null,
		payload: 'deadbeefcafe'
	},
	tokens: [{
		id: 'nem.xem',
		name: 'XEM',
		amount: '0',
		divisibility: 6
	}],
	amount: '0'
};

// Multisig transaction: the inner transfer is mapped as an embedded transaction and surfaced
// through innerTransaction/innerTransactions, while recipient/mosaics/amount mirror the inner one.
export const multisigTransfer = {
	type: 4100,
	timestamp: 1682039985000,
	deadline: {
		timestamp: 1682043585000,
		adjusted: { timestamp: 254452400, deadline: 254456000 }
	},
	height: 4368994,
	hash: 'ee33ff',
	fee: createFee('0.25', '0.15', '0.1'),
	signerAddress: bob.address,
	signerPublicKey: bob.publicKey,
	innerTransactionHash: 'ee33f1',
	multisigAddress: carol.address,
	innerTransaction: {
		type: 257,
		signerAddress: carol.address,
		signerPublicKey: carol.publicKey,
		recipientAddress: alice.address,
		tokens: [{
			id: 'nem.xem',
			name: 'XEM',
			amount: '2',
			divisibility: 6
		}],
		amount: '2'
	},
	innerTransactions: [{
		type: 257,
		signerAddress: carol.address,
		signerPublicKey: carol.publicKey,
		recipientAddress: alice.address,
		tokens: [{
			id: 'nem.xem',
			name: 'XEM',
			amount: '2',
			divisibility: 6
		}],
		amount: '2'
	}],
	recipientAddress: alice.address,
	tokens: [{
		id: 'nem.xem',
		name: 'XEM',
		amount: '2',
		divisibility: 6
	}],
	amount: '2',
	cosignatures: [{
		signerPublicKey: bob.publicKey,
		signature: 'abcdef',
		signerAddress: bob.address
	}],
	receivedCosignatures: [bob.address],
	message: null
};

// Importance transfer (modelled as an account key link): `mode` becomes the linkAction label and
// `remoteAccount` becomes the remote public key, with its address derived from that public key.
export const importanceTransfer = {
	type: 2049,
	timestamp: 1682040085000,
	deadline: {
		timestamp: 1682043685000,
		adjusted: { timestamp: 254452500, deadline: 254456100 }
	},
	height: 4368995,
	hash: '991122',
	fee: createFee('0.15'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	linkAction: 'Link',
	linkedPublicKey: bob.publicKey,
	linkedAccountAddress: bob.address
};

// Unconfirmed transfer: no meta, so height is null and the hash is calculated from the transaction.
export const unconfirmedTransfer = {
	type: 257,
	timestamp: 1682040185000,
	deadline: {
		timestamp: 1682043785000,
		adjusted: { timestamp: 254452600, deadline: 254456200 }
	},
	height: null,
	hash: '3addec6ef78cc0726647bb47306863d240a058382b992a31c5b433ec721e4ded',
	fee: createFee('0.1'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	recipientAddress: bob.address,
	tokens: [{
		id: 'nem.xem',
		name: 'XEM',
		amount: '3',
		divisibility: 6
	}],
	amount: '-3'
};

// Unconfirmed multisig transfer: the node gives only the inner transaction hash, so the hash of the
// multisig transaction itself is calculated from the transaction.
const unconfirmedMultisigInner = {
	type: 257,
	signerAddress: carol.address,
	signerPublicKey: carol.publicKey,
	recipientAddress: alice.address,
	tokens: [{ ...networkCurrency, amount: '1' }],
	amount: '1'
};

export const unconfirmedMultisigTransfer = {
	type: 4100,
	timestamp: 1682040285000,
	deadline: {
		timestamp: 1682043885000,
		adjusted: { timestamp: 254452700, deadline: 254456300 }
	},
	height: null,
	hash: 'b12c2276c570fbf85702f791521fead7a3005b05c071fe9b33c633f3706288e0',
	fee: createFee('0.2', '0.15', '0.05'),
	signerAddress: bob.address,
	signerPublicKey: bob.publicKey,
	innerTransactionHash: 'ab12cd',
	multisigAddress: carol.address,
	innerTransaction: unconfirmedMultisigInner,
	innerTransactions: [unconfirmedMultisigInner],
	recipientAddress: alice.address,
	tokens: [{ ...networkCurrency, amount: '1' }],
	amount: '1',
	cosignatures: [],
	receivedCosignatures: [],
	message: null
};

// Multisig account modification: cosignatory changes split into added and removed public keys with
// their derived addresses, plus the minimum cosignatories delta surfaced as minApprovalDelta.
export const multisigModification = {
	type: 4097,
	timestamp: 1682040285000,
	deadline: {
		timestamp: 1682043885000,
		adjusted: { timestamp: 254452700, deadline: 254456300 }
	},
	height: 4368996,
	hash: '112233',
	fee: createFee('0.5'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	minApprovalDelta: 1,
	addressAdditions: [bob.address],
	addressDeletions: [carol.address],
	publicKeyAdditions: [bob.publicKey],
	publicKeyDeletions: [carol.publicKey]
};

// Standalone cosignature: the cosigned inner transaction hash and the multisig account address.
export const cosignature = {
	type: 4098,
	timestamp: 1682040385000,
	deadline: {
		timestamp: 1682043985000,
		adjusted: { timestamp: 254452800, deadline: 254456400 }
	},
	height: 4368997,
	hash: '445566',
	fee: createFee('0.15'),
	signerAddress: bob.address,
	signerPublicKey: bob.publicKey,
	otherTransactionHash: 'cc317a7674d56352b4c711096a7594bd11908bf518293a191fc2faa12eac0fbb',
	multisigAddress: alice.address
};

// Root namespace registration: parentName is null and the namespace id is the bare name.
export const namespaceRegistration = {
	type: 8193,
	timestamp: 1682040485000,
	deadline: {
		timestamp: 1682044085000,
		adjusted: { timestamp: 254452900, deadline: 254456500 }
	},
	height: 4368998,
	hash: '778899',
	fee: createFee('0.15'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	namespaceName: 'alice',
	parentName: null,
	namespaceId: 'alice',
	rentalFeeSink: NAMESPACE_FEE_SINK,
	rentalFee: createFee('100')
};

// Sub-namespace registration: parentName is set and the namespace id is 'parent.name'.
export const subNamespaceRegistration = {
	type: 8193,
	timestamp: 1682040585000,
	deadline: {
		timestamp: 1682044185000,
		adjusted: { timestamp: 254453000, deadline: 254456600 }
	},
	height: 4368999,
	hash: 'aabbcc',
	fee: createFee('0.15'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	namespaceName: 'vouchers',
	parentName: 'alice',
	namespaceId: 'alice.vouchers',
	rentalFeeSink: NAMESPACE_FEE_SINK,
	rentalFee: createFee('10')
};

// Mosaic definition without a levy: properties are parsed into flat token fields and no levy field is set.
export const mosaicDefinition = {
	type: 16385,
	timestamp: 1682040685000,
	deadline: {
		timestamp: 1682044285000,
		adjusted: { timestamp: 254453100, deadline: 254456700 }
	},
	height: 4369000,
	hash: 'ddeeff',
	fee: createFee('0.15'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	tokenId: 'alice.token',
	description: 'gift vouchers',
	divisibility: 3,
	initialSupply: 1000,
	isSupplyMutable: false,
	isTransferable: true,
	creatorPublicKey: alice.publicKey,
	rentalFeeSink: MOSAIC_FEE_SINK,
	rentalFee: createFee('10')
};

// Mosaic definition with an absolute levy: the levy recipient is surfaced as an address and its
// mosaic id as a 'namespace.name' string.
export const mosaicDefinitionWithLevy = {
	type: 16385,
	timestamp: 1682040785000,
	deadline: {
		timestamp: 1682044385000,
		adjusted: { timestamp: 254453200, deadline: 254456800 }
	},
	height: 4369001,
	hash: '123456',
	fee: createFee('0.15'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	tokenId: 'alice.levied',
	description: 'levied token',
	divisibility: 0,
	initialSupply: 100,
	isSupplyMutable: false,
	isTransferable: true,
	creatorPublicKey: alice.publicKey,
	levyType: 'Absolute',
	levyRecipientAddress: bob.address,
	levyTokenId: 'nem.xem',
	levyFee: 1000,
	rentalFeeSink: MOSAIC_FEE_SINK,
	rentalFee: createFee('10')
};

// Mosaic supply change: supplyType becomes the action label and the mosaic id becomes a 'namespace.name' string.
export const mosaicSupplyChange = {
	type: 16386,
	timestamp: 1682040885000,
	deadline: {
		timestamp: 1682044485000,
		adjusted: { timestamp: 254453300, deadline: 254456900 }
	},
	height: 4369002,
	hash: '789abc',
	fee: createFee('0.15'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	tokenId: 'alice.token',
	action: 'Increase',
	delta: 1000
};

// Multisig wrapping an importance transfer: the inner transaction is mapped as an embedded account
// key link, and recipient/mosaics/amount mirror the (non-transfer) inner one.
const multisigImportanceInner = {
	type: 2049,
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	linkAction: 'Link',
	linkedPublicKey: carol.publicKey,
	linkedAccountAddress: carol.address
};

export const multisigImportanceTransfer = {
	type: 4100,
	timestamp: 1682040985000,
	deadline: {
		timestamp: 1682044585000,
		adjusted: { timestamp: 254453400, deadline: 254457000 }
	},
	height: 4369003,
	hash: 'def012',
	fee: createFee('0.3', '0.15', '0.15'),
	signerAddress: bob.address,
	signerPublicKey: bob.publicKey,
	innerTransactionHash: 'def013',
	multisigAddress: alice.address,
	innerTransaction: multisigImportanceInner,
	innerTransactions: [multisigImportanceInner],
	recipientAddress: null,
	tokens: [],
	amount: '0',
	cosignatures: [],
	receivedCosignatures: [],
	message: null
};

// Outgoing transfer of 0.06 test.token and 0.75 XEM.
export const mixedMosaicTransfer = {
	type: 257,
	timestamp: 1682041285000,
	deadline: {
		timestamp: 1682044885000,
		adjusted: { timestamp: 254453700, deadline: 254457300 }
	},
	height: 4369006,
	hash: 'aa0003',
	fee: createFee('0.1'),
	signerAddress: alice.address,
	signerPublicKey: alice.publicKey,
	recipientAddress: bob.address,
	tokens: [
		{ ...tokenInfos['test.token'], amount: '0.06' },
		{ ...networkCurrency, amount: '0.75' }
	],
	amount: '-0.75'
};

const multisigNativeMosaicInner = {
	type: 257,
	signerAddress: carol.address,
	signerPublicKey: carol.publicKey,
	recipientAddress: alice.address,
	tokens: [{ ...networkCurrency, amount: '2' }],
	amount: '2'
};

export const multisigNativeMosaicTransfer = {
	type: 4100,
	timestamp: 1682041385000,
	deadline: {
		timestamp: 1682044985000,
		adjusted: { timestamp: 254453800, deadline: 254457400 }
	},
	height: 4369007,
	hash: 'aa0004',
	fee: createFee('0.2', '0.15', '0.05'),
	signerAddress: bob.address,
	signerPublicKey: bob.publicKey,
	innerTransactionHash: 'aa0005',
	multisigAddress: carol.address,
	innerTransaction: multisigNativeMosaicInner,
	innerTransactions: [multisigNativeMosaicInner],
	recipientAddress: alice.address,
	tokens: [{ ...networkCurrency, amount: '2' }],
	amount: '2',
	cosignatures: [],
	receivedCosignatures: [],
	message: null
};

export const walletTransactions = [
	outgoingTransfer,
	incomingTransfer,
	mosaicTransfer,
	encryptedTransfer,
	multisigTransfer,
	importanceTransfer,
	unconfirmedTransfer,
	unconfirmedMultisigTransfer,
	multisigModification,
	cosignature,
	namespaceRegistration,
	subNamespaceRegistration,
	mosaicDefinition,
	mosaicDefinitionWithLevy,
	mosaicSupplyChange,
	multisigImportanceTransfer,
	mixedMosaicTransfer,
	multisigNativeMosaicTransfer
];
