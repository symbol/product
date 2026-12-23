import ButtonClose from './ButtonClose';
import Modal from './Modal';
import styles from '@/app/styles/components/ModalDialog.module.scss';

/** @typedef {import('react')} React */

/**
 * ModalDialog component. A modal with a title, content and a close button.
 * @param {object} props - Component props.
 * @param {React.ReactNode} props.children - The content of the modal.
 * @param {string} [props.className] - The class name of the modal.
 * @param {string} [props.title] - The modal title.
 * @param {boolean} props.isVisible - Whether the modal is shown.
 * @param {function(): void} props.onClose - The callback fired when the modal is closed.
 * @returns {JSX.Element} ModalDialog component.
 */
const ModalDialog = ({ children, className, title, isVisible, onClose }) => (
	<Modal className={`${styles.modalDialog} ${className}`} isVisible={isVisible} onClose={onClose}>
		<h4>{title}</h4>
		<div className={styles.content}>{children}</div>
		<ButtonClose className={styles.buttonClose} onClick={onClose} />
	</Modal>
);

export default ModalDialog;
