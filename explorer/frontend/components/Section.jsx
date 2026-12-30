import Card from './Card';
import styles from '@/app/styles/components/Section.module.scss';
import { useState } from 'react';

const Section = ({ children, title, tabs, className, cardClassName, isCardHidden }) => {
	const [selectedTabIndex, setSelectedTabIndex] = useState(0);
	const content = tabs
		? tabs.map((item, index) => (
			<div key={index} className={styles.tabContent} hidden={index !== selectedTabIndex}>
				{item.content}
			</div>
		))
		: children;

	const getTabStyle = tabIndex => (selectedTabIndex == tabIndex ? `${styles.tab} ${styles.tab__active}` : styles.tab);

	return (
		<div className={`${styles.section} ${className}`}>
			<div className={styles.titleRow}>
				<h3>{title}</h3>
				{!!tabs && tabs.length > 1 && (
					<div className={styles.tabs}>
						{tabs.map((item, index) => (
							<div key={index} className={getTabStyle(index)} onClick={() => setSelectedTabIndex(index)}>
								{item.label}
							</div>
						))}
					</div>
				)}
			</div>
			{isCardHidden ? content : <Card className={cardClassName}>{content}</Card>}
		</div>
	);
};

export default Section;
