import { CosignatoryList } from './CosignatoryList';
import { Alert, ButtonPlain, FlexContainer, Stack, StyledText } from '@/app/components';
import { $t } from '@/app/localization';
import React from 'react';

/** @typedef {import('../types/Multisig').Cosignatory} Cosignatory */
/** @typedef {import('@/app/types/Alert').AlertData} AlertData */
/** @typedef {import('@/app/types/Network').ChainName} ChainName */

/**
 * CosignatoryForm component. Provides controls for editing the cosignatory list of a multisig account.
 * @param {object} props - Component props.
 * @param {string} props.description - Description text displayed below the title.
 * @param {AlertData} props.alert - Alert displayed above the cosignatory list.
 * @param {Cosignatory[]} props.cosignatories - List of cosignatory addresses.
 * @param {Cosignatory[]} [props.nonRemovableCosignatories] - Cosignatories that cannot be removed.
 * @param {ChainName} props.chainName - The chain the accounts belong to.
 * @param {(address: Cosignatory) => void} props.onRemove - Callback when a cosignatory is removed.
 * @param {() => void} props.onAddPress - Callback when the add button is pressed.
 * @returns {React.ReactNode} CosignatoryForm component.
 */
export const CosignatoryForm = ({
	description,
	alert,
	cosignatories,
	nonRemovableCosignatories,
	chainName,
	onRemove,
	onAddPress
}) => {
	return (
		<Stack>
			<Stack gap="none">
				<StyledText type="title">
					{$t('screen_multisig_title_cosignatory')}
				</StyledText>
				<StyledText type="body">
					{description}
				</StyledText>
			</Stack>
			{alert.isVisible && (
				<Alert
					variant={alert.variant}
					body={alert.text}
				/>
			)}
			{cosignatories.length > 0 && (
				<CosignatoryList
					isEditable
					cosignatories={cosignatories}
					nonRemovableCosignatories={nonRemovableCosignatories}
					chainName={chainName}
					onRemove={onRemove}
				/>
			)}
			<FlexContainer center>
				<ButtonPlain
					icon="plus"
					text={$t('button_add')}
					onPress={onAddPress}
				/>
			</FlexContainer>
		</Stack>
	);
};
