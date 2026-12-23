import styles from '@/app/styles/components/ButtonMore.module.scss';

/**
 * ButtonMore component. A small button used to reveal more content.
 * @param {object} props - Component props.
 * @param {string} [props.className] - The class name of the button.
 * @param {string} props.text - The button text.
 * @param {function(): void} props.onClick - The callback fired on click.
 * @returns {JSX.Element} ButtonMore component.
 */
const ButtonMore = ({ className, text, onClick }) => (
	<div className={`${styles.buttonMore} ${className}`} onClick={onClick}>
		{text}
	</div>
);

export default ButtonMore;
