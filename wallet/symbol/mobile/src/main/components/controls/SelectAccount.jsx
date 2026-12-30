import { AccountBalanceRow, Dropdown } from '@/app/components';
import { useAccountDisplayData, useWalletController } from '@/app/hooks';
import React from 'react';

/** @typedef {import('@/app/types/Network').ChainName} ChainName */

/**
 * An account offered in the account selector.
 * @typedef {object} SelectAccountOption
 * @property {string} publicKey - The account public key.
 * @property {string} address - The account address.
 * @property {string} [balance] - The account balance.
 * @property {boolean} [isDisabled] - Whether the account cannot be selected.
 */

/**
 * SelectAccount component. A dropdown selector for choosing an account from a provided list,
 * displaying account names, addresses, and balances with visual representations.
 * @param {object} props - Component props.
 * @param {string} props.label - Dropdown label.
 * @param {string|null} props.value - Currently selected account public key.
 * @param {SelectAccountOption[]} props.accounts - List of available accounts.
 * @param {ChainName} [props.chainName] - The chain the accounts belong to. Defaults to the main chain.
 * @param {boolean} [props.isDisabled] - Whether the selector is disabled.
 * @param {function(string): void} props.onChange - Callback for when the selected account changes.
 * @returns {React.ReactNode} The SelectAccount component.
 */
export const SelectAccount = props => {
	const { label, value, accounts, chainName, isDisabled, onChange } = props;
	const { ticker } = useWalletController(chainName);
	const accountsDisplayData = useAccountDisplayData(accounts.map(account => account.address), chainName);

	const list = accounts.map((account, index) => ({
		value: account.publicKey,
		label: accountsDisplayData[index].name ?? account.address,
		isDisabled: account.isDisabled,
		account,
		accountDisplayData: accountsDisplayData[index]
	}));

	const renderItem = ({ item: { account, accountDisplayData } }) => (
		<AccountBalanceRow
			address={account.address}
			name={accountDisplayData.name}
			amount={account.balance}
			ticker={ticker}
			imageId={accountDisplayData.imageId}
			size="l"
		/>
	);

	return (
		<Dropdown
			label={label}
			value={value}
			list={list}
			isDisabled={isDisabled}
			onChange={onChange}
			renderItem={renderItem}
		/>
	);
};
