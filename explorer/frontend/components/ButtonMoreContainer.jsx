import ButtonMore from './ButtonMore';
import ModalDialog from './ModalDialog';
import styles from '@/app/styles/components/ButtonMoreContainer.module.scss';
import { useToggle } from '@/app/utils';
import { useTranslation } from 'next-i18next/pages';

/** @typedef {import('react')} React */

/**
 * ButtonMoreContainer component. A container component that displays content alongside a button for opening a modal with more content.
 * @param {object} props - Component props.
 * @param {string} [props.className] - The class name of the container.
 * @param {string} props.title - The modal title.
 * @param {React.ReactNode} props.modalContent - The content of the modal.
 * @param {React.ReactNode} props.children - The content displayed next to the button.
 * @returns {JSX.Element} ButtonMoreContainer component.
 */
const ButtonMoreContainer = ({ className, title, modalContent, children }) => {
	const { t } = useTranslation();
	const [isModalOpen, toggleModal] = useToggle(false);

	return (
		<div className={`${styles.buttonMoreContainer} ${className}`}>
			<div className={styles.content}>{children}</div>
			<ButtonMore className={styles.buttonMore} text={t('button_viewMore')} onClick={toggleModal} />
			<ModalDialog title={title} isVisible={isModalOpen} onClose={toggleModal}>
				{modalContent}
			</ModalDialog>
		</div>
	);
};

export default ButtonMoreContainer;
