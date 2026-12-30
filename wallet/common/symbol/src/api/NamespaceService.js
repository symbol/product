import {
	addressFromRaw,
	createAliasLocatorKey,
	createSearchUrl,
	namespaceFromDTO,
	namespaceIdFromRaw,
	nextCursorFromPageNumber,
	pageNumberFromCursor
} from '../utils';
import _ from 'lodash';
import { ApiError } from 'wallet-common-core';

/** @typedef {import('../types/Namespace').Namespace} Namespace */
/** @typedef {import('../types/Namespace').AliasLocator} AliasLocator */
/** @typedef {import('../types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('../types/SearchCriteria').PageSearchCriteria} PageSearchCriteria */
/**
 * @template T
 * @typedef {import('../types/SearchCriteria').Page<T>} Page
 */

export class NamespaceService {
	#makeRequest;

	constructor(options) {
		this.#makeRequest = options.makeRequest;
	}

	/**
	 * Fetches namespace list that is registered by a given account from the node.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {string} address - Requested account address.
	 * @param {PageSearchCriteria} [searchCriteria] - Search criteria.
	 * @returns {Promise<Page<Namespace>>} - The page of account namespaces.
	 */
	fetchAccountNamespaces = async (networkProperties, address, searchCriteria = {}) => {
		const { cursor = null, pageSize = 15, order } = searchCriteria;
		const pageNumber = pageNumberFromCursor(cursor);
		const endpoint = createSearchUrl(networkProperties.nodeUrl, '/namespaces', { pageNumber, pageSize, order }, {
			ownerAddress: address
		});
		const { data } = await this.#makeRequest(endpoint);
		const namespaces = data.map(el => el.namespace);
		const namespaceIds = namespaces
			.map(namespace => [namespace.level0, namespace.level1, namespace.level2])
			.flat()
			.filter(namespaceId => !!namespaceId);
		const namespaceNames = await this.fetchNamespaceNames(networkProperties, namespaceIds);

		const accountNamespaces = data.map(namespaceDTO => namespaceFromDTO(namespaceDTO, namespaceNames));

		return { data: accountNamespaces, nextCursor: nextCursorFromPageNumber(pageNumber, data.length, pageSize) };
	};

	/**
	 * Fetches token names for a given list of token ids from the node.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {string[]} tokenIds - Requested token ids.
	 * @returns {Promise<Record<string, string[]>>} - The token names map.
	 */
	fetchTokenNames = async (networkProperties, tokenIds) => {
		const endpoint = `${networkProperties.nodeUrl}/namespaces/mosaic/names`;
		const payload = {
			mosaicIds: tokenIds
		};
		const { mosaicNames } = await this.#makeRequest(endpoint, {
			method: 'POST',
			body: JSON.stringify(payload),
			headers: {
				'Content-Type': 'application/json'
			}
		});

		return _.chain(mosaicNames).keyBy('mosaicId').mapValues('names').value();
	};

	/**
	 * Fetches namespace names for a given list of namespace ids from the node.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {string[]} namespaceIds - Requested namespace ids.
	 * @returns {Promise<Record<string, string>>} - The namespace names map.
	 */
	fetchNamespaceNames = async (networkProperties, namespaceIds) => {
		const endpoint = `${networkProperties.nodeUrl}/namespaces/names`;
		const payload = {
			namespaceIds
		};
		const namespaceNames = await this.#makeRequest(endpoint, {
			method: 'POST',
			body: JSON.stringify(payload),
			headers: {
				'Content-Type': 'application/json'
			}
		});

		return _.chain(namespaceNames).keyBy('id').mapValues('name').value();
	};

	/**
	 * Fetches the namespace by id.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {string} namespaceId - Requested namespace id.
	 * @returns {Promise<Namespace>} - The namespace object.
	 */
	fetchNamespaceInfo = async (networkProperties, namespaceId) => {
		const endpoint = `${networkProperties.nodeUrl}/namespaces/${namespaceId}`;
		const namespaceDTO = await this.#makeRequest(endpoint);
		const namespaceNames = await this.fetchNamespaceNames(networkProperties, [namespaceId]);

		return namespaceFromDTO(namespaceDTO, namespaceNames);
	};

	/**
	 * Fetches the address linked to a namespace id. If the address alias contains transaction location where it was used,
	 * the resolution is done at that height and transaction index. Otherwise, the current linked address is fetched.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {AliasLocator[]} addressAliasLocators - The list of address aliases with transaction location.
	 * @returns {Promise<Record<string, string>>} - The resolved addresses map.
	 */
	resolveAddresses = async (networkProperties, addressAliasLocators) => {
		const resolutions = await Promise.all(addressAliasLocators.map(async aliasLocator => {
			try {
				const resolvedAddress = aliasLocator.location
					? await this.resolveAddressAtHeight(networkProperties, aliasLocator)
					: await this.resolveAddress(networkProperties, aliasLocator.namespaceId);

				return {
					key: createAliasLocatorKey(aliasLocator),
					value: resolvedAddress
				};
			} catch (error) {
				if (error.code === 'error_unknown_account_name') 
					return;
				else
					throw error;
			}
		}));

		return _.chain(_.compact(resolutions)).keyBy('key').mapValues('value').value();
	};

	/**
	 * Fetches the address linked to a namespace id at a given height.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {AliasLocator} aliasLocator - The address alias with transaction location.
	 * @returns {Promise<string>} - The resolved address.
	 */
	resolveAddressAtHeight = async (networkProperties, aliasLocator) => {
		const { namespaceId, location } = aliasLocator;
		const resolvedRawAddress = await this.#fetchResolvedValueAtHeight(
			networkProperties,
			'address',
			aliasLocator,
			namespaceIdFromRaw
		);

		if (!resolvedRawAddress) {
			throw new ApiError(
				`Failed to resolve address. Statement for ${namespaceId} not found at height ${location.height}`,
				'error_unknown_account_name'
			);
		}

		return addressFromRaw(resolvedRawAddress);
	};

	/**
	 * Fetches the address currently linked to a namespace id.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {string} namespaceId - Requested namespace id.
	 * @returns {Promise<string>} - The resolved address.
	 */
	resolveAddress = async (networkProperties, namespaceId) => {
		let namespace;

		try {
			namespace = await this.fetchNamespaceInfo(networkProperties, namespaceId);
		} catch (error) {
			if (error.code === 'error_fetch_not_found') {
				throw new ApiError(
					`Linked address for namespace ${namespaceId} not found. Namespace does not exist.`,
					'error_unknown_account_name'
				);
			} else {
				throw error;
			}
		}

		if (!namespace.linkedAddress) {
			throw new ApiError(
				`Linked address for namespace ${namespaceId} not found. No address alias found.`,
				'error_unknown_account_name'
			);
		}

		return namespace.linkedAddress;
	};

	/**
	 * Fetches the token ids linked to namespace ids. If the token alias contains transaction location where it was used,
	 * the resolution is done at that height and transaction index. Otherwise, the current linked token id is fetched.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {AliasLocator[]} tokenAliasLocators - The list of token aliases with transaction location.
	 * @returns {Promise<Record<string, string>>} - The resolved token ids map.
	 */
	resolveTokenIds = async (networkProperties, tokenAliasLocators) => {
		const resolutions = await Promise.all(tokenAliasLocators.map(async aliasLocator => ({
			key: createAliasLocatorKey(aliasLocator),
			value: aliasLocator.location
				? await this.#fetchResolvedValueAtHeight(networkProperties, 'mosaic', aliasLocator, unresolved => unresolved)
				: await this.#fetchLinkedTokenId(networkProperties, aliasLocator.namespaceId)
		})));

		return _.chain(resolutions).filter('value').keyBy('key').mapValues('value').value();
	};

	/**
	 * Fetches the value an alias was resolved to at a transaction location from the resolution statements of the block.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {'address' | 'mosaic'} statementType - The resolution statement type.
	 * @param {AliasLocator} aliasLocator - The alias with transaction location.
	 * @param {function(string): string} namespaceIdFromUnresolved - The unresolved statement value to namespace id mapper function.
	 * @returns {Promise<string | null>} - The resolved raw value, or null when the block has no resolution for the alias.
	 */
	#fetchResolvedValueAtHeight = async (networkProperties, statementType, aliasLocator, namespaceIdFromUnresolved) => {
		const { namespaceId, location } = aliasLocator;
		const endpoint = `${networkProperties.nodeUrl}/statements/resolutions/${statementType}?height=${location.height}&pageSize=100`;
		const { data } = await this.#makeRequest(endpoint);
		const resolutionStatement = data.find(statement => namespaceIdFromUnresolved(statement.statement.unresolved) === namespaceId);

		if (!resolutionStatement)
			return null;

		const isReceiptSourceLessThanEqual = (lhs, rhs) =>
			lhs.primaryId < rhs.primaryId || (lhs.primaryId === rhs.primaryId && lhs.secondaryId <= rhs.secondaryId);

		for (let i = resolutionStatement.statement.resolutionEntries.length - 1; 0 <= i; --i) {
			const resolutionEntry = resolutionStatement.statement.resolutionEntries[i];
			const { source } = resolutionEntry;

			if (isReceiptSourceLessThanEqual(source, location))
				return resolutionEntry.resolved;
		}

		return null;
	};

	/**
	 * Fetches the token id currently linked to a namespace id, treating a namespace unknown to the network as having none.
	 * @param {NetworkProperties} networkProperties - Network properties.
	 * @param {string} namespaceId - Requested namespace id.
	 * @returns {Promise<string | null>} - The linked token id, or null when the namespace has no linked token.
	 */
	#fetchLinkedTokenId = async (networkProperties, namespaceId) => {
		try {
			const namespace = await this.fetchNamespaceInfo(networkProperties, namespaceId);

			return namespace.linkedTokenId;
		} catch (error) {
			if (error.code === 'error_fetch_not_found')
				return null;

			throw error;
		}
	};
}
