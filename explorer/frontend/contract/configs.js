/** @typedef {import('@/contract/types/Contract').RequiredModule} RequiredModule */

/**
 * Required list of configs expected for each variant.
 * Component, pages and other customization configs.
 * @type {RequiredModule[]}
 */
export const requiredConfigs = [
	{
		path: 'config/account-info-page-config',
		exportName: 'accountInfoPageConfig',
		typeName: 'AccountInfoPageConfig'
	},
	{
		path: 'config/block-info-page-config',
		exportName: 'blockInfoPageConfig',
		typeName: 'BlockInfoPageConfig'
	},
	{
		path: 'config/block-list-page-config',
		exportName: 'blockListPageConfig',
		typeName: 'BlockListPageConfig'
	},
	{
		path: 'config/home-page-config',
		exportName: 'homePageConfig',
		typeName: 'HomePageConfig'
	},
	{
		path: 'config/mosaic-info-page-config',
		exportName: 'mosaicInfoPageConfig',
		typeName: 'MosaicInfoPageConfig'
	},
	{
		path: 'config/transaction-info-page-config',
		exportName: 'transactionInfoPageConfig',
		typeName: 'TransactionInfoPageConfig'
	},
	{
		path: 'config/value-message-config',
		exportName: 'valueMessageConfig',
		typeName: 'ValueMessageConfig'
	}
];
