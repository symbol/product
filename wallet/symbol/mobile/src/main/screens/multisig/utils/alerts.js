import { $t } from '@/app/localization';

/** @typedef {import('@/app/types/Account').WalletAccount} WalletAccount */
/** @typedef {import('@/app/types/Alert').AlertData} AlertData */

/**
 * Creates alert data for the multisig screens shown when the current account is not a cosignatory,
 * since in that case it loses control over the multisig account.
 * @param {string[]} cosignatories - The list of cosignatory addresses.
 * @param {WalletAccount} currentAccount - The current account object.
 * @param {string} [multisigAccountAddress] - The address of the account being converted into multisig.
 * @returns {AlertData} Alert display data.
 */
export const createCurrentAccountAlertData = (cosignatories, currentAccount, multisigAccountAddress) => {
	if (cosignatories.includes(currentAccount.address) || multisigAccountAddress === currentAccount.address)
		return { isVisible: false };

	return {
		isVisible: true,
		text: $t('screen_multisig_alert_currentAccountWarning_description'),
		variant: 'warning'
	};
};

/**
 * Creates alert data for the multisig screens shown when fewer approvals than cosignatories are required,
 * since in that case a part of the cosignatories controls the account without the others.
 * @param {number} minApproval - Minimum approvals required for transactions.
 * @param {number} cosignatoriesCount - The number of cosignatories.
 * @returns {AlertData} Alert display data.
 */
export const createMinApprovalAlertData = (minApproval, cosignatoriesCount) => {
	if (minApproval >= cosignatoriesCount)
		return { isVisible: false };

	return {
		isVisible: true,
		text: $t('screen_multisig_alert_minApprovalWarning_description', { minApproval, cosignatoriesCount }),
		variant: 'warning'
	};
};
