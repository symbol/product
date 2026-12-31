/** @typedef {import('@/contract/types/Contract').RequiredModule} RequiredModule */

/**
 * Required list of components expected for each variant.
 * @type {RequiredModule[]}
 */
export const requiredComponents = [
	{
		path: 'DocumentHead',
		exportName: 'DocumentHead'
	},
	{
		path: 'components/PageLoadingLogo',
		exportName: 'PageLoadingLogo'
	}
];
