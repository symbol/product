/** @typedef {import('@/app/types/Wallet').WalletController} WalletController */

/**
 * Returns a validator that checks whether the account private key is not already in the wallet.
 * @param {WalletController} walletController - The wallet controller instance.
 * @returns {(value: string) => string|undefined} Validator function.
 */
export const validateUniqueAccountPrivateKey = walletController => value => {
	const privateKey = value.trim();

	if (walletController.hasAccountByPrivateKey(privateKey, walletController.networkIdentifier))
		return 'errorMessage_accountAlreadyExists';
};
