import { addressFromRaw, isRawAddressAlias } from './account';
import { isRawTokenIdAlias } from './token';
import { AliasTypeMessage } from '../constants';
import { utils } from 'symbol-sdk';
import { generateNamespaceId } from 'symbol-sdk/symbol';

const { hexToUint8, uint8ToHex } = utils;

/** @typedef {import('../types/Namespace').Namespace} Namespace */
/** @typedef {import('../types/Namespace').AliasLocator} AliasLocator */
/** @typedef {import('../types/Namespace').NamespaceDTO} NamespaceDTO */
/** @typedef {import('../types/Transaction').TransactionLocation} TransactionLocation */

/**
 * Generates the namespace id from a given namespace name.
 * @param {string} namespaceName - The namespace name.
 * @returns {string} The namespace id
 */
export const namespaceIdFromName = namespaceName => {
	const namespaceLevels = namespaceName.split('.');

	return namespaceLevels
		.reduce((parentNamespaceId, namespaceLevelName) => generateNamespaceId(namespaceLevelName, parentNamespaceId), 0n)
		.toString(16)
		.toUpperCase();
};

/**
 * Decode raw namespace id.
 * @param {string} rawNamespaceId - The raw namespace id.
 * @returns {string} The namespace id
 */
export const namespaceIdFromRaw = rawNamespaceId => {
	const relevantPart = rawNamespaceId.substr(2, 16);

	return uint8ToHex(hexToUint8(relevantPart).reverse());
};

/**
 * Creates the key of an alias used at a transaction location.
 * The link of a namespace can change over time, so the key includes the location.
 * @param {AliasLocator} aliasLocator - The alias with transaction location.
 * @returns {string} The alias locator key.
 */
export const createAliasLocatorKey = aliasLocator => {
	const { namespaceId, location } = aliasLocator;

	if (!location)
		return namespaceId;

	return `${namespaceId}:${location.height}:${location.primaryId}:${location.secondaryId}`;
};

/**
 * Converts a raw address to a Symbol address. An alias is replaced with the address it was resolved to,
 * or encoded as is when it has no resolved address.
 * @param {string} rawAddress - The raw address (an address or an alias).
 * @param {object.<string, string>} resolvedAddresses - The alias locator key to account address map.
 * @param {TransactionLocation} [location] - The location of the transaction where the address is used.
 * @returns {string} The Symbol address.
 */
export const resolvedAddressFromRaw = (rawAddress, resolvedAddresses, location) => {
	if (!isRawAddressAlias(rawAddress))
		return addressFromRaw(rawAddress);

	const aliasLocatorKey = createAliasLocatorKey({ namespaceId: namespaceIdFromRaw(rawAddress), location });

	return resolvedAddresses[aliasLocatorKey] ?? addressFromRaw(rawAddress);
};

/**
 * Replaces a token id alias with the token id it was resolved to. A token id that is not an alias,
 * or an alias with no resolved token id, is returned as is.
 * @param {string} rawTokenId - The raw token id (a token id or an alias).
 * @param {object.<string, string>} resolvedTokenIds - The alias locator key to token id map.
 * @param {TransactionLocation} [location] - The location of the transaction where the token id is used.
 * @returns {string} The token id.
 */
export const resolvedTokenIdFromRaw = (rawTokenId, resolvedTokenIds, location) => {
	if (!isRawTokenIdAlias(rawTokenId))
		return rawTokenId;

	const aliasLocatorKey = createAliasLocatorKey({ namespaceId: rawTokenId, location });

	return resolvedTokenIds[aliasLocatorKey] ?? rawTokenId;
};

/**
 * Formats the namespace DTO to a namespace object.
 * @param {NamespaceDTO} namespaceDTO - The namespace DTO.
 * @param {object.<string, string>} namespaceNames - The namespace names map.
 * @returns {Namespace} The namespace object.
 */
export const namespaceFromDTO = (namespaceDTO, namespaceNames) => {
	const { namespace } = namespaceDTO;

	return {
		id: namespace.level2 || namespace.level1 || namespace.level0,
		name:
            namespaceNames[namespace.level0] +
            (namespace.level1 ? `.${namespaceNames[namespace.level1]}` : '') +
            (namespace.level2 ? `.${namespaceNames[namespace.level2]}` : ''),
		aliasType: AliasTypeMessage[namespace.alias.type],
		linkedTokenId: namespace.alias.mosaicId 
			? namespace.alias.mosaicId 
			: null,
		linkedAddress: namespace.alias.address
			? addressFromRaw(namespace.alias.address) 
			: null,
		startHeight: parseInt(namespace.startHeight),
		endHeight: parseInt(namespace.endHeight),
		creator: addressFromRaw(namespace.ownerAddress)
	};
};
