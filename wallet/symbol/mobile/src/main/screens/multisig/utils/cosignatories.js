const MAX_COSIGNATORY_DELETIONS = 1;

/**
 * Returns the cosignatories that cannot be removed. 
 * Since max cosignatory deletions is limited, 
 * the function creates a list of cosignatories that cannot be removed if the deletion limit is reached. 
 * @param {string[]} currentCosignatories - The cosignatory addresses of the multisig account.
 * @param {string[]} updatedCosignatories - The updated list of cosignatory addresses.
 * @returns {string[]} The cosignatory addresses that cannot be removed.
 */
export const getNonRemovableCosignatories = (currentCosignatories, updatedCosignatories) => {
	const deletedCosignatories = currentCosignatories.filter(address => !updatedCosignatories.includes(address));
	const isDeletionLimitReached = deletedCosignatories.length >= MAX_COSIGNATORY_DELETIONS;

	return isDeletionLimitReached ? currentCosignatories : [];
};
