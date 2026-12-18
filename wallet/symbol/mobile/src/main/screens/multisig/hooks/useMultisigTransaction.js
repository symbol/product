import { SymbolTransactionType } from '@/app/constants';
import { $t } from '@/app/localization';
import { objectToTableData } from '@/app/utils';

/** @typedef {import('@/app/types/Account').AccountInfo} AccountInfo */
/** @typedef {import('@/app/types/Account').WalletAccount} WalletAccount */
/** @typedef {import('@/app/types/Wallet').WalletController} WalletController */
/** @typedef {import('@/app/types/Transaction').TransactionBundle} TransactionBundle */
/** @typedef {import('../types/Multisig').Cosignatory} Cosignatory */
/** @typedef {import('@/app/types/Transaction').TransactionConfirmationDialogSection} TransactionConfirmationDialogSection */


/**
 * Return type for useMultisigTransaction hook.
 * @typedef {object} UseMultisigTransactionReturnType
 * @property {() => Promise<TransactionBundle>} createConversionTransaction
 *   - Creates a transaction for converting a wallet account into multisig.
 * @property {() => Promise<TransactionBundle>} createModificationTransaction
 *   - Creates a transaction for modifying an existing multisig account.
 * @property {(transactionBundle: TransactionBundle) => TransactionConfirmationDialogSection[]} getConfirmationPreview
 *   - Generates confirmation sections for the transaction confirmation dialog.
 */

/**
 * React hook for creating multisig account modification transactions and generating preview data.
 * @param {object} params - Hook parameters.
 * @param {WalletController} params.walletController - The wallet controller instance.
 * @param {WalletAccount|null} [params.multisigAccount] - The wallet account to convert into multisig.
 * @param {AccountInfo|null} [params.multisigAccountInfo] - Existing multisig account info.
 * @param {Cosignatory[]} params.cosignatories - List of cosignatory addresses.
 * @param {number} params.minApproval - Minimum approvals required for transactions.
 * @param {number} params.minRemoval - Minimum approvals required for cosignatory removal.
 * @returns {UseMultisigTransactionReturnType}
 */
export const useMultisigTransaction = ({
	walletController,
	multisigAccount,
	multisigAccountInfo,
	cosignatories,
	minApproval,
	minRemoval
}) => {
	/**
	 * Creates a transaction for converting a wallet account into multisig.
	 * @returns {Promise<TransactionBundle>}
	 */
	const createConversionTransaction = async () => {
		if (!multisigAccount)
			throw new Error('Multisig account not selected');

		return walletController.modules.multisig.createConversionTransaction({
			multisigAccount,
			cosignatories,
			minApproval,
			minRemoval
		});
	};

	const createModificationTransaction = async () => {
		if (!multisigAccountInfo)
			throw new Error('Multisig account info not available');

		const updatedValues = {
			cosignatories,
			minApproval,
			minRemoval
		};
		const deltas = walletController.modules.multisig.calculateDeltas({
			multisigAccountInfo,
			updatedValues
		});

		const tx = walletController.modules.multisig.createModificationTransaction({
			...deltas,
			multisigAccount: multisigAccountInfo
		});

		return tx;
	};

	/**
	 * Generates confirmation sections for the transaction confirmation dialog.
	 * @param {TransactionBundle} transactionBundle - The transaction bundle to preview.
	 * @returns {TransactionConfirmationDialogSection[]}
	 */
	const getConfirmationPreview = transactionBundle => {
		const { chainName } = walletController;

		const createHashLockTableData = transaction => {
			const hashLockData = {
				type: transaction.type,
				description: $t('screen_multisig_description_hashLock', {
					lockedAmount: transaction.lockedAmount,
					duration: transaction.duration
				}),
				fee: transaction.fee
			};

			return objectToTableData(hashLockData);
		};

		const createMultisigModificationTableData = transaction => {
			const multisigModificationTransaction = transaction.innerTransactions ? transaction.innerTransactions[0] : transaction;

			const previewData = {
				type: transaction.type,
				transactionInitiator: transaction.signerAddress,
				multisigAddress: multisigModificationTransaction.signerAddress
			};

			if (multisigModificationTransaction.addressAdditions.length)
				previewData.cosignatoryAdditions = multisigModificationTransaction.addressAdditions;

			if (multisigModificationTransaction.addressDeletions.length)
				previewData.cosignatoryDeletions = multisigModificationTransaction.addressDeletions;

			if (multisigModificationTransaction.minApprovalDelta)
				previewData.minApprovalDelta = multisigModificationTransaction.minApprovalDelta;

			if (multisigModificationTransaction.minRemovalDelta)
				previewData.minRemovalDelta = multisigModificationTransaction.minRemovalDelta;

			previewData.fee = transaction.fee;

			return objectToTableData(previewData);
		};

		return transactionBundle.transactions.map((transaction, index) => {
			let tableData;

			if (SymbolTransactionType.HASH_LOCK === transaction.type)
				tableData = createHashLockTableData(transaction);
			else
				tableData = createMultisigModificationTableData(transaction);

			return {
				id: `section_${index}`,
				title: '',
				chainName,
				tableData
			};
		});
	};

	return {
		createConversionTransaction,
		createModificationTransaction,
		getConfirmationPreview
	};
};
