import { fetchBlockInfo, fetchChainStatus } from '@/app/api/blocks';
import { fetchTransactionPage } from '@/app/api/transactions';
import Field from '@/app/components/Field';
import FieldTimestamp from '@/app/components/FieldTimestamp';
import Section from '@/app/components/Section';
import ValueAccount from '@/app/components/ValueAccount';
import ValueBlockStatus from '@/app/components/ValueBlockStatus';
import ValueCopy from '@/app/components/ValueCopy';
import ValueMosaic from '@/app/components/ValueMosaic';
import ValueTransactionSquares, { MAX_TRANSACTION_SQUARES } from '@/app/components/ValueTransactionSquares';
import styles from '@/app/styles/pages/BlockInfo.module.scss';
import { useAsyncCall, useDataManager } from '@/app/utils';
import { blockInfoPageConfig } from '@/variant/config/block-info-page-config';
import Head from 'next/head';
import { useTranslation } from 'next-i18next/pages';
import { serverSideTranslations } from 'next-i18next/pages/serverSideTranslations';
import { useEffect } from 'react';

export const getServerSideProps = async ({ locale, params }) => {
	const blockInfo = await fetchBlockInfo(params.height);

	if (!blockInfo) {
		return {
			notFound: true
		};
	}

	return {
		props: {
			blockInfo,
			...(await serverSideTranslations(locale, ['common']))
		}
	};
};

const BlockInfo = ({ blockInfo }) => {
	const { t } = useTranslation();
	// The fee treemap needs every transaction of the block in a single request, so larger blocks skip it.
	const isTransactionSquaresAvailable = blockInfo.transactionCount <= MAX_TRANSACTION_SQUARES;
	const [fetchTransactionSquares, isTransactionSquaresLoading, transactionSquares] = useDataManager(
		async () => (await fetchTransactionPage({ pageSize: MAX_TRANSACTION_SQUARES, height: blockInfo.height })).data,
		[],
		null,
		isTransactionSquaresAvailable
	);
	const chainStatus = useAsyncCall(fetchChainStatus, null);

	const contentTabs = blockInfoPageConfig.contentSection.tabs.map(({ id, localeKey, Component }) => ({
		label: t(localeKey),
		content: <Component key={id} blockInfo={blockInfo} />
	}));

	useEffect(() => {
		if (isTransactionSquaresAvailable)
			fetchTransactionSquares();
	}, [blockInfo.height]);

	return (
		<div className={styles.wrapper}>
			<Head>
				<title>{t('page_blockInfo', { height: blockInfo.height })}</title>
			</Head>
			<div className="layout-section-row">
				<Section title={t('section_block')} className={styles.firstSection} cardClassName={styles.firstSectionCard}>
					<div className="layout-flex-col-fields">
						<Field title={t('field_height')} description={t('field_height_description')}>
							<div className="value-highlighted">{blockInfo.height}</div>
						</Field>
						<div className="layout-grid-row">
							<Field title={t('field_status')}>
								<ValueBlockStatus block={blockInfo} chainStatus={chainStatus} />
							</Field>
							<FieldTimestamp value={blockInfo.timestamp} hasTime hasSeconds />
						</div>
						<Field title={t('field_totalFee')} description={t('field_totalFee_description')}>
							<ValueMosaic isNative amount={blockInfo.totalFee} />
						</Field>
						<Field title={t('field_transactionFees')}>
							<ValueTransactionSquares
								isTransactionPreviewEnabled
								data={transactionSquares}
								transactionCount={blockInfo.transactionCount}
								isLoading={isTransactionSquaresLoading}
								className={styles.valueTransactionSquares}
							/>
						</Field>
					</div>
				</Section>
				<Section className="layout-align-end" cardClassName={styles.secondSectionCard}>
					<div className="layout-flex-col-fields">
						<Field title={t('field_harvester')} description={t('field_harvester_description')}>
							<ValueAccount address={blockInfo.harvester} size="sm" />
						</Field>
						<Field title={t('field_transactions')}>{blockInfo.transactionCount}</Field>
						<Field title={t('field_size')}>{blockInfo.size} B</Field>
						<Field title={t('field_difficulty')}>{blockInfo.difficulty} %</Field>
						<Field title={t('field_signature')}>
							<ValueCopy value={blockInfo.signature} />
						</Field>
						<Field title={t('field_hash')}>
							<ValueCopy value={blockInfo.hash} />
						</Field>
						{blockInfoPageConfig.fields.map(({ id, Component }) => (
							<Component key={id} blockInfo={blockInfo} />
						))}
					</div>
				</Section>
			</div>
			<Section title={t(blockInfoPageConfig.contentSection.titleLocaleKey)} tabs={contentTabs} />
		</div>
	);
};

export default BlockInfo;
