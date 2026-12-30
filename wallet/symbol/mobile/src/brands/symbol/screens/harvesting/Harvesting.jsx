import { HarvestingForm, HarvestingStatus, HarvestingSummary } from './components';
import {
	useHarvestingFormState,
	useHarvestingStatus,
	useHarvestingSummary,
	useHarvestingTransaction,
	useRandomNode
} from './hooks';
import { HarvestingAction } from './types/Harvesting';
import {
	createConfirmationDialogData,
	createHarvestingActionConfig,
	createHarvestingStatusViewModel,
	getActionButtonText,
	getHarvestingEligibility
} from './utils';
import {
	Button,
	SelectTransactionSender,
	Spacer,
	Stack,
	StyledText,
	TransactionScreenTemplate
} from '@/app/components';
import { useStandardTransactionWorkflow } from '@/app/components/templates/TransactionScreenTemplate/hooks';
import {
	useInit,
	useRefresh,
	useTransactionFees,
	useTransactionSender,
	useWalletController,
	useWalletRefreshLifecycle
} from '@/app/hooks';
import { $t } from '@/app/localization';
import { getReservedAmountsInfo } from '@/app/utils';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import Animated, { FadeInDown } from 'react-native-reanimated';

/**
 * Harvesting screen component. Provides the interface for viewing and managing
 * delegated harvesting including status, summary, and start/stop controls.
 * @returns {React.ReactNode} Harvesting component.
 */
export const Harvesting = () => {
	const walletController = useWalletController();
	const { ticker, isWalletReady, chainName, networkProperties } = walletController;

	// Custom status to feedback pending state after sending start/stop transaction until next status load
	const [isPendingTransaction, setIsPendingTransaction] = useState(false);

	// Sender selection (current or multisig)
	const {
		options: senderOptions,
		value: senderAddress,
		changeValue: setSenderAddress,
		selectedAccount,
		load: loadSenderOptions,
		reset: resetSenderOptions
	} = useTransactionSender(walletController);

	// Node list
	const {
		randomNodeUrl,
		load: loadNodes,
		reset: resetNodes
	} = useRandomNode(walletController);

	// Form State
	const {
		nodeUrl,
		feeLevel,
		setNodeUrl,
		setFeeLevel
	} = useHarvestingFormState({ nodeUrl: randomNodeUrl });

	// Account harvesting status
	const {
		harvestingStatus,
		isLoading: isStatusLoading,
		load: loadStatus,
		reset: resetStatus
	} = useHarvestingStatus(walletController, selectedAccount);

	// Summary
	const {
		summaryViewModel,
		isLoading: isSummaryLoading,
		load: loadSummary,
		reset: resetSummary
	} = useHarvestingSummary(walletController, senderAddress);

	// Eligibility
	const eligibility = getHarvestingEligibility(selectedAccount, networkProperties?.networkCurrency?.divisibility);

	// View Models
	const actionConfig = createHarvestingActionConfig(harvestingStatus, eligibility.isEligible);
	const { actionType, isNodeSelectorVisible, isActionButtonVisible } = actionConfig;
	const statusViewModel = createHarvestingStatusViewModel({
		harvestingStatus,
		eligibility,
		isPendingTransaction
	});
	const confirmDialogData = createConfirmationDialogData(actionType);
	const buttonText = getActionButtonText(actionType);

	// Transaction Creation
	const {
		createStartTransaction,
		createStopTransaction,
		getConfirmationPreview
	} = useHarvestingTransaction({ walletController, selectedNodeUrl: nodeUrl, actionType, harvesterAddress: senderAddress });
	const createTransaction = useCallback(async () => {
		if (actionType === HarvestingAction.START)
			return createStartTransaction();

		return createStopTransaction();
	}, [actionType, createStartTransaction, createStopTransaction]);

	// Transaction Fees
	const isStartReady = actionType === HarvestingAction.START && !!nodeUrl;
	const isStopReady = actionType === HarvestingAction.STOP;
	const { data: transactionFees, reservedAmounts, isReady: isFeesReady } = useTransactionFees({
		createTransaction,
		walletController,
		isActive: isStartReady || isStopReady,
		dependencies: [actionType, nodeUrl, senderAddress],
		transactionFeeTierLevel: feeLevel,
		senderAccountInfo: selectedAccount
	});
	const reservedAmountsInfo = getReservedAmountsInfo({
		reservedAmounts,
		signerAccountInfo: walletController.currentAccountInfo,
		senderAccountInfo: selectedAccount,
		networkProperties
	});

	// Derived State
	const isManageSectionVisible = isActionButtonVisible && !isPendingTransaction && !!transactionFees;
	const isLoading = isStatusLoading || isSummaryLoading;
	const isButtonDisabled = !isFeesReady
		|| isLoading
		|| isPendingTransaction
		|| (actionType === HarvestingAction.START
			&& !nodeUrl)
		|| reservedAmountsInfo?.isBalanceSufficient === false;

	// Initialization and loading subscription
	const loadAll = useCallback(() => {
		setIsPendingTransaction(false);
		walletController.fetchAccountInfo();
		loadSenderOptions();
		loadStatus();
		loadSummary();
		loadNodes();
	}, [walletController, loadSenderOptions, loadStatus, loadSummary, loadNodes]);
	const clearAll = useCallback(() => {
		setIsPendingTransaction(false);
		resetSenderOptions();
		resetStatus();
		resetSummary();
		resetNodes();
	}, [resetSenderOptions, resetStatus, resetSummary, resetNodes]);
	useWalletRefreshLifecycle({ 
		walletController,
		onRefresh: loadAll,
		onClear: clearAll
	});
	const { refresh, isRefreshing } = useRefresh(loadAll, isLoading);
	useInit(loadAll, isWalletReady);

	// Reload account-scoped data when the selected sender changes (skip the initial mount handled by loadAll)
	const isInitialSenderRender = useRef(true);
	useEffect(() => {
		if (isInitialSenderRender.current) {
			isInitialSenderRender.current = false;

			return;
		}

		if (!isWalletReady)
			return;

		setIsPendingTransaction(false);
		loadStatus();
		loadSummary();
	}, [senderAddress]);

	// Handlers
	const handleTransactionSendSuccess = useCallback(() => {
		setIsPendingTransaction(true);
	}, []);

	// Transaction Workflow
	const workflow = useStandardTransactionWorkflow({
		createTransaction,
		walletController,
		transactionFeeTiers: transactionFees,
		transactionFeeTierLevel: feeLevel,
		onSendSuccess: handleTransactionSendSuccess
	});

	return (
		<TransactionScreenTemplate
			isSendButtonDisabled={isButtonDisabled}
			isLoading={false}
			getConfirmationPreview={getConfirmationPreview}
			walletController={walletController}
			workflow={workflow}
			isCustomSendButtonUsed={true}
			confirmDialogTitle={confirmDialogData.title}
			confirmDialogText={confirmDialogData.text}
			refresh={{ onRefresh: refresh, isRefreshing }}
		>
			{buttonProps => (
				<Spacer bottom="l">
					<Stack gap="l">
						{/* Title and description */}
						<Stack gap="none">
							<StyledText type="title">
								{$t('screen_harvesting_title_intro')}
							</StyledText>
							<StyledText type="body">
								{$t('screen_harvesting_description_intro')}
							</StyledText>
						</Stack>

						{/* Sender section */}
						<Stack gap="none">
							<StyledText type="title">{$t('screen_harvesting_title_account')}</StyledText>
							<SelectTransactionSender
								value={senderAddress}
								options={senderOptions}
								chainName={chainName}
								onChange={setSenderAddress}
							/>
						</Stack>

						{/* Status section */}
						<Stack gap="none">
							<StyledText type="title">
								{$t('screen_harvesting_title_status')}
							</StyledText>
							<HarvestingStatus
								statusViewModel={statusViewModel}
								isLoading={isLoading}
							/>
						</Stack>

						{/* Summary section */}
						<Stack gap="none">
							<StyledText type="title">
								{$t('screen_harvesting_title_harvested')}
							</StyledText>
							<HarvestingSummary
								summaryViewModel={summaryViewModel}
								ticker={ticker}
							/>
						</Stack>

						{/* Manage section */}
						{isManageSectionVisible && (
							<Animated.View entering={FadeInDown}>
								<Stack>
									<Stack gap="none">
										<StyledText type="title">
											{$t('screen_harvesting_title_manage')}
										</StyledText>
										<HarvestingForm
											nodeUrl={nodeUrl}
											onNodeUrlChange={setNodeUrl}
											feeTiers={transactionFees}
											feeLevel={feeLevel}
											onFeeLevelChange={setFeeLevel}
											ticker={ticker}
											reservedAmountsInfo={reservedAmountsInfo}
											isNodeSelectorVisible={isNodeSelectorVisible}
											isFeeSelectorVisible={Boolean(transactionFees)}
										/>
									</Stack>
									<Button
										{...buttonProps}
										text={buttonText}
									/>
								</Stack>
							</Animated.View>
						)}
					</Stack>
				</Spacer>
			)}
		</TransactionScreenTemplate>
	);
};
