import { tokenIdToRaw } from './token';
import { transactionToNem } from './transaction-to-nem';
import { NETWORK_CURRENCY_SUPPLY, TransactionType } from '../constants';
import { NemFacade, calculateTransactionFee as calculateNemTransactionFee } from 'symbol-sdk/nem';
import { absoluteToRelativeAmount, safeOperationWithRelativeAmounts } from 'wallet-common-core';

/** @typedef {import('../types/Transaction').Transaction} Transaction */
/** @typedef {import('../types/Transaction').ReservedAmounts} ReservedAmounts */
/** @typedef {import('../types/Account').AccountInfo} AccountInfo */
/** @typedef {import('../types/Network').NetworkProperties} NetworkProperties */
/** @typedef {import('../types/Network').TransactionFeeTier} TransactionFeeTier */

/**
 * Creates a fee object for a transaction.
 * @param {object} networkProperties - The network properties.
 * @param {string} transactionFee - The fee of the transaction itself. Relative amount.
 * @param {string|null} [innerTransactionFee=null] - The fee of the inner transaction. Relative amount.
 * @returns {TransactionFeeTier} The fee object.
 */
export const createTransactionFee = (networkProperties, transactionFee, innerTransactionFee = null) => {
	const amount = innerTransactionFee === null
		? transactionFee
		: safeOperationWithRelativeAmounts(
			networkProperties.networkCurrency.divisibility,
			[transactionFee, innerTransactionFee],
			(transactionFeeAmount, innerTransactionFeeAmount) => transactionFeeAmount + innerTransactionFeeAmount
		);

	return {
		token: {
			amount,
			divisibility: networkProperties.networkCurrency.divisibility,
			id: networkProperties.networkCurrency.id,
			name: networkProperties.networkCurrency.name
		},
		transactionFee,
		innerTransactionFee
	};
};

/**
 * Creates a fee tiers object for a NEM transaction.
 * NEM fees are deterministic, so all tiers (fast, medium, slow) are equal.
 * @param {object} networkProperties - The network properties.
 * @param {string} transactionFee - The fee of the transaction itself. Relative amount.
 * @param {string|null} [innerTransactionFee=null] - The fee of the inner transaction. Relative amount.
 * @returns {object} The fee tiers object with fast, medium, slow tiers.
 */
export const createTransactionFeeTiers = (networkProperties, transactionFee, innerTransactionFee = null) => {
	const tier = createTransactionFee(networkProperties, transactionFee, innerTransactionFee);

	return {
		fast: tier,
		medium: tier,
		slow: tier
	};
};

/**
 * Derives the fully-qualified mosaic key (`namespace:name`) the symbol-sdk fee calculator uses to
 * look up mosaic information, matching how transactionToNem encodes the mosaic id.
 * @param {string} id - The token id ('namespace.name').
 * @returns {string} The lookup key ('namespace:name').
 * @private
 */
const tokenIdToLookupKey = id => {
	const { namespaceId, name } = tokenIdToRaw(id);

	return `${namespaceId}:${name}`;
};

/**
 * Builds the token information lookup the symbol-sdk fee calculator needs to price a token transfer.
 * Seeds the native currency (which has no on-chain mosaic definition) from its protocol supply. A token
 * whose supply is unknown is left out.
 * @param {Transaction} transaction - The transaction being priced.
 * @param {object} networkCurrency - The network currency descriptor (id, divisibility).
 * @returns {function(object): {supply: bigint, divisibility: number}} The token information lookup.
 * @private
 */
const createTokenInformationLookup = (transaction, networkCurrency) => {
	const lookup = {
		[tokenIdToLookupKey(networkCurrency.id)]: { 
			supply: NETWORK_CURRENCY_SUPPLY, 
			divisibility: networkCurrency.divisibility 
		}
	};

	(transaction.tokens || []).forEach(token => {
		if (token.supply === undefined)
			return;

		lookup[tokenIdToLookupKey(token.id)] = {
			supply: BigInt(token.supply),
			divisibility: token.divisibility
		};
	});

	return mosaicId => lookup[`${mosaicId.namespaceId.name}:${mosaicId.name}`];
};

/**
 * Calculates the absolute fee in microXEM of a single transaction by delegating to the
 * symbol-sdk fee calculator. For a multisig transaction this is the wrapper fee only; the wrapped
 * inner transaction is priced separately.
 * @param {Transaction} transaction - The transaction to price.
 * @param {NetworkProperties} networkProperties - The network properties (networkCurrency, networkIdentifier).
 * @returns {bigint} The absolute fee in microXEM.
 * @private
 */
const calculateFeeAbsolute = (transaction, networkProperties) => {
	const nemTransaction = transactionToNem(transaction, { networkProperties });
	const tokenInformationLookup = createTokenInformationLookup(transaction, networkProperties.networkCurrency);

	return calculateNemTransactionFee(nemTransaction, tokenInformationLookup);
};

/**
 * Calculates the fee of a single transaction, delegating to the symbol-sdk fee calculator. 
 * For a multisig transaction this returns the wrapper fee only.
 * @param {Transaction} transaction - The transaction to price.
 * @param {NetworkProperties} networkProperties - The network properties (networkCurrency, networkIdentifier).
 * @returns {string} The relative fee amount (e.g. "0.15").
 */
export const calculateTransactionFee = (transaction, networkProperties) => {
	const { divisibility } = networkProperties.networkCurrency;

	return absoluteToRelativeAmount(calculateFeeAbsolute(transaction, networkProperties).toString(), divisibility);
};

/**
 * Calculates the fee of the cosignature transactions.
 * @param {number} cosignatureCount - The number of cosignature transactions.
 * @param {NetworkProperties} networkProperties - The network properties.
 * @returns {string} The relative fee amount.
 */
export const calculateCosignatureFee = (cosignatureCount, networkProperties) => {
	const { networkIdentifier, networkCurrency } = networkProperties;
	const facade = new NemFacade(networkIdentifier);
	const cosignatureTransaction = facade.transactionFactory.create({ type: 'cosignature_v1' });
	const absoluteFee = calculateNemTransactionFee(cosignatureTransaction) * BigInt(cosignatureCount);

	return absoluteToRelativeAmount(absoluteFee.toString(), networkCurrency.divisibility);
};

/**
 * Calculates the expected amounts the accounts need to have to pay the fees and any locked amounts
 * for the transaction operation.
 * @param {Transaction[]} transactions - The transactions to send.
 * @param {TransactionFeeTier[]} fees - The fee of each transaction to send.
 * @param {NetworkProperties} networkProperties - The network properties.
 * @param {AccountInfo} senderAccountInfo - The account info of the transaction sender. 
 * In case of a multisig transaction this is sender of an inner transaction, not the wrapper.
 * @returns {ReservedAmounts} Amounts the accounts need to have to pay the fees and any locked amounts
 * for the transaction operation, by account address.
 */
export const calculateReservedAmounts = (transactions, fees, networkProperties, senderAccountInfo) => {
	const reservedAmounts = {};

	transactions.forEach((transaction, index) => {
		const { transactionFee, innerTransactionFee } = fees[index];
		const isMultisig = transaction.type === TransactionType.MULTISIG;
		const senderAddress = isMultisig ? transaction.innerTransaction.signerAddress : transaction.signerAddress;
		const cosignatureCount = isMultisig ? senderAccountInfo.minApproval - 1 : 0;
		const cosignatureFeeAmount = calculateCosignatureFee(cosignatureCount, networkProperties);
		const reservedAmount = reservedAmounts[senderAddress] ?? '0';

		// For multisig transaction: wrapper + inner + required cosignatures.
		// For the rest: transaction fee.
		reservedAmounts[senderAddress] = safeOperationWithRelativeAmounts(
			networkProperties.networkCurrency.divisibility,
			[reservedAmount, transactionFee, innerTransactionFee ?? '0', cosignatureFeeAmount],
			(...amounts) => amounts.reduce((sum, amount) => sum + amount, 0n)
		);
	});

	return reservedAmounts;
};
