export const accountInfoResponse = {
	address: 'TA2FRULNSAM4LRIT5UIX56VGDJP5OZ56Y4F6FPQ',
	publicKey: '17D0F0B4DF56A44DA77C38D377D2AE4F4A0BEA320B78D033B377890D318D0DC0',
	accountType: 'unlinked',
	description: null,
	namespaces: [],
	balance: 0,
	importance: 0,
	isHarvestingActive: null,
	mosaics: [],
	supplementalKeys: {
		linked: null,
		node: null,
		vrf: null
	},
	votingKeys: [],
	importanceHistory: [],
	isMultisig: false,
	cosignatories: [],
	cosignatoryOf: [],
	height: null,
	harvestedBlocks: null,
	harvestedFees: null,
	minCosignatories: 0,
	minRemoval: null,
	remoteAddress: null
};

export const remoteAccountInfoResponse = {
	...accountInfoResponse,
	address: 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI',
	publicKey: '11'.repeat(32),
	accountType: 'remote',
	supplementalKeys: {
		...accountInfoResponse.supplementalKeys,
		linked: 'TA2FRULNSAM4LRIT5UIX56VGDJP5OZ56Y4F6FPQ'
	}
};

export const mainAccountInfoResponse = {
	...accountInfoResponse,
	accountType: 'main',
	supplementalKeys: {
		...accountInfoResponse.supplementalKeys,
		linked: 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI'
	}
};
