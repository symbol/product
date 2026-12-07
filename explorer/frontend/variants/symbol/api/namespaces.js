import { stubNamespaces } from './fixtures';
import { stubValue } from './stub';
import { createApiUrl, createPage, createSearchCriteria, createSearchURL, makeRequest } from '@/app/utils/server';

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

export const fetchNamespaceInfo = stubValue(stubNamespaces[0]);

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
