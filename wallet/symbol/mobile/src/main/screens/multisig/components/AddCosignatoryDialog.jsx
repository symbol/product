import { DialogBox, InputAddress, Stack } from '@/app/components';
import { $t } from '@/app/localization';
import React from 'react';

/** @typedef {import('@/app/types/Network').ChainName} ChainName */

/**
 * AddCosignatoryDialog component. A dialog with an address input for adding a cosignatory.
 * @param {object} props - Component props.
 * @param {boolean} props.isVisible - Whether the dialog is visible.
 * @param {string} props.value - Current address input value.
 * @param {Array} props.validators - Validators of the address input value.
 * @param {ChainName} props.chainName - The chain the cosignatory belongs to.
 * @param {(value: string) => void} props.onChange - Callback when the address input value changes.
 * @param {(isValid: boolean) => void} props.onValidityChange - Callback when the validity of the address input value changes.
 * @param {() => void} props.onConfirm - Callback when the dialog is confirmed.
 * @param {() => void} props.onCancel - Callback when the dialog is cancelled.
 * @returns {React.ReactNode} AddCosignatoryDialog component.
 */
export const AddCosignatoryDialog = ({
	isVisible,
	value,
	validators,
	chainName,
	onChange,
	onValidityChange,
	onConfirm,
	onCancel
}) => {
	return (
		<DialogBox
			isVisible={isVisible}
			title={$t('screen_multisig_dialog_addCosignatory_title')}
			type="confirm"
			onSuccess={onConfirm}
			onCancel={onCancel}
		>
			<Stack>
				<InputAddress
					label={$t('inputLabel_address')}
					extraValidators={validators}
					chainName={chainName}
					value={value}
					onChange={onChange}
					onValidityChange={onValidityChange}
				/>
			</Stack>
		</DialogBox>
	);
};
