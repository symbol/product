import { knownTokens } from '@/app/config';
import { safeOperationWithRelativeAmounts } from 'wallet-common-core';
import { calculateReservedFeeAmount as calculateEthereumReservedFeeAmount } from 'wallet-common-ethereum/src/utils/fee';
import { calculateReservedFeeAmount as calculateNemReservedFeeAmount } from 'wallet-common-nem/src/utils/fee';
import { calculateReservedFeeAmount as calculateSymbolReservedFeeAmount } from 'wallet-common-symbol/src/utils/transaction';

/** @typedef {import('@/app/types/Token').Token} Token */
/** @typedef {import('@/app/types/Token').TokenDisplayData} TokenDisplayData */
/** @typedef {import('@/app/types/Token').TokenExpiration} TokenExpiration */
/** @typedef {import('@/app/types/Account').AccountInfo} AccountInfo */
/** @typedef {import('@/app/types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('@/app/types/Network').NetworkIdentifier} NetworkIdentifier */
/** @typedef {import('@/app/types/Network').ChainName} ChainName */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTiers} TransactionFeeTiers */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTierLevel} TransactionFeeTierLevel */

/**
 * Retrieves the known token entry from the known tokens configuration.
 * @param {ChainName} chainName - The name of the blockchain (e.g., 'symbol', 'ethereum').
 * @param {NetworkIdentifier} networkIdentifier - The network identifier (e.g., 'mainnet', 'testnet').
 * @param {string} tokenId - The token ID to look up.
 * @returns {object} The known token entry if found in the configuration, otherwise null values for name, ticker, and imageId.
 */
export const getTokenKnownInfo = (chainName, networkIdentifier, tokenId) => {
	const knownTokenEntry = knownTokens[chainName][networkIdentifier]
		.find(token => token.tokenId === tokenId);

	return {
		name: knownTokenEntry ? knownTokenEntry.name : null,
		ticker: knownTokenEntry ? knownTokenEntry.ticker : null,
		imageId: knownTokenEntry ? knownTokenEntry.imageId : null
	};
};

/**
 * Checks whether a token is expired at the given chain height. Tokens without an end height
 * or with unlimited duration never expire.
 * @param {Token} token - The token to check.
 * @param {number} chainHeight - The current chain height.
 * @returns {boolean} True if the token is expired, otherwise false.
 */
export const isTokenExpired = (token, chainHeight) =>
	Boolean(token.endHeight) && !token.isUnlimitedDuration && token.endHeight <= chainHeight;

/**
 * Creates the expiration display inputs for a token, or null for tokens that never expire.
 * @param {Token} token - The token.
 * @param {object} networkProperties - The network properties with the chain height and block time.
 * @returns {TokenExpiration|null} The expiration inputs, or null when not applicable.
 */
export const createTokenExpiration = (token, networkProperties) => {
	if (!token.endHeight || token.isUnlimitedDuration)
		return null;

	return {
		startHeight: token.startHeight,
		endHeight: token.endHeight,
		chainHeight: networkProperties.chainHeight,
		blockGenerationTargetTime: networkProperties.blockGenerationTargetTime
	};
};

/**
 * Calculates the total fee amount for a transaction based on the provided transaction fee tiers and selected speed.
 * @param {import('wallet-common-core/src/types/Transaction').TransactionFeeTiers[]} transactionFeeTiers - Array of transaction fee tiers.
 * @param {import('wallet-common-core/src/types/Transaction').TransactionFeeTierLevel} speed
 * - The selected transaction speed (e.g., 'slow', 'average', 'fast').
 * @returns {string} The total fee amount as a string.
 */
export const getTotalFeeAmount = (transactionFeeTiers, speed) => {
	const { divisibility } = transactionFeeTiers[0][speed].token;

	return safeOperationWithRelativeAmounts(
		divisibility,
		transactionFeeTiers.map(feeTier => feeTier[speed].token.amount),
		(...args) => args.reduce((a, b) => a + b, 0n)
	);
};

/**
 * Calculates the expected total fee amount needed to complete the transaction operation. Might not be equal to the actual transaction fee.
 * @param {ChainName} chainName - The name of the blockchain (e.g., 'symbol', 'ethereum').
 * @param {TransactionFeeTiers[]} transactionFeeTiers - Array of transaction fee tiers.
 * @param {TransactionFeeTierLevel} speed - The selected transaction speed.
 * @param {NetworkProperties} networkProperties - The network properties.
 * @param {AccountInfo} senderAccountInfo - The account info of the transaction sender.
 * @returns {string} The fee amount to keep as a string.
 */
export const calculateReservedFeeAmount = (chainName, transactionFeeTiers, speed, networkProperties, senderAccountInfo) => {
	const fees = transactionFeeTiers.map(feeTiers => feeTiers[speed]);

	if (chainName === 'symbol')
		return calculateSymbolReservedFeeAmount(fees);

	if (chainName === 'ethereum')
		return calculateEthereumReservedFeeAmount(fees);

	if (chainName === 'nem')
		return calculateNemReservedFeeAmount(fees, networkProperties, senderAccountInfo);

	throw new Error(`Unsupported chain name: ${chainName}`);
};

/**
 * Calculates the available balance for a token after accounting for transaction fees.
 * @param {import('wallet-common-core/src/types/Token').Token} token - The token with amount (balance).
 * @param {string} nativeTokenId - The native currency token ID of the blockchain.
 * @param {string} feeAmount - The fee amount to deduct from the balance.
 * @returns {string} The available balance as a string.
 */
export const getAvailableBalance = (token, nativeTokenId, feeAmount) => {
	const isNativeCurrencyToken = token.id === nativeTokenId;
	const tokenTotalBalance = token.amount || '0';

	// For non-native token do not need to deduct fees
	if (!isNativeCurrencyToken)
		return tokenTotalBalance;

	const divisibility = token.divisibility || 0;

	return safeOperationWithRelativeAmounts(
		divisibility,
		[tokenTotalBalance, feeAmount],
		(balance, fee) => (balance > fee ? balance - fee : 0n)
	);
};

/**
 * Creates token display data.
 * @param {Token} token - The token for which to create display data.
 * @param {ChainName} chainName - The name of the blockchain (e.g., 'symbol', 'ethereum').
 * @param {NetworkIdentifier} networkIdentifier - The network identifier (e.g., 'mainnet', 'testnet').
 * @returns {TokenDisplayData} The token display data.
 */
export const createTokenDisplayData = (token, chainName, networkIdentifier) => {
	const tokenKnownInfo = getTokenKnownInfo(
		chainName,
		networkIdentifier,
		token.id
	);

	const name = tokenKnownInfo.name || token.name || null;
	const nameOrId = name || token.id;
	const ticker = tokenKnownInfo.ticker || token.ticker || null;

	return {
		tokenId: token.id,
		name,
		ticker,
		nameText: ticker ? `${nameOrId} • ${ticker}` : nameOrId,
		tickerText: ticker || nameOrId,
		imageId: tokenKnownInfo.imageId,
		amount: token.amount ?? null
	};
};

/**
 * Checks if the provided list of tokens includes the native currency token.
 * @param {Token[]} tokens - The list of tokens to check.
 * @param {string} nativeTokenId - The native currency token ID of the blockchain.
 * @returns {boolean} True if the native currency token is present, otherwise false.
 */
export const hasNativeCurrencyToken = (tokens, nativeTokenId) => {
	return tokens.some(token => token.id === nativeTokenId);
};

/**
 * Retrieves the native currency token from the provided list of tokens.
 * @param {Token[]} tokens - The list of tokens to search through.
 * @param {string} nativeTokenId - The native currency token ID of the blockchain.
 * @returns {Token|null} The native currency token if found, otherwise null.
 */
export const getNativeCurrencyToken = (tokens, nativeTokenId) => {
	return tokens.find(token => token.id === nativeTokenId) ?? null;
};

/**
 * Checks if the provided list of tokens includes any non-native currency tokens.
 * @param {Token[]} tokens - The list of tokens to check.
 * @param {string} nativeTokenId - The native currency token ID of the blockchain.
 * @returns {boolean} True if at least one non-native currency token is present, otherwise false.
 */
export const hasNonNativeCurrencyTokens = (tokens, nativeTokenId) => {
	return tokens.some(token => token.id !== nativeTokenId);
};

/**
 * Retrieves all non-native currency tokens from the provided list of tokens.
 * @param {Token[]} tokens - The list of tokens to search through.
 * @param {string} nativeTokenId - The native currency token ID of the blockchain.
 * @returns {Token[]} An array of non-native currency tokens.
 */
export const getNonNativeCurrencyTokens = (tokens, nativeTokenId) => {
	return tokens.filter(token => token.id !== nativeTokenId) ?? [];
};
