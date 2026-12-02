import { stubAccounts, stubHarvestedBlocks } from './fixtures';
import { stubPage, stubValue } from './stub';
import { createApiUrl, createPage, createSearchCriteria, createSearchURL, makeRequest } from '@/app/utils/server';

/**
 * @typedef Page
 * @property {Array} data - the page data, an array of account list items.
 * @property {number} pageNumber - the page number.
 */

/**
 * Fetches the account page.
 * @param {object} [searchParams] - search parameters.
 * @returns {Promise<Page>} account page.
 */
export const fetchAccountPage = async searchParams => {
	const searchCriteria = createSearchCriteria(searchParams);
	const { isLatest, isActiveHarvesting, mosaic, ...filter } = searchCriteria.filter;
	searchCriteria.filter = filter;

	if (isLatest)
		filter.sort_field = 'height';
	if (isActiveHarvesting)
		filter.is_harvesting = true;

	if (mosaic) {
		filter.mosaic_id = mosaic;
		// Mosaic rich lists must be sorted by the selected mosaic's balance.
		filter.sort_field = 'balance';
	}

	const url = createSearchURL(createApiUrl('accounts'), searchCriteria);
	const accounts = await makeRequest(url);

	return createPage(accounts, searchCriteria.pageNumber, accountListItemFromDTO);
};

export const fetchAccountInfo = stubValue(stubAccounts[0]);
export const fetchAccountInfoByPublicKey = stubValue(stubAccounts[0]);
export const fetchAccountHarvestedBlockPage = stubPage(stubHarvestedBlocks);

/**
 * Maps the account list item from the DTO.
 * @param {object} data - raw data from response.
 * @returns {object} mapped account list item.
 */
const accountListItemFromDTO = data => ({
	address: data.address,
	publicKey: data.publicKey,
	accountType: data.accountType,
	description: data.description,
	balance: data.balance,
	mosaics: data.mosaics,
	namespaces: data.namespaces,
	importance: data.importance * 100,
	isMultisig: data.isMultisig,
	isHarvestingActive: data.isHarvestingActive
});
