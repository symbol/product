import React, { useRef, useState } from 'react';
import { KeyboardAvoidingView, StyleSheet, View } from 'react-native';

/**
 * KeyboardAvoidingContainer component. Ensures that software keyboard is not overlapping the screen content.
 * When the keyboard is visible, it adds extra padding at the bottom that pushes the screen content up.
 * @param {object} props - Component props.
 * @param {object} [props.style] - Container styles.
 * @param {React.ReactNode} props.children - Child components.
 * @returns {React.ReactNode} KeyboardAvoidingContainer component.
 */
export const KeyboardAvoidingContainer = ({ style, children }) => {
	const containerRef = useRef(null);
	const [keyboardVerticalOffset, setKeyboardVerticalOffset] = useState(0);

	const handleLayout = () => {
		containerRef.current?.measureInWindow((x, y) => setKeyboardVerticalOffset(y));
	};

	return (
		<View ref={containerRef} style={style} onLayout={handleLayout}>
			<KeyboardAvoidingView
				style={styles.fill}
				behavior="padding"
				keyboardVerticalOffset={keyboardVerticalOffset}
			>
				{children}
			</KeyboardAvoidingView>
		</View>
	);
};

const styles = StyleSheet.create({
	fill: {
		flex: 1
	}
});
