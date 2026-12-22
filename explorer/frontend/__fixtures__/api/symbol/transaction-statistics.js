// Captured from Explorer REST on Symbol testnet on 2026-12-10.
// The range responses cover shorter windows than the adapter requests. The request URLs are tested separately.
export const transactionStatisticsResponse = {
	averagePerBlock: 0.0,
	last24Hours: 36,
	last30Days: 3683,
	total: 4943823
};

export const dailyTransactionChartResponse = {
	data: [
		{ period: '2026-12-01', totalTransactions: 68 },
		{ period: '2026-12-02', totalTransactions: 44 },
		{ period: '2026-12-03', totalTransactions: 72 },
		{ period: '2026-12-04', totalTransactions: 77 },
		{ period: '2026-12-05', totalTransactions: 29 },
		{ period: '2026-12-06', totalTransactions: 39 },
		{ period: '2026-12-07', totalTransactions: 55 },
		{ period: '2026-12-08', totalTransactions: 67 },
		{ period: '2026-12-09', totalTransactions: 16 },
		{ period: '2026-12-10', totalTransactions: 0 }
	],
	periodType: 'day'
};

export const monthlyTransactionChartResponse = {
	data: [
		{ period: '2026-07', totalTransactions: 2818 },
		{ period: '2026-08', totalTransactions: 4360 },
		{ period: '2026-09', totalTransactions: 4813 },
		{ period: '2026-10', totalTransactions: 4311 },
		{ period: '2026-11', totalTransactions: 2260 },
		{ period: '2026-12', totalTransactions: 467 }
	],
	periodType: 'month'
};

export const blockTransactionChartResponse = [
	{
		beneficiaryAddress: 'TB6MUGSG3XK5DRBUD2QDGL7MCDVPAX5JTZJ2OBI',
		blockReward: 99.495056,
		difficulty: 13447598319458,
		harvester: 'TAAJG74NKX4CBSHLHMFVGINVYAQ26FEYKTHUYHI',
		hash: 'B488B2DFEBED1A42437C242A35275EC7DC58979E32DA83E6BA9643BB62EBFE69',
		height: 3964273,
		isFinalized: true,
		networkTimestamp: 129606984815,
		previousHash: '730681801013790EB2EBB86C28C5897634FB58ED19C40086FA4210828D6F9418',
		statementCount: 1,
		timestamp: '2026-12-09 23:04:11',
		topLevelTransactions: 0,
		totalFees: 0.0,
		totalTransactions: 0
	},
	{
		beneficiaryAddress: 'TABPJILR7EUXQ3WCEG5SHK3OXBBPF4AN656LKGY',
		blockReward: 99.495056,
		difficulty: 13418333306044,
		harvester: 'TABPJILR7EUXQ3WCEG5SHK3OXBBPF4AN656LKGY',
		hash: '730681801013790EB2EBB86C28C5897634FB58ED19C40086FA4210828D6F9418',
		height: 3964272,
		isFinalized: true,
		networkTimestamp: 129606952359,
		previousHash: '5C8807AAC16BC33FBF7CD021410AABC0B2B0FAAA4C6B81F18CDDB54123ADC390',
		statementCount: 1,
		timestamp: '2026-12-09 23:03:39',
		topLevelTransactions: 2,
		totalFees: 0.08,
		totalTransactions: 6
	},
	{
		beneficiaryAddress: 'TD3HN3RA7MRNQL54A7BWN2BCESLAPYHQVRZLAMI',
		blockReward: 99.495056,
		difficulty: 13307543256346,
		harvester: 'TD3HN3RA7MRNQL54A7BWN2BCESLAPYHQVRZLAMI',
		hash: '5C8807AAC16BC33FBF7CD021410AABC0B2B0FAAA4C6B81F18CDDB54123ADC390',
		height: 3964271,
		isFinalized: true,
		networkTimestamp: 129606933311,
		previousHash: '96256E161A45F66529F57E34BD66A6428AD8DB529D625EAF9241F34FD0B2D5F1',
		statementCount: 1,
		timestamp: '2026-12-09 23:03:20',
		topLevelTransactions: 0,
		totalFees: 0.0,
		totalTransactions: 0
	}
];
