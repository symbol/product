export const aggregateCompleteConfirmedListItem = {
	type: 'AGGREGATE_COMPLETE',
	group: 'confirmed',
	hash: '48392EC5F9ED8E7F40A946C5E5617654A8B3EC0014CE0C972FEBEB1C82E8118C',
	timestamp: '2026-11-25 11:07:54',
	deadline: '2026-11-25 13:07:48',
	height: 3922560,
	senderAddress: 'TCBUIWCPGX5KS7YKGYUX6ZVW7V2JMP7KYK3MSBY',
	recipientAddress: null,
	fee: 0.187704,
	amount: 0,
	value: []
};

export const mosaicDefinitionConfirmedListItem = {
	type: 'MOSAIC_DEFINITION',
	group: 'confirmed',
	hash: '9D70BEEDEAD9BE028F51CF279E509E5180D41858E1DE98CA466E5CD131B686A8',
	timestamp: '2026-11-25 02:53:23',
	deadline: '2026-11-25 04:53:09',
	height: 3921571,
	senderAddress: 'TB4VO2VMNCLN7EJQB26XG55GPDKR27DHWIHD7QY',
	recipientAddress: null,
	fee: 0.015,
	amount: 0,
	value: []
};

export const hashLockConfirmedListItem = {
	type: 'HASH_LOCK',
	group: 'confirmed',
	hash: '6D2A21E0D436A84F3374A4E6D4ADC4879B5FAF0E480ABBC5EBBA3604EC1B9C6D',
	timestamp: '2026-11-24 13:31:17',
	deadline: '2026-11-24 15:30:02',
	height: 3919965,
	senderAddress: 'TB3QU2P6QYN3BQVTIBK5BKPLLXKNDNO4RLQ7C3Q',
	recipientAddress: null,
	fee: 0.0276,
	amount: 0,
	value: []
};

export const transferConfirmedListItem = {
	type: 'TRANSFER',
	group: 'confirmed',
	hash: '4BE56A3185E7748434C33D96F54EB0B1867FA5365797B32038D96CE2D065FB86',
	timestamp: '2026-11-22 03:10:54',
	deadline: '2026-11-22 04:59:24',
	height: 3912970,
	senderAddress: 'TC7BU3AHNSU7YMFRBLHT4RKSMIZJSV7PICZEKTA',
	recipientAddress: 'TDLFTRT76CQ4PWO4CQGEGC3ML2MZQ7TN2H6EVTI',
	fee: 0.49987,
	amount: 20.601464,
	value: [
		{
			amount: 20.601464,
			id: '72C0212E67A08BCE',
			name: 'symbol.xym'
		}
	]
};

export const transactionListConfirmed = [
	aggregateCompleteConfirmedListItem,
	mosaicDefinitionConfirmedListItem,
	hashLockConfirmedListItem,
	transferConfirmedListItem
];
