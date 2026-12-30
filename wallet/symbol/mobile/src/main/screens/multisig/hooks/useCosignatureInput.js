import { validateCosignatory, validateCosignatoryAccount } from '../utils';
import { useAsyncManager } from '@/app/hooks';
import { validateAddress } from '@/app/utils';
import { multisigScreenConfig } from '@/brand/config/multisig-screen-config';
import { useCallback, useState } from 'react';

/** @typedef {import('@/app/types/Wallet').MainWalletController} MainWalletController */

/**
 * Return type for useCosignatureInput hook.
 * @typedef {object} UseCosignatureInputReturnType
 * @property {string} cosignatoryInput - Current input value.
 * @property {(value: string) => void} inputCosignatory - Updates the input value.
 * @property {Array} cosignatoryValidators - Validators of the input value.
 * @property {(isValid: boolean) => void} changeInputValidity - Updates the validity of the input value.
 * @property {boolean} isInputDialogVisible - Whether the input dialog is visible.
 * @property {() => void} openInputDialog - Opens the input dialog.
 * @property {() => void} closeInputDialog - Closes the input dialog.
 * @property {() => Promise<void>} submitInput - Submits the current input for validation and resolution.
 */

/**
 * React hook for managing cosignatory input dialog and its validation.
 * @param {object} params - Hook parameters.
 * @param {MainWalletController} params.walletController - The wallet controller instance.
 * @param {string|null} params.multisigAccountAddress - The address of the multisig account.
 * @param {string[]} params.cosignatories - The list of cosignatory addresses.
 * @param {(address: string) => void} params.onNewCosignerSubmit - Callback when a valid cosigner is submitted.
 * @returns {UseCosignatureInputReturnType}
 */
export const useCosignatureInput = ({ walletController, multisigAccountAddress, cosignatories, onNewCosignerSubmit }) => {
	const [cosignatoryInput, setCosignatoryInput] = useState('');
	const [isInputValid, setIsInputValid] = useState(false);
	const [checkedAccountInfo, setCheckedAccountInfo] = useState(null);
	const [isInputDialogVisible, setIsInputDialogVisible] = useState(false);

	const cosignatoryValidators = [
		validateAddress(walletController.chainName),
		validateCosignatory(multisigAccountAddress, cosignatories),
		validateCosignatoryAccount(checkedAccountInfo, multisigScreenConfig.isCosignatoryPublicKeyRequired)
	];

	const openInputDialog = useCallback(() => {
		setIsInputDialogVisible(true);
		setCosignatoryInput('');
	}, []);

	const closeInputDialog = useCallback(() => {
		setIsInputDialogVisible(false);
		setCosignatoryInput('');
	}, []);

	const submitManager = useAsyncManager({
		callback: async () => {
			const address = cosignatoryInput.trim();
			const accountInfo = await walletController.modules.multisig.fetchAccountInfo(address);
			const validateAccount = validateCosignatoryAccount(
				accountInfo,
				multisigScreenConfig.isCosignatoryPublicKeyRequired
			);
			setCheckedAccountInfo(accountInfo);

			if (validateAccount(address))
				return;

			onNewCosignerSubmit(address);
			closeInputDialog();
		}
	});

	const submitInput = async () => {
		if (!isInputValid)
			return;

		await submitManager.call();
	};

	return {
		cosignatoryInput,
		inputCosignatory: setCosignatoryInput,
		cosignatoryValidators,
		changeInputValidity: setIsInputValid,
		isInputDialogVisible,
		openInputDialog,
		closeInputDialog,
		submitInput
	};
};
