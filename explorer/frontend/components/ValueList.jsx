import ButtonMore from './ButtonMore';
import ModalDialog from './ModalDialog';
import styles from '@/app/styles/components/ValueList.module.scss';
import { arrayToText, useToggle } from '@/app/utils';
import { useTranslation } from 'next-i18next/pages';

const ValueList = ({ className, data = [], direction, max, title, renderItem }) => {
	const { t } = useTranslation();
	const [isMenuOpen, toggleMenu] = useToggle(false);
	const isColumn = direction === 'column';
	const directionStyle = isColumn ? styles.listColumn : styles.listRow;
	const slicedList = data.slice(0, max);
	const remainingItemCount = data.length - slicedList.length;
	const isButtonMoreShown = remainingItemCount > 0;

	const renderColumn = data => data.map((item, index) => <div key={index}>{renderItem ? renderItem(item) : item}</div>);

	return (
		<div className={`${directionStyle} ${className}`}>
			{isColumn && renderColumn(slicedList)}
			{!isColumn && arrayToText(slicedList)}
			{isButtonMoreShown && <ButtonMore text={t('button_more', { count: remainingItemCount })} onClick={toggleMenu} />}
			<ModalDialog title={title} isVisible={isMenuOpen} onClose={toggleMenu}>
				{renderColumn(data)}
			</ModalDialog>
		</div>
	);
};

export default ValueList;
