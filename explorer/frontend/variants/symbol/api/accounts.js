import { REWARD_TYPE } from '@/app/constants';
import {
	createApiUrl,
	createPage,
	createSearchCriteria,
	createSearchURL,
	createTryFetchInfoFunction,
	makeRequest
} from '@/app/utils/server';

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

/**
 * Fetches the account info by address.
 * @param {string} address - requested account address.
 * @returns {Promise<object>} account info, or null for an invalid or unknown address.
 */
export const fetchAccountInfo = createTryFetchInfoFunction(async address => {
	const query = new URLSearchParams({ address });
	const accountInfo = await makeRequest(createApiUrl(`account?${query}`));

	return accountInfoFromDTO(accountInfo);
});

/**
 * Fetches the account info by public key.
 * @param {string} publicKey - requested account public key.
 * @returns {Promise<object>} account info, or null for an invalid or unknown public key.
 */
export const fetchAccountInfoByPublicKey = createTryFetchInfoFunction(async publicKey => {
	const query = new URLSearchParams({ publicKey });
	const accountInfo = await makeRequest(createApiUrl(`account?${query}`));

	return accountInfoFromDTO(accountInfo);
});

/**
 * Fetches the account harvested block page.
 * @param {object} searchParams - search parameters, including the account "address".
 * @returns {Promise<Page>} harvested block page.
 */
export const fetchAccountHarvestedBlockPage = async searchParams => {
	const searchCriteria = createSearchCriteria(searchParams);
	const url = createSearchURL(createApiUrl('account/harvests'), searchCriteria);
	const harvests = await makeRequest(url);

	return createPage(harvests, searchCriteria.pageNumber, harvestedBlockFromDTO);
};

/**
 * Maps the account detail DTO to the shared account page fields.
 * @param {object} data - raw data from response.
 * @returns {object} mapped account info.
 */
const accountInfoFromDTO = data => ({
	address: data.address,
	publicKey: data.publicKey,
	accountType: data.accountType,
	description: data.description,
	namespaces: data.namespaces,
	balance: data.balance,
	importance: data.importance * 100,
	isHarvestingActive: data.isHarvestingActive,
	mosaics: data.mosaics,
	supplementalKeys: data.supplementalKeys,
	linkedAddress: data.accountType === 'main' ? data.supplementalKeys.linked : null,
	mainAddress: data.accountType === 'remote' ? data.supplementalKeys.linked : null,
	votingKeys: data.votingKeys,
	importanceHistory: data.importanceHistory,
	isMultisig: data.isMultisig,
	cosignatories: data.cosignatories,
	cosignatoryOf: data.cosignatoryOf,
	height: data.height,
	harvestedBlocks: data.harvestedBlocks,
	harvestedFees: data.harvestedFees,
	minCosignatories: data.minCosignatories,
	minRemoval: data.minRemoval
});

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

/**
 * Maps the harvested block from the harvest DTO.
 * @param {object} data - raw data from response.
 * @returns {object} mapped harvested block.
 */
const harvestedBlockFromDTO = data => ({
	height: data.height,
	timestamp: data.timestamp,
	amount: data.amount,
	type: REWARD_TYPE.HARVESTING
});
