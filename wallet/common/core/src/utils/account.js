/** @typedef {import('../types/Account').PublicAccount} PublicAccount */
/** @typedef {import('../types/Account').WalletAccount} WalletAccount */

export const getAccountWithoutPrivateKey = account => {
	/* eslint-disable no-unused-vars */
	const { privateKey, ...accountWithoutPrivateKey } = account;

	return accountWithoutPrivateKey;
};

/**
 * Creates the wallet account from a given public account. Only the public account fields are copied.
 * @param {PublicAccount} publicAccount - The public account.
 * @param {string} name - The account name.
 * @returns {WalletAccount} The wallet account.
 */
export const walletAccountFromPublicAccount = (publicAccount, name) => {
	const { address, publicKey, networkIdentifier, accountType, index } = publicAccount;
	const walletAccount = {
		address,
		publicKey,
		networkIdentifier,
		accountType,
		name
	};

	if (index !== undefined)
		walletAccount.index = index;

	return walletAccount;
};
