import { CosignatureCounter } from './CosignatureCounter';
import { Alert, Field, Stack, StyledText } from '@/app/components';
import { $t } from '@/app/localization';
import { multisigScreenConfig } from '@/brand/config/multisig-screen-config';
import React from 'react';

/** @typedef {import('@/app/types/Alert').AlertData} AlertData */

/**
 * ApprovalForm component. Provides controls for setting the number of multisig account min. approvals and removals.
 * @param {object} props - Component props.
 * @param {AlertData} props.alert - Alert displayed below the controls.
 * @param {number} props.minApproval - Minimum cosignatory approvals required for transaction approval.
 * @param {number} props.minRemoval - Minimum cosignatory approvals required for cosignatory removal.
 * @param {number} props.cosignatoriesCount - The number of cosignatories.
 * @param {(value: number) => void} props.onMinApprovalChange - Callback when the minimum approvals value changes.
 * @param {(value: number) => void} props.onMinRemovalChange - Callback when the minimum removals value changes.
 * @returns {React.ReactNode} ApprovalForm component.
 */
export const ApprovalForm = ({
	alert,
	minApproval,
	minRemoval,
	cosignatoriesCount,
	onMinApprovalChange,
	onMinRemovalChange
}) => {
	const total = Math.max(cosignatoriesCount, 1);
	const approvalsText = $t('screen_multisig_description_approvals');
	const descriptionText = multisigScreenConfig.isMinRemovalSupported
		? `${approvalsText} ${$t('screen_multisig_description_minRemoval')}`
		: approvalsText;

	return (
		<Stack>
			<Stack gap="none">
				<StyledText type="title">
					{$t('screen_multisig_title_approvals')}
				</StyledText>
				<StyledText type="body">
					{descriptionText}
				</StyledText>
			</Stack>
			<Field title={$t('fieldTitle_minApprovals')}>
				<CosignatureCounter
					variant="min-approval"
					value={minApproval}
					total={total}
					isEditable
					onChange={onMinApprovalChange}
				/>
			</Field>
			{multisigScreenConfig.isMinRemovalSupported && (
				<Field title={$t('fieldTitle_minRemovals')}>
					<CosignatureCounter
						variant="min-removal"
						value={minRemoval}
						total={total}
						isEditable
						onChange={onMinRemovalChange}
					/>
				</Field>
			)}
			{alert.isVisible && (
				<Alert
					variant={alert.variant}
					body={alert.text}
				/>
			)}
		</Stack>
	);
};
