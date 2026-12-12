export const nativeNamespaceResponse = {
	aliasAddress: null,
	aliasMosaicId: null,
	aliasType: 'none',
	expirationHeight: 0,
	id: 'A95F1F8A96159516',
	namespaceLevels: [
		{
			name: 'symbol',
			namespaceId: 'A95F1F8A96159516',
			parentId: null
		}
	],
	namespaceMosaics: [
		{
			data: [
				{
					aliasNames: [
						'symbol.xym'
					],
					creator: 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI',
					divisibility: 6,
					id: '72C0212E67A08BCE',
					mosaicExpirationHeight: null,
					mosaicRegisteredHeight: 1,
					mosaicRegisteredTimestamp: '2022-10-31 21:07:47',
					restrictable: false,
					revokable: false,
					supplyMutable: false,
					totalSupply: 8401932553.761278,
					transferable: true,
					unlimitedDuration: true
				}
			],
			namespaceId: 'E74B99BA41F4AFEE',
			namespaceName: 'symbol.xym'
		}
	],
	namespaceName: 'symbol',
	owner: 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI',
	registeredHeight: 1,
	registeredTimestamp: '2022-10-31 21:07:47',
	registrationType: 'root',
	subNamespaceCount: 1,
	subNamespaces: [
		{
			namespaceId: 'E74B99BA41F4AFEE',
			namespaceName: 'symbol.xym',
			parentId: 'A95F1F8A96159516'
		}
	]
};

export const namespaceWithMosaicsResponse = {
	aliasAddress: 'TBYPASOMI2FS4Z3VV6W4WPEI6I54A3GERLNEMIA',
	aliasMosaicId: null,
	aliasType: 'address',
	expirationHeight: 5194037,
	id: 'C440B80BCE158950',
	namespaceLevels: [
		{
			name: 'pasomi',
			namespaceId: 'C440B80BCE158950',
			parentId: null
		}
	],
	namespaceMosaics: [
		{
			data: [
				{
					aliasNames: [
						'pasomi.ehehe'
					],
					creator: 'TA77LIQZ7OWKIIP5GPMLPQV7NJ27SYNA7WILGVQ',
					divisibility: 0,
					id: '28CB2873F528A9C9',
					mosaicExpirationHeight: null,
					mosaicRegisteredHeight: 6367,
					mosaicRegisteredTimestamp: '2022-11-05 05:44:21',
					restrictable: false,
					revokable: false,
					supplyMutable: false,
					totalSupply: 8999999999.0,
					transferable: true,
					unlimitedDuration: true
				}
			],
			namespaceId: 'A08E70AB8DE02DC4',
			namespaceName: 'pasomi.ehehe'
		},
		{
			data: [
				{
					aliasNames: [
						'pasomi.ufn'
					],
					creator: 'TA77LIQZ7OWKIIP5GPMLPQV7NJ27SYNA7WILGVQ',
					divisibility: 6,
					id: '35560F7F050D47B3',
					mosaicExpirationHeight: null,
					mosaicRegisteredHeight: 6374,
					mosaicRegisteredTimestamp: '2022-11-05 05:50:51',
					restrictable: false,
					revokable: false,
					supplyMutable: false,
					totalSupply: 8999999999.0,
					transferable: true,
					unlimitedDuration: true
				}
			],
			namespaceId: 'AAD57A7B49E88E51',
			namespaceName: 'pasomi.ufn'
		}
	],
	namespaceName: 'pasomi',
	owner: 'TA77LIQZ7OWKIIP5GPMLPQV7NJ27SYNA7WILGVQ',
	registeredHeight: 6357,
	registeredTimestamp: '2022-11-05 05:35:39',
	registrationType: 'root',
	subNamespaceCount: 3,
	subNamespaces: [
		{
			namespaceId: 'A08E70AB8DE02DC4',
			namespaceName: 'pasomi.ehehe',
			parentId: 'C440B80BCE158950'
		},
		{
			namespaceId: 'CC5FD5CF9AB1A84A',
			namespaceName: 'pasomi.sn',
			parentId: 'C440B80BCE158950'
		},
		{
			namespaceId: 'AAD57A7B49E88E51',
			namespaceName: 'pasomi.ufn',
			parentId: 'C440B80BCE158950'
		}
	]
};

export const namespaceResponse = {
	aliasAddress: 'TA77LIQZ7OWKIIP5GPMLPQV7NJ27SYNA7WILGVQ',
	aliasMosaicId: null,
	aliasType: 'address',
	expirationHeight: 5194037,
	id: 'CC5FD5CF9AB1A84A',
	namespaceLevels: [
		{
			name: 'pasomi',
			namespaceId: 'C440B80BCE158950',
			parentId: null
		},
		{
			name: 'sn',
			namespaceId: 'CC5FD5CF9AB1A84A',
			parentId: 'C440B80BCE158950'
		}
	],
	namespaceMosaics: [],
	namespaceName: 'pasomi.sn',
	owner: 'TA77LIQZ7OWKIIP5GPMLPQV7NJ27SYNA7WILGVQ',
	registeredHeight: 6357,
	registeredTimestamp: '2022-11-05 05:35:39',
	registrationType: 'child',
	subNamespaceCount: 0,
	subNamespaces: []
};
