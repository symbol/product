import { StateHashDetails } from './StateHashDetails';
import ButtonMoreContainer from '@/app/components/ButtonMoreContainer';
import Field from '@/app/components/Field';
import ValueCopy from '@/app/components/ValueCopy';
import { useTranslation } from 'next-i18next/pages';

/** @typedef {import('../types/Block').SymbolBlockInfo} SymbolBlockInfo */

/**
 * BlockHashFields component. Displays the transactions root hash, the statements root hash and the state hash of a block.
 * @param {object} props - Component props.
 * @param {SymbolBlockInfo} props.blockInfo - The block the hashes belong to.
 * @returns {JSX.Element} BlockHashFields component.
 */
export const BlockHashFields = ({ blockInfo }) => {
	const { t } = useTranslation();

	return (
		<>
			<Field title={t('field_transactionsHash')} description={t('field_transactionsHash_description')}>
				<ValueCopy value={blockInfo.transactionsHash} />
			</Field>
			<Field title={t('field_receiptsHash')} description={t('field_receiptsHash_description')}>
				<ValueCopy value={blockInfo.receiptsHash} />
			</Field>
			<Field title={t('field_stateHash')} description={t('field_stateHash_description')}>
				<ButtonMoreContainer
					title={t('field_stateHash')}
					modalContent={<StateHashDetails stateHashes={blockInfo.stateHashes} />}
				>
					<ValueCopy value={blockInfo.stateHash} />
				</ButtonMoreContainer>
			</Field>
		</>
	);
};
