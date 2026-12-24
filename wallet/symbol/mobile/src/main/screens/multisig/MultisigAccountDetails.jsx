import { CosignatoryList, CosignatureCounter } from './components';
import {
	AccountInfoCard,
	ButtonPlain,
	Card,
	Divider,
	EmptyListMessage,
	Field,
	Screen,
	SendReceiveButtons,
	Spacer,
	Stack,
	StyledText,
	TokenListItem
} from '@/app/components';
import { useAccountDisplayData, useAsyncManager, useWalletController } from '@/app/hooks';
import { PlatformUtils } from '@/app/lib/platform/PlatformUtils';
import { $t } from '@/app/localization';
import { Router } from '@/app/router/Router';
import { createAccountAddressQr, createExplorerAccountUrl, createTokenDisplayData } from '@/app/utils';
import { multisigScreenConfig } from '@/brand/config/multisig-screen-config';
import React from 'react';

/** @typedef {import('@/app/types/Network').ChainName} ChainName */

/**
 * Returns the display name for a multisig account.
 * @param {string|null} name - The account name from address book or wallet.
 * @returns {string} The display name.
 */
const getAccountNameText = name => {
	return name ?? $t('screen_multisig_title_defaultAccountName');
};

/**
 * MultisigAccountDetails screen component. Displays details of a multisig account including
 * address, approval thresholds, cosignatories, and token balances. Provides navigation to
 * send transactions, block explorer, and account modification.
 * @param {object} props - Component props.
 * @param {object} props.route - React Navigation route object.
 * @param {object} props.route.params - Route parameters.
 * @param {ChainName} props.route.params.chainName - The blockchain name.
 * @param {string} props.route.params.accountAddress - The multisig account address.
 * @param {object} [props.route.params.preloadedData] - Preloaded account data to avoid initial fetch.
 * @returns {React.ReactNode} MultisigAccountDetails component.
 */
export const MultisigAccountDetails = ({ route }) => {
	const { chainName, accountAddress, preloadedData } = route.params;
	const walletController = useWalletController(chainName);
	const { networkIdentifier } = walletController;
	const { multisig: multisigModule } = walletController.modules;

	// Fetch multisig account data
	const dataManager = useAsyncManager({
		callback: async () => multisigModule.fetchAccountInfo(accountAddress),
		defaultData: preloadedData
	});
	const { data } = dataManager;

	// Account info
	const { address, minApproval, minRemoval, cosignatories } = data;
	const accountDisplayData = useAccountDisplayData(address, chainName);
	const accountNameText = getAccountNameText(accountDisplayData.name);

	// Tokens
	const tokens = data?.tokens || [];
	const tokensDisplayData = tokens.map(token => createTokenDisplayData(token, chainName, networkIdentifier));

	// Send/Receive buttons
	const receiveQrData = createAccountAddressQr({
		address,
		chainName,
		networkIdentifier
	});
	const openSendScreen = () => Router.goToSend({
		params: {
			chainName,
			senderAddress: address
		}
	});

	// Block explorer
	const explorerUrl = createExplorerAccountUrl(
		chainName,
		networkIdentifier,
		address
	);
	const openBlockExplorer = () => PlatformUtils.openLink(explorerUrl);

	// Modify account
	const openModifyScreen = () => Router.goToModifyMultisigAccount({
		params: {
			chainName,
			accountAddress,
			preloadedData: data
		}
	});

	// Handlers
	const handleTokenPress = token => {
		Router.goToTokenDetails({ params: { chainName, tokenId: token.id, accountAddress: address, preloadedData: token } });
	};

	return (
		<Screen refresh={{ onRefresh: dataManager.call, isRefreshing: dataManager.isLoading }}>
			<Spacer>
				<Stack gap="l">
					<Stack>
						<AccountInfoCard
							address={address}
							name={accountNameText}
							chainName={chainName}
							imageId={accountDisplayData.imageId}
						/>
						<SendReceiveButtons
							accountAddress={address}
							chainName={chainName}
							receiveQrData={receiveQrData}
							onSendPress={openSendScreen}
						/>
					</Stack>
					<Stack gap="s">
						<StyledText type="title">
							{$t('screen_multisig_title_multisigInfo')}
						</StyledText>
						<Card>
							<Spacer>
								<Stack>
									<Field title={$t('fieldTitle_minApprovals')}>
										<CosignatureCounter
											variant="min-approval"
											value={minApproval}
											total={cosignatories.length}
										/>
									</Field>
									{multisigScreenConfig.isMinRemovalSupported && (
										<Field title={$t('fieldTitle_minRemovals')}>
											<CosignatureCounter
												variant="min-removal"
												value={minRemoval}
												total={cosignatories.length}
											/>
										</Field>
									)}
									<Field title={$t('fieldTitle_accountCosignatories')}>
										<CosignatoryList
											cosignatories={cosignatories}
											chainName={chainName}
										/>
									</Field>
								</Stack>
							</Spacer>
						</Card>
					</Stack>
					<Stack gap="s">
						<StyledText type="title">
							{$t('screen_multisig_title_tokens')}
						</StyledText>
						{tokens.map((token, index) => {
							const tokenDisplayData = tokensDisplayData[index];

							return (
								<TokenListItem
									key={token.id}
									name={tokenDisplayData.nameText}
									amount={tokenDisplayData.amount}
									imageId={tokenDisplayData.imageId}
									onPress={() => handleTokenPress(token)}
								/>
							);
						})}
						{tokens.length === 0 && (
							<EmptyListMessage />
						)}
					</Stack>
					<Divider />
					<ButtonPlain
						icon="block-explorer"
						text={$t('button_openTransactionInExplorer')}
						onPress={openBlockExplorer}
					/>
					<ButtonPlain
						icon="edit"
						text={$t('button_modifyAccount')}
						onPress={openModifyScreen}
					/>
				</Stack>
			</Spacer>
		</Screen >
	);
};
