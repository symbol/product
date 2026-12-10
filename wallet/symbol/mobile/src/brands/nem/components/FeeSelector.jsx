import { Alert } from '@/app/components';
import { $t } from '@/app/localization';
import { Colors, Shadows, Sizes, Typography } from '@/app/styles';
import { getTotalFeeAmount } from '@/app/utils';
import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { calculateCosignatureFee } from 'wallet-common-nem/src/utils/fee';

/** @typedef {import('@/contract/types/Component').FeeSelectorProps} FeeSelectorProps */

const SINGLE_COSIGNATURE_COUNT = 1;

/**
 * FeeSelector component. Displays the transaction fee. For a multisig transaction it also displays
 * a note about the account that pays the fees.
 * @param {FeeSelectorProps} props - Component props.
 * @returns {React.ReactNode} FeeSelector component.
 */
export const FeeSelector = props => {
	const { style, feeTiers, value, ticker, networkProperties } = props;
	const feeText = `${getTotalFeeAmount(feeTiers, value)} ${ticker}`;
	const isMultisigTransaction = feeTiers.some(feeTier => feeTier[value].innerTransactionFee !== null);

	return (
		<View style={style}>
			<View style={styles.root}>
				<View style={styles.field}>
					<Text style={styles.label}>{$t('inputLabel_fee')}</Text>
					<Text style={styles.value}>{feeText}</Text>
				</View>
			</View>
			{isMultisigTransaction && (
				<Alert
					variant="info"
					style={styles.alert}
					body={$t('component_feeSelector_alert_multisigFee_description', {
						amount: calculateCosignatureFee(SINGLE_COSIGNATURE_COUNT, networkProperties),
						ticker
					})}
				/>
			)}
		</View>
	);
};

// Styles
const CONTAINER_BORDER_WIDTH = Sizes.Components.control.borderWidth;
const EXTRA_PIXEL_OFFSET = 0.75;

const styles = StyleSheet.create({
	root: {
		borderRadius: Sizes.Components.control.borderRadius,
		borderWidth: CONTAINER_BORDER_WIDTH,
		borderColor: Colors.Components.control.default.default.background,
		backgroundColor: Colors.Components.control.default.default.background,
		boxShadow: Shadows.Components.control
	},
	field: {
		height: Sizes.Semantic.controlHeight.m - (CONTAINER_BORDER_WIDTH * 2),
		paddingHorizontal: Sizes.Semantic.spacing.m
	},
	label: {
		...Typography.Semantic.label.s,
		color: Colors.Components.control.default.default.label,
		transform: [{ translateY: (Typography.Semantic.label.s.lineHeight / 4) - (CONTAINER_BORDER_WIDTH / 2) }],
		paddingLeft: EXTRA_PIXEL_OFFSET
	},
	value: {
		...Typography.Semantic.input.m,
		color: Colors.Components.control.default.default.text
	},
	alert: {
		marginTop: Sizes.Semantic.spacing.m
	}
});
