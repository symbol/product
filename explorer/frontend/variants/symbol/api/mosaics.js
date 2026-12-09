import { stubMosaics } from './fixtures';
import { stubValue } from './stub';
import { createApiUrl, createPage, createSearchCriteria, createSearchURL, makeRequest } from '@/app/utils/server';

/** @typedef {import('../types/Mosaic').MosaicInfo} MosaicInfo */

/**
 * @typedef {object} Page
 * @property {MosaicInfo[]} data - The mosaic list items.
 * @property {number} pageNumber - The page number.
 */

/**
 * Fetches the mosaic page.
 * @param {object} [searchParams] - Search parameters.
 * @returns {Promise<Page>} The mosaic page.
 */
export const fetchMosaicPage = async searchParams => {
	const searchCriteria = createSearchCriteria(searchParams);
	const url = createSearchURL(createApiUrl('mosaics'), searchCriteria);
	const mosaics = await makeRequest(url);

	return createPage(mosaics, searchCriteria.pageNumber, mosaicInfoFromDTO);
};

export const fetchMosaicInfo = stubValue(stubMosaics[0]);

/**
 * Maps the mosaic info from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {MosaicInfo} The mapped mosaic info.
 */
export const mosaicInfoFromDTO = data => ({
	id: data.id,
	name: data.aliasNames[0] ?? data.id,
	creator: data.creator,
	divisibility: data.divisibility,
	supply: data.totalSupply,
	registrationHeight: data.mosaicRegisteredHeight,
	registrationTimestamp: data.mosaicRegisteredTimestamp,
	// Symbol expiry belongs to the mosaic itself.
	namespaceExpirationHeight: data.mosaicExpirationHeight,
	isUnlimitedDuration: data.unlimitedDuration,
	isSupplyMutable: data.supplyMutable,
	isTransferable: data.transferable,
	isRestrictable: data.restrictable,
	isRevokable: data.revokable
});
