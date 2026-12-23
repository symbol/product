export const namespaceRentalFeeReceiptListItem = {
	type: 'namespaceRentalFee',
	senderAddress: 'TCHGVWS3QBN464X3KVK7RSLZECXTBNXNW3YP43I',
	recipientAddress: 'TDVFW6NZN3YI6O4ZRYZHGY73KADCW4HX6IDIKZI',
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 17.28
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const mosaicRentalFeeReceiptListItem = {
	type: 'mosaicRentalFee',
	senderAddress: 'TDWS6OQ3LKG2BGK72ODOJIRQWRZ2OMHHHIFIMKI',
	recipientAddress: 'TA53AVLYMT5HCP5TJ23CGKGTUXQHNPBTJ4Z2LIQ',
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 50
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const inflationReceiptListItem = {
	type: 'inflation',
	senderAddress: null,
	recipientAddress: null,
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 99.495056
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const harvestFeeReceiptListItem = {
	type: 'harvestFee',
	senderAddress: null,
	recipientAddress: 'TA77LIQZ7OWKIIP5GPMLPQV7NJ27SYNA7WILGVQ',
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 94.573504
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const lockHashCreatedReceiptListItem = {
	type: 'lockHashCreated',
	senderAddress: 'TBEVVMMNVR5E3YKAEPHVP7EXAID45XDYYYMBKOQ',
	recipientAddress: null,
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 10
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const lockHashCompletedReceiptListItem = {
	type: 'lockHashCompleted',
	senderAddress: null,
	recipientAddress: 'TBEVVMMNVR5E3YKAEPHVP7EXAID45XDYYYMBKOQ',
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 10
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const lockHashExpiredReceiptListItem = {
	type: 'lockHashExpired',
	senderAddress: null,
	recipientAddress: 'TDUSANDGJVQYNK5DNNDA2RN4SEK77YRYQ3S6DVI',
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 10
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const lockSecretCreatedReceiptListItem = {
	type: 'lockSecretCreated',
	senderAddress: 'TAEF3VF4OYCKPSSJQAAN4FS2WAZLC6IKKCE3UIQ',
	recipientAddress: null,
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 1340.482574
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const lockSecretCompletedReceiptListItem = {
	type: 'lockSecretCompleted',
	senderAddress: null,
	recipientAddress: 'TDJID7AVMQLBVMOAPBSSJS7OMFT5HTL4SQOFAUQ',
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 1340.482574
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const lockSecretExpiredReceiptListItem = {
	type: 'lockSecretExpired',
	senderAddress: null,
	recipientAddress: 'TAEF3VF4OYCKPSSJQAAN4FS2WAZLC6IKKCE3UIQ',
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: '72C0212E67A08BCE',
			amount: 1101.321586
		}
	],
	mosaicId: null,
	namespaceId: null
};

export const mosaicExpiredReceiptListItem = {
	type: 'mosaicExpired',
	senderAddress: null,
	recipientAddress: null,
	mosaics: [],
	mosaicId: '77C3070596581F79',
	namespaceId: null
};

export const namespaceExpiredReceiptListItem = {
	type: 'namespaceExpired',
	senderAddress: null,
	recipientAddress: null,
	mosaics: [],
	mosaicId: null,
	namespaceId: 'D7F00C402DE0BFC5'
};

export const namespaceDeletedReceiptListItem = {
	type: 'namespaceDeleted',
	senderAddress: null,
	recipientAddress: null,
	mosaics: [],
	mosaicId: null,
	namespaceId: 'D4046FCB1B3D4ED2'
};

export const blockReceiptList = [
	namespaceRentalFeeReceiptListItem,
	mosaicRentalFeeReceiptListItem,
	inflationReceiptListItem,
	harvestFeeReceiptListItem,
	lockHashCreatedReceiptListItem,
	lockHashCompletedReceiptListItem,
	lockHashExpiredReceiptListItem,
	lockSecretCreatedReceiptListItem,
	lockSecretCompletedReceiptListItem,
	lockSecretExpiredReceiptListItem,
	mosaicExpiredReceiptListItem,
	namespaceExpiredReceiptListItem,
	namespaceDeletedReceiptListItem
];
