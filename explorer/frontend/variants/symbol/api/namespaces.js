import { mosaicInfoFromDTO } from './mosaics';
import {
	createApiUrl,
	createPage,
	createSearchCriteria,
	createSearchURL,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

/** @typedef {import('../types/Namespace').NamespaceInfo} NamespaceInfo */
/** @typedef {import('../types/Namespace').NamespaceListItem} NamespaceListItem */

/**
 * @typedef {object} Page
 * @property {NamespaceListItem[]} data - The namespace list items.
 * @property {number} pageNumber - The page number.
 */

/**
 * Fetches a Symbol namespace page from Explorer REST.
 * @param {object} [searchParams] - Search parameters.
 * @returns {Promise<Page>} The namespace page.
 */
export const fetchNamespacePage = async searchParams => {
	const searchCriteria = createSearchCriteria(searchParams);
	const url = createSearchURL(createApiUrl('namespaces'), searchCriteria);
	const namespaces = await makeRequest(url);

	return createPage(namespaces, searchCriteria.pageNumber, namespaceListItemFromDTO);
};

/**
 * Fetches Symbol namespace info from Explorer REST.
 * @param {string} id - The namespace ID or name.
 * @returns {Promise<NamespaceInfo|null>} The namespace info.
 */
export const fetchNamespaceInfo = createTryFetchInfoFunction(async id => {
	const namespace = await makeRequest(createApiUrl(`namespace/${id}`));

	return namespaceInfoFromDTO(namespace);
});

/**
 * Maps the namespace list item from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {NamespaceListItem} The mapped namespace list item.
 */
const namespaceListItemFromDTO = data => ({
	name: data.namespaceName,
	id: data.id,
	creator: data.owner,
	subNamespaceCount: data.subNamespaceCount,
	registrationTimestamp: data.registeredTimestamp,
	registrationHeight: data.registeredHeight,
	expirationHeight: data.expirationHeight,
	isUnlimitedDuration: !data.expirationHeight
});

/**
 * Maps the namespace info from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {NamespaceInfo} The mapped namespace info.
 */
const namespaceInfoFromDTO = data => ({
	...namespaceListItemFromDTO(data),
	// The shared page renders sub-namespace names as text.
	subNamespaces: data.subNamespaces.map(subNamespace => subNamespace.namespaceName),
	namespaceMosaics: data.namespaceMosaics.map(group => ({
		namespaceId: group.namespaceId,
		namespaceName: group.namespaceName,
		data: group.data.map(mosaicInfoFromDTO)
	}))
});
