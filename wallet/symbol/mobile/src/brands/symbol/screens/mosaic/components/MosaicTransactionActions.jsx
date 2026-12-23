import { SymbolRouter } from '../../../router/SymbolRouter';
import { ButtonPlain } from '@/app/components';
import { TransactionKind } from '@/app/constants';
import { getTransactionTypeInfo } from '@/app/lib/transaction';
import { $t } from '@/app/localization';
import React from 'react';
import { isMosaicRevokable } from 'wallet-common-symbol';

/** @typedef {import('@/contract/types/Component').TransactionDetailsActionProps} TransactionDetailsActionProps */

/**
 * MosaicTransactionActions component. A mosaic related action buttons available for the transaction. 
 * Shows the revoke button if the transaction contains a revokable mosaic.
 * @param {TransactionDetailsActionProps} props - Component props.
 * @returns {React.ReactNode} MosaicTransactionActions component.
 */
export const MosaicTransactionActions = ({ transaction, chainName, currentAccount, networkProperties }) => {
	const { kind } = getTransactionTypeInfo(transaction.type, chainName);

	if (kind !== TransactionKind.TRANSFER)
		return null;

	const revokableToken = transaction.tokens.find(token => isMosaicRevokable(
		token,
		networkProperties?.chainHeight,
		currentAccount.address,
		transaction.recipientAddress
	));

	if (!revokableToken)
		return null;

	const openRevokeScreen = () => SymbolRouter.goToRevokeMosaic({
		params: {
			chainName,
			mosaicId: revokableToken.id,
			sourceAddress: transaction.recipientAddress,
			amount: revokableToken.amount
		}
	});

	return (
		<ButtonPlain
			icon="revoke"
			text={$t('button_revokeMosaic')}
			onPress={openRevokeScreen}
		/>
	);
};
