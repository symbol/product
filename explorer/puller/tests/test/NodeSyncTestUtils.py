def create_peer_node_list():
	"""Returns Nodewatch testnet peer samples from the Symbol node list frontend fixture."""

	return [
		{
			'balance': 804048.972079,
			'endpoint': 'https://testnet2.symbol-mikun.net:3001',
			'finalizedEpoch': 5476,
			'finalizedHash': '442D78DEACEBC094FA3BFD477D9959977D15B4DBD89DF922C17A78E1F40E4C3C',
			'finalizedHeight': 3941988,
			'finalizedPoint': 43,
			'geoLocation': None,
			'height': 3942008,
			'isHealthy': True,
			'isSslEnabled': True,
			'mainPublicKey': 'D20C4BFCE4AA22D8C9FDC5952BA36F41EE2226241362A963223A077FB1942192',
			'name': 'mikun_test2',
			'nodePublicKey': '205037C8B7BAC22D2AEB1B26039F87C5293802CCFC006D74D5D99294DF548A39',
			'restVersion': '2.5.2',
			'roles': 3,
			'version': '1.0.3.11'
		},
		{
			'balance': 83.898027,
			'endpoint': '',
			'finalizedEpoch': 5430,
			'finalizedHash': 'BA484FD71340057F311191A3DD6DBA85599EE8BAED35AA4A843A9642DB68C384',
			'finalizedHeight': 3908592,
			'finalizedPoint': 26,
			'geoLocation': None,
			'height': 3908606,
			'isHealthy': True,
			'isSslEnabled': False,
			'mainPublicKey': '119C3736D185D00AD0CA6101E21408F009FB49B410D3B7548509BD7F2B413D8E',
			'name': '119C373',
			'nodePublicKey': '0F0D0F3C30A8357F0BD7BADE741A839A9F3AB9D5DA369430C72A8B53ADFE9267',
			'restVersion': '2.5.2',
			'roles': 3,
			'version': '1.0.3.11'
		}
	]


def create_api_node_list():
	"""Returns the contract-based API-only sample from the Symbol node list frontend fixture."""

	return [{
		'balance': 0,
		'endpoint': 'https://api-only-node.example:3001',
		'finalizedEpoch': 5476,
		'finalizedHash': '442D78DEACEBC094FA3BFD477D9959977D15B4DBD89DF922C17A78E1F40E4C3C',
		'finalizedHeight': 3941988,
		'finalizedPoint': 43,
		'geoLocation': None,
		'height': 3942008,
		'isHealthy': True,
		'isSslEnabled': True,
		'mainPublicKey': 'E594C21357928A365767BDB75549A538B885BB961C7C10D7411F643DEED50A61',
		'name': 'api-only-node',
		'nodePublicKey': 'B31F709225F5737FEFA316DDC773C71341A6B29A360D9FE84FD4A824130C9DD1',
		'restVersion': '2.5.2',
		'roles': 2,
		'version': '1.0.3.11'
	}]
