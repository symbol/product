import { TransactionKind } from '@/app/constants';
import { getTransactionTypeInfo } from '@/app/lib/transaction';
import { isAccountInWalletOrAddressBook } from '@/app/utils';

/** @typedef {import('@/app/types/Account').AccountResolveOptions} AccountResolveOptions */
/** @typedef {import('@/app/types/Transaction').Transaction} Transaction */

/**
 * Checks whether the signer of a transaction can be added to the address book.
 * Only a signer that is neither a wallet account nor an address book contact can be added.
 * @param {Transaction} transaction - The transaction to check.
 * @param {AccountResolveOptions} options - The options to search for the account.
 * @returns {boolean} True if the signer can be added to the address book.
 */
export const isSignerAddableToAddressBook = (transaction, options) =>
	!isAccountInWalletOrAddressBook(transaction.signerAddress, options);

/**
 * Checks whether the recipient of a transaction can be added to the address book.
 * Only a transfer recipient that is neither a wallet account nor an address book contact can be added.
 * @param {Transaction} transaction - The transaction to check.
 * @param {AccountResolveOptions} options - The options to search for the account.
 * @returns {boolean} True if the recipient can be added to the address book.
 */
export const isRecipientAddableToAddressBook = (transaction, options) => {
	const { kind } = getTransactionTypeInfo(transaction.type, options.chainName);

	if (kind !== TransactionKind.TRANSFER)
		return false;

	return !isAccountInWalletOrAddressBook(transaction.recipientAddress, options);
};
