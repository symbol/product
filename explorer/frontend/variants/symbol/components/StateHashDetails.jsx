import styles from './StateHashDetails.module.scss';
import Field from '@/app/components/Field';
import Separator from '@/app/components/Separator';
import ValueCopy from '@/app/components/ValueCopy';
import ValueLabel from '@/app/components/ValueLabel';
import { useTranslation } from 'next-i18next/pages';

/** @typedef {import('../types/Block').StateHash} StateHash */

/**
 * StateHashDetails component. Displays the state hashes of a block, each with a label showing whether it changed since the previous block.
 * @param {object} props - Component props.
 * @param {StateHash[]} props.stateHashes - The state hashes of the block.
 * @returns {JSX.Element} StateHashDetails component.
 */
export const StateHashDetails = ({ stateHashes }) => {
	const { t } = useTranslation();

	return (
		<div className="layout-flex-col-fields">
			<div className={styles.description}>{t('message_stateHashDescription')}</div>
			<Separator />
			{stateHashes.map(({ name, hash, isChanged }) => {
				const labelType = isChanged ? 'changed' : 'unchanged';

				return (
					<div className={styles.item} key={name}>
						<Field
							className={styles.field}
							title={t(`field_stateHash_${name}`)}
							description={t(`field_stateHash_${name}_description`)}
						>
							<ValueCopy value={hash} />
						</Field>
						<ValueLabel isIconHidden type={labelType} text={t(`label_${labelType}`)} />
					</div>
				);
			})}
		</div>
	);
};
