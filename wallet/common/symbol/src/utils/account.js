import { NetworkIdentifier } from '../constants';
import { PrivateKey, PublicKey } from 'symbol-sdk';
import { Address, Network, SymbolFacade } from 'symbol-sdk/symbol';

/** @typedef {import('../types/Account').KeyPair} KeyPair */
/** @typedef {import('../types/Account').PublicAccount} PublicAccount */
/** @typedef {import('../types/Account').PrivateAccount} PrivateAccount */
/** @typedef {import('../types/Account').WalletAccount} WalletAccount */

/**
 * Normalizes a Symbol address by ensuring it follows the uppercase convention without dashes.
 * @param {string} address - The address to normalize.
 * @returns {string} The normalized address.
 */
export const normalizeAddress = address => {
	if (typeof address !== 'string')
		throw new TypeError('Expected address to be a string value');
	
	return address.replace(/-/g, '').toUpperCase();
};

/**
 * Generates a key pair consisting of a private key and a public key.
 * @returns {KeyPair} An object containing the generated private key and public key.
 */
export const generateKeyPair = () => {
	const privateKey = PrivateKey.random();
	const keyPair = new SymbolFacade.KeyPair(privateKey);

	return {
		privateKey: privateKey.toString(),
		publicKey: keyPair.publicKey.toString()
	};
};

/**
 * Get the account address from a given private key.
 * @param {string} privateKey - The private key.
 * @param {string} networkIdentifier - The network identifier.
 * @returns {string} The account address.
 */
export const addressFromPrivateKey = (privateKey, networkIdentifier) => {
	return publicAccountFromPrivateKey(privateKey, networkIdentifier).address;
};

/**
 * Get the account address from a given public key.
 * @param {string} publicKey - The public key.
 * @param {string} networkIdentifier - The network identifier.
 * @returns {string} The account address.
 */
export const addressFromPublicKey = (publicKey, networkIdentifier) => {
	return publicAccountFromPublicKey(publicKey, networkIdentifier).address;
};

/**
 * Creates the public account from a given public key.
 * @param {string} publicKey - The public key.
 * @param {string} networkIdentifier - The network identifier.
 * @param {string} [accountType] - The account type (optional).
 * @param {number} [index] - The account index (optional).
 * @returns {PublicAccount} The public account.
 */
export const publicAccountFromPublicKey = (publicKey, networkIdentifier, accountType, index) => {
	const facade = new SymbolFacade(networkIdentifier);
	const _publicKey = new PublicKey(publicKey);
	const address = facade.network.publicKeyToAddress(_publicKey);

	const account = {
		address: address.toString(),
		publicKey,
		networkIdentifier
	};

	if (index !== null && index !== undefined)
		account.index = index;

	if (accountType)
		account.accountType = accountType;

	return account;
};

/**
 * Creates the public account from a given private key.
 * @param {string} privateKey - The private key.
 * @param {string} networkIdentifier - The network identifier.
 * @param {string} [accountType] - The account type (optional).
 * @param {number} [index] - The account index (optional).
 * @returns {PublicAccount} The public account.
 */
export const publicAccountFromPrivateKey = (privateKey, networkIdentifier, accountType, index) => {
	const _privateKey = new PrivateKey(privateKey);
	const keyPair = new SymbolFacade.KeyPair(_privateKey);
	const publicKey = keyPair.publicKey.toString();

	return publicAccountFromPublicKey(publicKey, networkIdentifier, accountType, index);
};

/**
 * Creates a wallet storage account object. This object includes the private key.
 * @param {string} privateKey - The private key.
 * @param {string} networkIdentifier - The network identifier.
 * @param {string} [accountType] - The account type (optional).
 * @param {number} [index] - The account index (optional).
 * @returns {PrivateAccount} The wallet storage account object.
 */
export const createPrivateAccount = (privateKey, networkIdentifier, accountType, index) => {
	const publicAccount = publicAccountFromPrivateKey(privateKey, networkIdentifier, accountType, index);

	return {
		...publicAccount,
		privateKey
	};
};

/**
 * Creates a wallet account object.
 * @param {string} privateKey - The private key.
 * @param {string} networkIdentifier - The network identifier.
 * @param {string} name - The account name.
 * @param {string} accountType - The account type.
 * @param {number} [index] - The account index.
 * @returns {WalletAccount} The wallet account object.
 */
export const createWalletAccount = (privateKey, networkIdentifier, name, accountType, index) => {
	const publicAccount = publicAccountFromPrivateKey(privateKey, networkIdentifier, accountType, index);

	return {
		...publicAccount,
		name,
		accountType
	};
};

/**
 * Checks if a given string is a valid private key.
 * @param {string} stringToTest - The string to test.
 * @returns {boolean} A boolean indicating if the string is a valid private key.
 */
export const isPrivateKey = stringToTest => {
	if (typeof stringToTest !== 'string')
		return false;

	try {
		new PrivateKey(stringToTest);
		
		return true;
	} catch {
		return false;
	}
};

/**
 * Checks if a given string is a valid public key.
 * @param {string} stringToTest - The string to test.
 * @returns {boolean} A boolean indicating if the string is a valid public key.
 */
export const isPublicKey = stringToTest => {
	if (typeof stringToTest !== 'string')
		return false;

	try {
		new PublicKey(stringToTest);
		
		return true;
	} catch {
		return false;
	}
};

/**
 * Checks if a given string is a valid Symbol address.
 * @param {string} address - The address to test.
 * @param {string} [networkIdentifier] - The network identifier (optional).
 * @returns {boolean} A boolean indicating if the string is a valid Symbol address.
 */
export const isSymbolAddress = (address, networkIdentifier) => {
	if (typeof address !== 'string') 
		return false;

	const networkMap = {
		[NetworkIdentifier.MAIN_NET]: Network.MAINNET,
		[NetworkIdentifier.TEST_NET]: Network.TESTNET
	};
	
	if (networkIdentifier) {
		const isValidNetworkAddress = networkMap[networkIdentifier]?.isValidAddressString(address);
		
		return isValidNetworkAddress || false;
	}

	const isValidMainnetAddress = Network.MAINNET.isValidAddressString(address);
	const isValidTestnetAddress = Network.TESTNET.isValidAddressString(address);

	return isValidMainnetAddress || isValidTestnetAddress;
};

/**
 * Converts a raw address to a Symbol address.
 * @param {string} rawAddress - The raw address.
 * @returns {string} The Symbol address.
 */
export const addressFromRaw = rawAddress => {
	return new Address(Buffer.from(rawAddress, 'hex')).toString();
};

/**
 * Checks if a raw address is an alias (a namespace id in place of an address).
 * @param {string} rawAddress - The raw address.
 * @returns {boolean} A boolean indicating if the raw address is an alias.
 */
export const isRawAddressAlias = rawAddress => {
	return new Address(Buffer.from(rawAddress, 'hex')).isAlias();
};
