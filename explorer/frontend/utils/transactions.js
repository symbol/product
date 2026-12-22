import { ACCOUNT_STATE_CHANGE_ACTION, TRANSACTION_DIRECTION, TRANSACTION_KIND } from '@/app/constants';
import { getTransactionTypeInfo } from '@/variant/transaction/transaction-types';

/** @typedef {import('@/app/types/Transaction').AccountStateChange} AccountStateChange */
/** @typedef {import('@/app/types/Transaction').AccountTransaction} AccountTransaction */
/** @typedef {import('@/app/types/Transaction').TransactionBodyItem} TransactionBodyItem */
/** @typedef {import('@/app/types/Transaction').TransactionListItem} TransactionListItem */

const MAX_MOSAIC_DIVISIBILITY = 6;

/**
 * Creates a transaction list item from the perspective of a specific account. Adds the transaction direction
 * and the address of the other account.
 * @param {TransactionListItem} transaction - The transaction list item.
 * @param {string} address - The address of the account.
 * @returns {AccountTransaction} The transaction list item with the direction and the other account address.
 */
export const createAccountTransaction = (transaction, address) => {
	const { senderAddress, recipientAddress } = transaction;

	if (senderAddress === address)
		return { ...transaction, direction: TRANSACTION_DIRECTION.OUTGOING, accountAddress: recipientAddress };

	if (recipientAddress === address)
		return { ...transaction, direction: TRANSACTION_DIRECTION.INCOMING, accountAddress: senderAddress };

	return { ...transaction, direction: null, accountAddress: senderAddress };
};

const getAccountStateChangeAction = amount => {
	if (amount > 0)
		return ACCOUNT_STATE_CHANGE_ACTION.RECEIVE;

	if (amount < 0)
		return ACCOUNT_STATE_CHANGE_ACTION.SEND;

	return ACCOUNT_STATE_CHANGE_ACTION.NONE;
};

const addAccountMosaicAmount = (accountMosaicAmounts, address, mosaicId, amount) => {
	const mosaicAmounts = accountMosaicAmounts[address] ?? {};

	mosaicAmounts[mosaicId] = (mosaicAmounts[mosaicId] ?? 0) + amount;
	accountMosaicAmounts[address] = mosaicAmounts;
};

const getMosaicMoves = bodyItem => {
	switch (getTransactionTypeInfo(bodyItem.type).kind) {
	case TRANSACTION_KIND.TRANSFER:
		return bodyItem.mosaics.map(mosaic => ({
			from: bodyItem.senderAddress,
			to: bodyItem.recipientAddress,
			mosaic
		}));
	case TRANSACTION_KIND.REVOCATION:
		return [{
			from: bodyItem.sourceAddress,
			to: bodyItem.senderAddress,
			mosaic: bodyItem.mosaic
		}];
	default:
		return [];
	}
};

/**
 * Creates the account state change list from the body items. Sums the mosaics each account sends and receives.
 * @param {TransactionBodyItem[]} body - The transaction body items.
 * @returns {AccountStateChange[]} The account state change list.
 */
export const createAccountStateChange = body => {
	const accountMosaicAmounts = {};
	const mosaicInfos = {};
	const mosaicMoves = body.flatMap(getMosaicMoves);

	mosaicMoves.forEach(({ from, to, mosaic }) => {
		addAccountMosaicAmount(accountMosaicAmounts, from, mosaic.id, -mosaic.amount);
		addAccountMosaicAmount(accountMosaicAmounts, to, mosaic.id, mosaic.amount);
		mosaicInfos[mosaic.id] = mosaic;
	});

	return Object.entries(accountMosaicAmounts).map(([address, mosaicAmounts]) => {
		const mosaics = Object.entries(mosaicAmounts).map(([mosaicId, amount]) => ({
			...mosaicInfos[mosaicId],
			amount: Number(amount.toFixed(MAX_MOSAIC_DIVISIBILITY))
		}));

		return {
			address,
			action: mosaics.map(mosaic => getAccountStateChangeAction(mosaic.amount)),
			mosaic: mosaics
		};
	});
};
