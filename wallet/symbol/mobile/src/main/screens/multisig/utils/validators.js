/** @typedef {import('@/app/types/Account').AccountInfo} AccountInfo */

/**
 * Returns a validator that checks whether an address can be added to the cosignatory list:
 * it is not the multisig account itself and it is not in the list yet.
 * @param {string|null} multisigAccountAddress - The address of the multisig account.
 * @param {string[]} cosignatories - The list of cosignatory addresses.
 * @returns {(value: string) => string|undefined} Validator function.
 */
export const validateCosignatory = (multisigAccountAddress, cosignatories) => value => {
	const address = value.trim();

	if (address === multisigAccountAddress)
		return 'screen_multisig_validationError_cosignatorySelf';

	if (cosignatories.includes(address))
		return 'screen_multisig_validationError_cosignatoryDuplicate';
};

/**
 * Returns a validator that checks whether an account can be a cosignatory: it is not a multisig account,
 * and its public key is known to the network where the chain needs it.
 * @param {AccountInfo|null} accountInfo - The account info of the cosignatory, or null until it is fetched.
 * @param {boolean} isPublicKeyRequired - Whether a cosignatory needs a public key known to the network.
 * @returns {(value: string) => string|undefined} Validator function.
 */
export const validateCosignatoryAccount = (accountInfo, isPublicKeyRequired) => value => {
	if (value.trim() !== accountInfo?.address)
		return;

	if (accountInfo.isMultisig)
		return 'screen_multisig_validationError_cosignatoryMultisig';

	if (isPublicKeyRequired && !accountInfo.publicKey)
		return 'screen_multisig_validationError_cosignatoryPublicKeyUnknown';
};
