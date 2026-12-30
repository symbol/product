import { DialogBox, StyledText, TextBox } from '@/app/components';
import { useToggle, useValidation } from '@/app/hooks';
import { $t } from '@/app/localization';
import { Colors, Sizes, Typography } from '@/app/styles';
import { getUserCurrencyAmountText, validateAmount } from '@/app/utils';
import React, { useEffect, useState } from 'react';
import { StyleSheet, TouchableOpacity, View } from 'react-native';

/** @typedef {import('@/app/types/Network').NetworkIdentifier} NetworkIdentifier */

/**
 * InputAmount component. An input field for entering cryptocurrency amounts, featuring validation,
 * real-time price conversion display, available balance information, and a max amount selection
 * with confirmation dialog.
 * @param {object} props - Component props.
 * @param {string} props.label - Label for the input field.
 * @param {string} props.value - Current amount input value.
 * @param {import('@/app/types/Price').Price} [props.price] - Token price for currency conversion display.
 * @param {NetworkIdentifier} [props.networkIdentifier] - Network identifier for price formatting.
 * @param {string} [props.availableBalance] - Available balance to show and set as max.
 * @param {function(string): void} props.onChange - Callback when input value changes.
 * @param {function(boolean): void} props.onValidityChange - Callback when validity state changes.
 * @param {Array} [props.extraValidators=[]] - Additional validators to apply.
 * @returns {React.ReactNode} InputAmount component.
 */
export const InputAmount = props => {
	const { label, value, price, networkIdentifier, availableBalance, onChange, onValidityChange, extraValidators = [] } = props;
	const [isConfirmVisible, toggleConfirm] = useToggle(false);
	const [priceText, setPriceText] = useState('');

	// Validation
	const amountValidator = availableBalance === undefined
		? () => null
		: validateAmount(availableBalance);
	const errorMessage = useValidation(value, [amountValidator, ...extraValidators], $t);

	useEffect(() => {
		onValidityChange?.(!errorMessage);
	}, [value, errorMessage]);

	// Price text
	useEffect(() => {
		setPriceText(getUserCurrencyAmountText(value, price, networkIdentifier));
	}, [value, price, networkIdentifier]);

	// Handlers
	const handleChange = str => {
		const formattedStr = str
			.replace(/,/g, '.')
			.replace(/[^.\d]/g, '')
			.replace(/^(\d*\.?)|(\d*)\.?/g, '$1$2');

		onChange?.(formattedStr);
	};
	const handleSetMax = () => {
		handleChange('' + availableBalance);
		toggleConfirm();
	};

	// Available balance
	const isAvailableBalanceShown = availableBalance !== undefined;
	const availableBalanceTextStyle = availableBalance !== '0' ? styles.availableBalanceText : styles.availableBalanceTextError;

	return (
		<View style={styles.root}>
			<TextBox
				label={label}
				keyboardType="decimal-pad"
				placeholder="0"
				errorMessage={errorMessage}
				value={value}
				onChange={handleChange}
				contentRight={
					<View style={styles.contentRight}>
						{!!priceText && (
							<StyledText type="label" style={styles.priceText}>
								{priceText}
							</StyledText>
						)}
						{isAvailableBalanceShown && (
							<TouchableOpacity
								style={styles.availableBalanceButton}
								onPress={toggleConfirm}
								disabled={!availableBalance}
							>
								<StyledText type="label" style={availableBalanceTextStyle}>
									{$t('component_inputAmount_label_available')}: {availableBalance}
								</StyledText>
							</TouchableOpacity>
						)}
					</View>
				}
			/>
			<DialogBox
				type="confirm"
				title={$t('component_inputAmount_dialog_maxAmount_title')}
				text={$t('component_inputAmount_dialog_maxAmount_description', { amount: availableBalance })}
				isVisible={isConfirmVisible}
				onSuccess={handleSetMax}
				onCancel={toggleConfirm}
			/>
		</View>
	);
};

const styles = StyleSheet.create({
	root: {
		position: 'relative'
	},
	contentRight: {
		flexDirection: 'column',
		alignItems: 'flex-end'
	},
	priceText: {
		...Typography.Semantic.label.s,
		color: Colors.Components.control.default.default.label
	},
	availableBalanceButton: {
		borderRadius: Sizes.Semantic.borderRadius.s
	},
	availableBalanceText: {
		...Typography.Semantic.link.s,
		color: Colors.Components.link.default.default.text
	},
	availableBalanceTextError: {
		...Typography.Semantic.link.s,
		color: Colors.Components.controlErrorMessage.text
	}
});
