import { Sizes } from '@/app/styles';
import React from 'react';
import { StyleSheet, View } from 'react-native';

/**
 * RowListStack component. A layout component arranging child elements in a column with consistent spacing between them.
 * @param {object} props - Component props.
 * @param {React.ReactNode} props.children - Items to render.
 * @returns {React.ReactNode} RowListStack component.
 */
export const RowListStack = ({ children }) => (
	<View style={styles.root}>
		{children}
	</View>
);

const styles = StyleSheet.create({
	root: {
		gap: Sizes.Components.rowListStack.gap
	}
});
