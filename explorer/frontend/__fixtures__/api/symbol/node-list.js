// REST /api/symbol/nodes response. Items 1-2 reuse values captured from testnet Nodewatch on
// 2026-12-02; item 3 is contract-based (no API-only node was available).
export const nodeListResponse = [
	{
		mainPublicKey: 'D20C4BFCE4AA22D8C9FDC5952BA36F41EE2226241362A963223A077FB1942192',
		nodePublicKey: '205037C8B7BAC22D2AEB1B26039F87C5293802CCFC006D74D5D99294DF548A39',
		endpoint: 'https://testnet2.symbol-mikun.net:3001',
		name: 'mikun_test2',
		version: '1.0.3.11',
		height: 3942008,
		finalizedHeight: 3941988,
		balance: 804048.972079,
		roles: 3,
		isHealthy: true,
		isSslEnabled: true,
		restVersion: '2.5.2'
	},
	{
		mainPublicKey: '119C3736D185D00AD0CA6101E21408F009FB49B410D3B7548509BD7F2B413D8E',
		nodePublicKey: '0F0D0F3C30A8357F0BD7BADE741A839A9F3AB9D5DA369430C72A8B53ADFE9267',
		endpoint: '',
		name: '119C373',
		version: '1.0.3.11',
		height: 3908606,
		finalizedHeight: 3908592,
		balance: 83.898027,
		roles: 3,
		isHealthy: true,
		isSslEnabled: false,
		restVersion: '2.5.2'
	},
	{
		mainPublicKey: 'E594C21357928A365767BDB75549A538B885BB961C7C10D7411F643DEED50A61',
		nodePublicKey: null,
		endpoint: 'https://api-only-node.example:3001',
		name: 'api-only-node',
		version: '1.0.3.11',
		height: 3942008,
		finalizedHeight: 3941988,
		balance: 0,
		roles: 2,
		isHealthy: null,
		isSslEnabled: null,
		restVersion: null
	}
];
