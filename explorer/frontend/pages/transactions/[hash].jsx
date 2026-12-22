import { fetchPriceByDate } from '@/app/api/stats';
import { fetchTransactionInfo } from '@/app/api/transactions';
import Avatar from '@/app/components/Avatar';
import Card from '@/app/components/Card';
import Field from '@/app/components/Field';
import FieldTimestamp from '@/app/components/FieldTimestamp';
import Section from '@/app/components/Section';
import Separator from '@/app/components/Separator';
import Table from '@/app/components/Table';
import TransactionBodyFields from '@/app/components/TransactionBodyFields';
import TransactionGraphic from '@/app/components/TransactionGraphic';
import ValueAccount from '@/app/components/ValueAccount';
import ValueBlockHeight from '@/app/components/ValueBlockHeight';
import ValueCopy from '@/app/components/ValueCopy';
import ValueLabel from '@/app/components/ValueLabel';
import ValueMosaic from '@/app/components/ValueMosaic';
import ValueTransactionType from '@/app/components/ValueTransactionType';
import { STORAGE_KEY, TRANSACTION_GROUP, TRANSACTION_KIND } from '@/app/constants';
import { UNKNOWN_TRANSACTION_BODY_CONFIG } from '@/app/lib/transaction/common-transaction-body';
import styles from '@/app/styles/pages/TransactionInfo.module.scss';
import {
	createAccountStateChange,
	nullableValueToText,
	numberToShortString,
	truncateDecimals,
	useStorage,
	useUserCurrencyAmount
} from '@/app/utils';
import { transactionInfoPageConfig } from '@/variant/config/transaction-info-page-config';
import { getTransactionTypeInfo } from '@/variant/transaction/transaction-types';
import Head from 'next/head';
import { useTranslation } from 'next-i18next';
import { serverSideTranslations } from 'next-i18next/serverSideTranslations';

export const getServerSideProps = async ({ locale, params }) => {
	const transactionInfo = await fetchTransactionInfo(params.hash);

	if (!transactionInfo) {
		return {
			notFound: true
		};
	}

	return {
		props: {
			transactionInfo,
			...(await serverSideTranslations(locale, ['common']))
		}
	};
};

const TransactionInfo = ({ transactionInfo }) => {
	const { t } = useTranslation();
	const [userCurrency] = useStorage(STORAGE_KEY.USER_CURRENCY, 'USD');
	const amountInUserCurrency = useUserCurrencyAmount(fetchPriceByDate, transactionInfo.amount, userCurrency, transactionInfo.timestamp);
	const amountInUserCurrencyText = amountInUserCurrency === null
		? '-'
		: `~${numberToShortString(truncateDecimals(amountInUserCurrency, 2))}`;
	const { kind, localeKey } = getTransactionTypeInfo(transactionInfo.type);
	const isTransfer = kind === TRANSACTION_KIND.TRANSFER;
	const isAggregate = kind === TRANSACTION_KIND.AGGREGATE;
	const isAccountStateChangeSectionShown = isTransfer || isAggregate;
	const isSignaturesSectionShown = isAggregate;
	const isFeesBreakdownSectionShown = isAggregate && transactionInfoPageConfig.isFeesBreakdownSectionVisible;
	const accountStateChange = createAccountStateChange(transactionInfo.body);

	const accountStateTableColumns = [
		{
			key: 'address',
			size: '20rem',
			renderValue: value => <ValueAccount address={value} size="md" />
		},
		{
			key: 'action',
			size: '10rem',
			renderValue: value => (
				<>
					{value.map((action, index) => (
						<div key={'action' + index}>{t(`label_${action}`)}</div>
					))}
				</>
			)
		},
		{
			key: 'mosaic',
			size: '15rem',
			renderValue: (value, row) => (
				<>
					{value.map((mosaic, index) => (
						<ValueMosaic
							mosaicId={mosaic.id}
							mosaicName={mosaic.name}
							amount={Math.abs(mosaic.amount)}
							direction={row.action[index]}
							key={'mosaic' + index}
							isTickerShown
						/>
					))}
				</>
			)
		}
	];
	const signaturesTableColumns = [
		{
			key: 'signerAddress',
			size: '29rem',
			renderValue: value => <ValueAccount address={value} size="md" />
		},
		{
			key: 'signature',
			size: '40rem',
			renderValue: value => <ValueCopy value={value} />
		}
	];
	const feesBreakdownTableColumns = [
		{
			key: 'type',
			size: '29rem',
			renderValue: value => value === 'totalFee'
				? <strong>{t(`field_${value}`)}</strong>
				: t(`field_${value}`)
		},
		{
			key: 'amount',
			size: '10rem',
			renderValue: value => <ValueMosaic amount={value} isNative />
		}
	];

	return (
		<div className={styles.wrapper}>
			<Head>
				<title>{t('page_transactionInfo', { type: t(localeKey) })}</title>
			</Head>
			<div className="layout-section-row">
				<Section title={t('section_transaction')} className={styles.firstSection} cardClassName={styles.firstSectionCard}>
					<div className="layout-flex-col-fields">
						<Avatar type="transaction" value={transactionInfo.type} size="lg" />
						<Field title={t('field_type')}>
							<ValueTransactionType hideIcon className="value-highlighted" value={transactionInfo.type} />
						</Field>
						<div className="layout-grid-row">
							<Field title={t('field_status')}>
								{transactionInfo.group === TRANSACTION_GROUP.CONFIRMED && (
									<ValueLabel text={t('label_confirmed')} type="confirmed" />
								)}
								{transactionInfo.group === TRANSACTION_GROUP.UNCONFIRMED && (
									<ValueLabel text={t('label_unconfirmed')} type="pending" />
								)}
							</Field>
							<FieldTimestamp value={transactionInfo.timestamp} hasTime />
						</div>
						{!!transactionInfo.amount && (
							<div className="layout-grid-row">
								<Field title={t('field_amount')}>
									<ValueMosaic isNative amount={transactionInfo.amount} />
								</Field>
								<Field title={t('field_amountInUserCurrency', { currency: userCurrency })}>
									<div>{amountInUserCurrencyText}</div>
								</Field>
							</div>
						)}
						<Field title={t('field_fee')}>
							<ValueMosaic isNative amount={transactionInfo.fee} />
						</Field>
					</div>
				</Section>
				<Section className="layout-align-end" cardClassName={styles.secondSectionCard}>
					<div className="layout-flex-col-fields">
						<Field title={t('field_transaction_hash')} description={t('field_transaction_hash_description')}>
							<ValueCopy value={transactionInfo.hash} />
						</Field>
						<Field title={t('field_signer')}>
							<ValueAccount address={transactionInfo.signerAddress} size="sm" />
						</Field>
						<Field title={t('field_transaction_block')} description={t('field_transaction_block_description')}>
							<ValueBlockHeight value={nullableValueToText(transactionInfo.height)} />
						</Field>
						<Field title={t('field_size')}>{nullableValueToText(transactionInfo.size)} B</Field>
						<Field title={t('field_version')}>{nullableValueToText(transactionInfo.version)}</Field>
						<Field title={t('field_signature')}>
							<ValueCopy value={transactionInfo.signature} />
						</Field>
					</div>
				</Section>
			</div>
			<Section title={t('section_transactionBody')} isCardHidden>
				<div className={styles.transactionBody}>
					{transactionInfo.body.map((transaction, index) => {
						const { graphic, bodyFields } = transactionInfoPageConfig.transactions[transaction.type]
							?? UNKNOWN_TRANSACTION_BODY_CONFIG;

						return (
							<Card className="layout-flex-row-mobile-col" key={index}>
								<TransactionGraphic transaction={transaction} target={graphic.target} />
								<Separator />
								<TransactionBodyFields transaction={transaction} fields={bodyFields} />
							</Card>
						);
					})}
				</div>
			</Section>
			{isAccountStateChangeSectionShown && (
				<Section title={t('section_accountStateChange')}>
					<Table data={accountStateChange} columns={accountStateTableColumns} isLastPage />
				</Section>
			)}
			{isSignaturesSectionShown && (
				<Section title={t('section_signatures')}>
					<Table
						data={transactionInfo.cosignatures}
						columns={signaturesTableColumns}
						isLastPage
						isColumnsStacked
					/>
				</Section>
			)}
			{isFeesBreakdownSectionShown && (
				<Section title={t('section_feesBreakdown')}>
					<Table
						data={transactionInfo.feesBreakdown}
						columns={feesBreakdownTableColumns}
						isLastPage
						isHeaderHidden
						isColumnsStacked
					/>
				</Section>
			)}
		</div>
	);
};

export default TransactionInfo;
