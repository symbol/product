export const accountInfo = {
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
	linkedAddress: null,
	mainAddress: null,
	votingKeys: [],
	importanceHistory: [],
	isMultisig: false,
	cosignatories: [],
	cosignatoryOf: [],
	height: null,
	harvestedBlocks: null,
	harvestedFees: null,
	minCosignatories: 0,
	minRemoval: null
};

export const remoteAccountInfo = {
	...accountInfo,
	address: 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI',
	publicKey: '11'.repeat(32),
	accountType: 'remote',
	supplementalKeys: {
		...accountInfo.supplementalKeys,
		linked: 'TA2FRULNSAM4LRIT5UIX56VGDJP5OZ56Y4F6FPQ'
	},
	mainAddress: 'TA2FRULNSAM4LRIT5UIX56VGDJP5OZ56Y4F6FPQ'
};

export const mainAccountInfo = {
	...accountInfo,
	accountType: 'main',
	supplementalKeys: {
		...accountInfo.supplementalKeys,
		linked: 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI'
	},
	linkedAddress: 'TCEUGLPCMO5Y72EEISSNUKGTMCN5RO4PVYMK5FI'
};
