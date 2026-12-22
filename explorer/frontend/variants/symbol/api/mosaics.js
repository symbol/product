import { getRootNamespaceName } from '@/app/utils/common';
import {
	createApiUrl,
	createPage,
	createSearchCriteria,
	createSearchURL,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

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

/**
 * Fetches the mosaic info.
 * @param {string} id - The mosaic ID or alias name.
 * @returns {Promise<MosaicInfo|null>} The mosaic info, null when the ID or alias is invalid or not found.
 */
export const fetchMosaicInfo = createTryFetchInfoFunction(async id => {
	const mosaic = await makeRequest(createApiUrl(`mosaic/${id}`));

	return mosaicInfoFromDTO(mosaic);
});

/**
 * Maps the mosaic info from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {MosaicInfo} The mapped mosaic info.
 */
export const mosaicInfoFromDTO = data => {
	const namespaceName = data.aliasNames[0] ?? null;

	return {
		id: data.id,
		name: namespaceName ?? data.id,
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
		isRevokable: data.revokable,
		namespaceName,
		rootNamespaceName: namespaceName && getRootNamespaceName(namespaceName),
		// Symbol expiry is the mosaic's own, so the progress bar starts at the mosaic registration.
		namespaceRegistrationHeight: data.mosaicRegisteredHeight,
		// Symbol mosaics have no description.
		description: null,
		// Symbol mosaics have no levy.
		levy: null
	};
};
