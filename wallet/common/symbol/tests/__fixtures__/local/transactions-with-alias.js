/**
 * Addresses the alias of `transactionWithAliasPageResponse` was linked to at the location of each transaction.
 */
export const aliasResolvedAddresses = {
	'A489B9A9C9336934:4018074:1:0': 'TAWGTICRU4V7XYY25WTSKCWGY5D3OVYLH2OABNQ',
	'A489B9A9C9336934:4018069:1:0': 'TCJCFUWF6GIGFDZAR3DFFWJB33HWPHKRZIESUVY',
	'A489B9A9C9336934:4018060:2:1': 'TAWGTICRU4V7XYY25WTSKCWGY5D3OVYLH2OABNQ'
};

/**
 * Token ids the token alias of `transactionWithAliasPageResponse` was linked to at the location of each transaction.
 */
export const aliasResolvedTokenIds = {
	'E74B99BA41F4AFEE:4018060:2:1': '72C0212E67A08BCE'
};

/**
 * Result of mapping `transactionWithAliasPageResponse`, aligned by index with it
 */
export const walletTransactionsWithAlias = [
	{
		'type': 16724,
		'deadline': {
			'timestamp': 1798480327979,
			'adjusted': 131229860979
		},
		'timestamp': 1798473157737,
		'height': 4018074,
		'hash': 'A2F5E9EBB6B905624277D146181381C461AA7EE1D49B3763DF4A9AFF2F16D9DA',
		'fee': {
			'token': {
				'amount': '0.00176',
				'divisibility': 6,
				'id': '72C0212E67A08BCE',
				'name': 'symbol.xym'
			}
		},
		'signerAddress': 'TB3SVSJ5U4YWA7UPEX7QROE3EKDLBZLA4JHQBHY',
		'signerPublicKey': '85FF228CF06E9FD3BB6891652E74301FFF8B9837EE841DD3F0AB9FB635BC3EBF',
		'recipientAddress': 'TAWGTICRU4V7XYY25WTSKCWGY5D3OVYLH2OABNQ',
		'tokens': [
			{
				'id': '72C0212E67A08BCE',
				'divisibility': 6,
				'names': [
					'symbol.xym'
				],
				'duration': 0,
				'startHeight': 1,
				'endHeight': 1,
				'isUnlimitedDuration': true,
				'creator': 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI',
				'supply': '8247523206.660532',
				'isSupplyMutable': false,
				'isTransferable': true,
				'isRestrictable': false,
				'isRevokable': false,
				'amount': '11',
				'name': 'symbol.xym'
			}
		],
		'amount': '11'
	},
	{
		'type': 16724,
		'deadline': {
			'timestamp': 1798480169155,
			'adjusted': 131229702155
		},
		'timestamp': 1798472983604,
		'height': 4018069,
		'hash': '4468FB2F42C08CDEE5A4259404F348941A2447C6A2F5A4396162D11EFB810605',
		'fee': {
			'token': {
				'amount': '0.00181',
				'divisibility': 6,
				'id': '72C0212E67A08BCE',
				'name': 'symbol.xym'
			}
		},
		'signerAddress': 'TCJCFUWF6GIGFDZAR3DFFWJB33HWPHKRZIESUVY',
		'signerPublicKey': '721D9ACD9070737382B11B2A1F8FF04374F42B9F190A8015B207A225BD1C462F',
		'recipientAddress': 'TCJCFUWF6GIGFDZAR3DFFWJB33HWPHKRZIESUVY',
		'message': {
			'type': 0,
			'kind': 'plain',
			'text': 'test',
			'payload': '0074657374'
		},
		'tokens': [
			{
				'id': '72C0212E67A08BCE',
				'divisibility': 6,
				'names': [
					'symbol.xym'
				],
				'duration': 0,
				'startHeight': 1,
				'endHeight': 1,
				'isUnlimitedDuration': true,
				'creator': 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI',
				'supply': '8247523206.660532',
				'isSupplyMutable': false,
				'isTransferable': true,
				'isRestrictable': false,
				'isRevokable': false,
				'amount': '0',
				'name': 'symbol.xym'
			}
		],
		'amount': '0'
	},
	{
		'type': 16705,
		'deadline': {
			'timestamp': 1798479899155,
			'adjusted': 131229432155
		},
		'timestamp': 1798472713604,
		'height': 4018060,
		'hash': '5D1F6A0C93E24B7788C0A1D4F35E6B2907C8D9E1F2A3B4C5D6E7F8091A2B3C4D',
		'fee': {
			'token': {
				'amount': '0.00264',
				'divisibility': 6,
				'id': '72C0212E67A08BCE',
				'name': 'symbol.xym'
			}
		},
		'signerAddress': 'TB3SVSJ5U4YWA7UPEX7QROE3EKDLBZLA4JHQBHY',
		'signerPublicKey': '85FF228CF06E9FD3BB6891652E74301FFF8B9837EE841DD3F0AB9FB635BC3EBF',
		'amount': '5',
		'innerTransactions': [
			{
				'type': 16724,
				'signerAddress': 'TB3SVSJ5U4YWA7UPEX7QROE3EKDLBZLA4JHQBHY',
				'signerPublicKey': '85FF228CF06E9FD3BB6891652E74301FFF8B9837EE841DD3F0AB9FB635BC3EBF',
				'recipientAddress': 'TAWGTICRU4V7XYY25WTSKCWGY5D3OVYLH2OABNQ',
				'tokens': [
					{
						'id': '72C0212E67A08BCE',
						'divisibility': 6,
						'names': [
							'symbol.xym'
						],
						'duration': 0,
						'startHeight': 1,
						'endHeight': 1,
						'isUnlimitedDuration': true,
						'creator': 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI',
						'supply': '8247523206.660532',
						'isSupplyMutable': false,
						'isTransferable': true,
						'isRestrictable': false,
						'isRevokable': false,
						'amount': '5',
						'name': 'symbol.xym'
					}
				],
				'amount': '5'
			}
		],
		'cosignatures': [],
		'receivedCosignatures': []
	}
];
