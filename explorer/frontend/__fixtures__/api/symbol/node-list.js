// Explorer REST response shape. Peer node values are from the 2026-12-02 testnet Nodewatch capture.
// The API-only node is contract-based.
export const nodeListResponse = [
	{
		balance: 804048.972079,
		endpoint: 'https://testnet2.symbol-mikun.net:3001',
		finalizedHeight: 3941988,
		height: 3942008,
		isHealthy: true,
		isSslEnabled: true,
		mainPublicKey: 'D20C4BFCE4AA22D8C9FDC5952BA36F41EE2226241362A963223A077FB1942192',
		name: 'mikun_test2',
		nodePublicKey: '205037C8B7BAC22D2AEB1B26039F87C5293802CCFC006D74D5D99294DF548A39',
		restVersion: '2.5.2',
		roles: 3,
		version: '1.0.3.11'
	},
	{
		balance: 83.898027,
		endpoint: '',
		finalizedHeight: 3908592,
		height: 3908606,
		isHealthy: true,
		isSslEnabled: false,
		mainPublicKey: '119C3736D185D00AD0CA6101E21408F009FB49B410D3B7548509BD7F2B413D8E',
		name: '119C373',
		nodePublicKey: '0F0D0F3C30A8357F0BD7BADE741A839A9F3AB9D5DA369430C72A8B53ADFE9267',
		restVersion: '2.5.2',
		roles: 3,
		version: '1.0.3.11'
	},
	{
		balance: 0,
		endpoint: 'https://api-only-node.example:3001',
		finalizedHeight: 3941988,
		height: 3942008,
		isHealthy: true,
		isSslEnabled: true,
		mainPublicKey: 'E594C21357928A365767BDB75549A538B885BB961C7C10D7411F643DEED50A61',
		name: 'api-only-node',
		nodePublicKey: 'B31F709225F5737FEFA316DDC773C71341A6B29A360D9FE84FD4A824130C9DD1',
		restVersion: '2.5.2',
		roles: 2,
		version: '1.0.3.11'
	}
];
