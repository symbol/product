export const harvestingAccountResponse = {
	address: 'TA2FRULNSAM4LRIT5UIX56VGDJP5OZ56Y4F6FPQ',
	publicKey: '17D0F0B4DF56A44DA77C38D377D2AE4F4A0BEA320B78D033B377890D318D0DC0',
	accountType: 'main',
	description: null,
	balance: 125.5,
	mosaics: [
		{
			id: '72C0212E67A08BCE',
			name: 'symbol.xym',
			amount: 125.5,
			isCreatedByAccount: false
		},
		{
			id: '3B1EE79644348F2A',
			name: 'example.token',
			amount: 4.25,
			isCreatedByAccount: true
		}
	],
	namespaces: ['example'],
	importance: 0.0125,
	isMultisig: true,
	isHarvestingActive: true
};

export const accountListResponse = [
	harvestingAccountResponse
];
