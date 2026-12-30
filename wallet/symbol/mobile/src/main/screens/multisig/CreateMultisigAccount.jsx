import { AddCosignatoryDialog, ApprovalForm, CosignatoryForm } from './components';
import { useCosignatureInput, useMultisigTransaction, useMultisigTransactionState } from './hooks';
import { createCurrentAccountAlertData, createMinApprovalAlertData } from './utils';
import {
	Alert,
	Button,
	Checkbox,
	Divider,
	SelectAccount,
	Spacer,
	Stack,
	StyledText,
	TransactionScreenTemplate
} from '@/app/components';
import { useStandardTransactionWorkflow } from '@/app/components/templates/TransactionScreenTemplate/hooks';
import { useAccountBalances, useAccountMultisigStates, useTransactionFees, useWalletController } from '@/app/hooks';
import { $t } from '@/app/localization';
import { Router } from '@/app/router/Router';
import { getReservedAmountsInfo } from '@/app/utils';
import { FeeSelector } from '@/brand/components/FeeSelector';
import React, { useMemo, useState } from 'react';

/** @typedef {import('@/app/types/Network').ChainName} ChainName */
/** @typedef {import('@/app/types/Transaction').TransactionFeeTierLevel} TransactionFeeTierLevel */

/** @type {TransactionFeeTierLevel} */
const DEFAULT_TRANSACTION_SPEED = 'medium';

/**
 * CreateMultisigAccount screen component. Provides the interface for creating a new multisig account
 * by converting a wallet account, adding cosignatories, and configuring approval thresholds.
 * @param {object} props - Component props.
 * @param {object} props.route - React Navigation route object.
 * @param {object} props.route.params - Route parameters.
 * @param {ChainName} props.route.params.chainName - The blockchain name.
 * @returns {React.ReactNode} CreateMultisigAccount component.
 */
export const CreateMultisigAccount = props => {
	const { chainName } = props.route.params;
	const walletController = useWalletController(chainName);
	const {
		accounts,
		networkIdentifier,
		networkProperties,
		currentAccount,
		ticker
	} = walletController;

	// Account to convert
	const { accountBalances } = useAccountBalances(walletController);
	const { accountMultisigStates, accountCosignatoryStates } = useAccountMultisigStates(walletController);
	const accountOptions = accounts[networkIdentifier].map(({ publicKey, address }) => ({
		publicKey,
		address,
		balance: accountBalances[publicKey].balance,
		isDisabled: accountMultisigStates[publicKey] || accountCosignatoryStates[publicKey]
	}));
	const [multisigAccountPublicKey, setMultisigAccountPublicKey] = useState(null);
	const multisigAccount = accountOptions.find(option => option.publicKey === multisigAccountPublicKey) ?? null;

	// Form state
	const defaultCosignatories = useMemo(() => [currentAccount.address], [currentAccount]);
	const {
		minApproval,
		minRemoval,
		cosignatories,
		changeMinApproval,
		changeMinRemoval,
		addCosignatory,
		removeCosignatory,
		reset: resetFlow
	} = useMultisigTransactionState({ cosignatories: defaultCosignatories });
	const cosignatoriesCount = cosignatories.length;
	const [isSharedAccountConfirmed, setIsSharedAccountConfirmed] = useState(false);

	// Cosignatory input dialog
	const {
		cosignatoryInput,
		inputCosignatory,
		cosignatoryValidators,
		changeInputValidity,
		isInputDialogVisible,
		openInputDialog,
		closeInputDialog,
		submitInput
	} = useCosignatureInput({
		walletController,
		multisigAccountAddress: multisigAccount?.address ?? null,
		cosignatories,
		onNewCosignerSubmit: addCosignatory
	});

	// Alerts
	const currentAccountAlert = createCurrentAccountAlertData(cosignatories, currentAccount, multisigAccount?.address);
	const minApprovalAlert = createMinApprovalAlertData(minApproval, cosignatoriesCount);

	// Transaction creation and preview
	const {
		createConversionTransaction,
		getConfirmationPreview
	} = useMultisigTransaction({
		walletController,
		multisigAccount,
		cosignatories,
		minApproval,
		minRemoval
	});

	// Transaction fees
	const [transactionSpeed, setTransactionSpeed] = useState(DEFAULT_TRANSACTION_SPEED);
	const { data: transactionFees, reservedAmounts, isReady: isFeesReady } = useTransactionFees({
		createTransaction: createConversionTransaction,
		walletController,
		isActive: !!multisigAccount && cosignatoriesCount > 0,
		dependencies: [multisigAccountPublicKey, cosignatoriesCount, minApproval, minRemoval],
		transactionFeeTierLevel: transactionSpeed,
		senderAccountInfo: multisigAccount
	});
	const reservedAmountsInfo = getReservedAmountsInfo({
		reservedAmounts,
		signerAccountInfo: multisigAccount,
		senderAccountInfo: multisigAccount,
		networkProperties
	});

	// Derived state
	const isButtonDisabled = !isFeesReady
		|| cosignatoriesCount === 0
		|| !multisigAccount
		|| reservedAmountsInfo?.isBalanceSufficient === false
		|| !isSharedAccountConfirmed;

	// Handlers
	const selectMultisigAccount = publicKey => {
		const { address } = accountOptions.find(option => option.publicKey === publicKey);
		setMultisigAccountPublicKey(publicKey);
		removeCosignatory(address);
	};
	const handleTransactionSendComplete = () => {
		resetFlow();
		Router.goToHome();
	};

	// Transaction Workflow
	const workflow = useStandardTransactionWorkflow({
		createTransaction: createConversionTransaction,
		walletController,
		accountPublicKey: multisigAccountPublicKey,
		transactionFeeTiers: transactionFees,
		transactionFeeTierLevel: transactionSpeed
	});

	return (
		<TransactionScreenTemplate
			isSendButtonDisabled={isButtonDisabled}
			isLoading={false}
			getConfirmationPreview={getConfirmationPreview}
			onComplete={handleTransactionSendComplete}
			walletController={walletController}
			workflow={workflow}
			isCustomSendButtonUsed={true}
			confirmDialogTitle={$t('screen_multisig_create_dialog_confirm_title')}
			confirmDialogText={$t('screen_multisig_create_dialog_confirm_description', {
				address: multisigAccount?.address,
				cosignatoriesCount
			})}
			modals={(
				<AddCosignatoryDialog
					isVisible={isInputDialogVisible}
					value={cosignatoryInput}
					validators={cosignatoryValidators}
					chainName={chainName}
					onChange={inputCosignatory}
					onValidityChange={changeInputValidity}
					onConfirm={submitInput}
					onCancel={closeInputDialog}
				/>
			)}
		>
			{buttonProps => (
				<Spacer bottom="l">
					<Stack gap="l">
						<Stack>
							<Stack gap="none">
								<StyledText type="title">
									{$t('screen_multisig_create_title_intro')}
								</StyledText>
								<StyledText type="body">
									{$t('screen_multisig_create_description_intro')}
								</StyledText>
							</Stack>
							<SelectAccount
								label={$t('screen_multisig_create_inputLabel_accountToConvert')}
								value={multisigAccountPublicKey}
								accounts={accountOptions}
								chainName={chainName}
								onChange={selectMultisigAccount}
							/>
						</Stack>

						<Divider />

						<CosignatoryForm
							description={$t('screen_multisig_create_description_cosignatory')}
							alert={currentAccountAlert}
							cosignatories={cosignatories}
							chainName={chainName}
							onRemove={removeCosignatory}
							onAddPress={openInputDialog}
						/>

						<Divider />

						<ApprovalForm
							alert={minApprovalAlert}
							minApproval={minApproval}
							minRemoval={minRemoval}
							cosignatoriesCount={cosignatoriesCount}
							onMinApprovalChange={changeMinApproval}
							onMinRemovalChange={changeMinRemoval}
						/>
						
						<Stack gap="s">
							{transactionFees && (
								<FeeSelector
									feeTiers={transactionFees}
									value={transactionSpeed}
									ticker={ticker}
									networkProperties={networkProperties}
									reservedAmountsInfo={reservedAmountsInfo}
									onChange={setTransactionSpeed}
								/>
							)}
							<Alert
								variant="warning"
								body={$t('screen_multisig_create_alert_sharedAccountWarning_description')}
							/>
							<Checkbox
								text={$t('screen_multisig_create_checkbox_sharedAccountConfirm')}
								value={isSharedAccountConfirmed}
								onChange={setIsSharedAccountConfirmed}
							/>
						</Stack>

						<Button {...buttonProps} />
					</Stack>
				</Spacer>
			)}
		</TransactionScreenTemplate>
	);
};
