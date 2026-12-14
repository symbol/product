import { getAvailableBalance } from '@/app/utils';

/** @typedef {import('@/app/types/Token').Token} Token */

/**
 * Calculates the available balance for the selected token.
 * @param {Token|null} selectedToken - The selected token.
 * @param {string|null} nativeTokenId - The native currency token ID.
 * @param {string|null} reservedFeeAmount - The fee amount that must stay on the account.
 * @returns {string} The available balance.
 */
export const calculateTokenAvailableBalance = (selectedToken, nativeTokenId, reservedFeeAmount) => {
	if (!selectedToken?.id || !selectedToken?.amount)
		return '0';

	if (!reservedFeeAmount)
		return selectedToken.amount;

	return getAvailableBalance(selectedToken, nativeTokenId, reservedFeeAmount);
};

/**
 * Filters tokens by expiration, removing expired tokens.
 * @param {Token[]} tokens - List of tokens.
 * @param {number} chainHeight - Current chain height.
 * @returns {Token[]} Filtered list of non-expired tokens.
 */
export const filterActiveTokens = (tokens, chainHeight) => 
	tokens.filter(token => token.endHeight > chainHeight || !token.duration);

/**
 * Gets the token price if it's the native currency.
 * @param {string|null} selectedTokenId - The selected token ID.
 * @param {string|null} nativeTokenId - The native currency token ID.
 * @param {number|null} price - The native currency price.
 * @returns {number|null} The price or null if not native currency.
 */
export const getSelectedTokenPrice = (selectedTokenId, nativeTokenId, price) => {
	const isNativeToken = selectedTokenId === nativeTokenId;
	return isNativeToken ? price : null;
};
