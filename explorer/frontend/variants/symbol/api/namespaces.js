import { mosaicInfoFromDTO } from './mosaics';
import {
	createApiUrl,
	createPage,
	createSearchCriteria,
	createSearchURL,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

/** @typedef {import('../types/Namespace').NamespaceDetail} NamespaceDetail */
/** @typedef {import('../types/Namespace').NamespaceInfo} NamespaceInfo */

/**
 * @typedef {object} Page
 * @property {NamespaceInfo[]} data - The namespace list items.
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

	return createPage(namespaces, searchCriteria.pageNumber, namespaceInfoFromDTO);
};

/**
 * Fetches Symbol namespace detail from Explorer REST.
 * @param {string} id - The namespace ID or name.
 * @returns {Promise<NamespaceDetail|null>} The namespace detail.
 */
export const fetchNamespaceInfo = createTryFetchInfoFunction(async id => {
	const namespace = await makeRequest(createApiUrl(`namespace/${id}`));

	return namespaceDetailFromDTO(namespace);
});

/**
 * Maps the namespace info from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {NamespaceInfo} The mapped namespace info.
 */
const namespaceInfoFromDTO = data => ({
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
 * Maps the namespace detail from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {NamespaceDetail} The mapped namespace detail.
 */
const namespaceDetailFromDTO = data => ({
	...namespaceInfoFromDTO(data),
	// The shared page renders sub-namespace names as text.
	subNamespaces: data.subNamespaces.map(subNamespace => subNamespace.namespaceName),
	namespaceMosaics: data.namespaceMosaics.map(group => ({
		namespaceId: group.namespaceId,
		namespaceName: group.namespaceName,
		data: group.data.map(mosaicInfoFromDTO)
	}))
});
