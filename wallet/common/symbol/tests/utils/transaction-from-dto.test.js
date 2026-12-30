import { createAliasLocatorKey, getUnresolvedIdsFromTransactionDTOs, transactionFromDTO } from '../../src/utils';
import { transactionPageResponse } from '../__fixtures__/api/transaction-page-response';
import { transactionWithAliasPageResponse } from '../__fixtures__/api/transaction-with-alias-page-response';
import { unconfirmedTransactionPageResponse } from '../__fixtures__/api/unconfirmed-transaction-page-response';
import { effectiveTransactionFees } from '../__fixtures__/local/effective-fees';
import { namespaceNames } from '../__fixtures__/local/namespace';
import { networkProperties } from '../__fixtures__/local/network';
import { tokenInfos } from '../__fixtures__/local/token';
import { walletTransactions } from '../__fixtures__/local/transactions';
import { aliasResolvedAddresses, aliasResolvedTokenIds, walletTransactionsWithAlias } from '../__fixtures__/local/transactions-with-alias';
import { unconfirmedWalletTransactions } from '../__fixtures__/local/unconfirmed-transactions';
import { currentAccount } from '../__fixtures__/local/wallet';
import _ from 'lodash';

const transactionOptions = {
	networkProperties,
	currentAccount,
	tokenInfos,
	namespaceNames,
	resolvedAddresses: {},
	resolvedTokenIds: {}
};

describe('utils/transaction-from-dto', () => {
	it('maps confirmed transactions from API response', () => {
		// Arrange:
		// The `walletTransactions` fee is the declared maximum, the mapper reports the fee the network charged.
		const expectedTransactions = walletTransactions.map((transaction, index) => ({
			...transaction,
			fee: {
				token: {
					...transaction.fee.token,
					amount: effectiveTransactionFees[index]
				}
			}
		}));

		// Act:
		const result = transactionPageResponse.map(transactionDTO => transactionFromDTO(transactionDTO, transactionOptions));

		// Assert:
		result.map((transaction, index) => expect(transaction).toStrictEqual(expectedTransactions[index]));
	});

	it('maps unconfirmed transactions from API response', () => {
		// Act:
		const result = unconfirmedTransactionPageResponse
			.map(transactionDTO => transactionFromDTO(transactionDTO, transactionOptions));

		// Assert:
		result.map((transaction, index) => expect(transaction).toStrictEqual(unconfirmedWalletTransactions[index]));
	});

	it('maps confirmed transactions with resolved aliases from API response', () => {
		// Arrange:
		const { addressAliasLocators, tokenAliasLocators } = getUnresolvedIdsFromTransactionDTOs(transactionWithAliasPageResponse);
		const resolvedAddresses = _.pick(aliasResolvedAddresses, addressAliasLocators.map(createAliasLocatorKey));
		const resolvedTokenIds = _.pick(aliasResolvedTokenIds, tokenAliasLocators.map(createAliasLocatorKey));

		// Act:
		const result = transactionWithAliasPageResponse
			.map(transactionDTO => transactionFromDTO(transactionDTO, { ...transactionOptions, resolvedAddresses, resolvedTokenIds }));

		// Assert:
		result.map((transaction, index) => expect(transaction).toStrictEqual(walletTransactionsWithAlias[index]));
	});
});
