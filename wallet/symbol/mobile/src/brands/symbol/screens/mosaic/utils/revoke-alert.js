import { $t } from '@/app/localization';

/** @typedef {import('@/app/types/Alert').AlertData} AlertData */

/**
 * Creates alert data for the revoke screen shown when no account other than the creator holds
 * the mosaic, since in that case there is nothing to revoke.
 * @param {number} holderCount - The number of holders the mosaic can be revoked from.
 * @param {boolean} isLoading - Whether the holders are still being fetched.
 * @returns {AlertData} Alert display data.
 */
export const createNoHoldersAlertData = (holderCount, isLoading) => {
	if (isLoading || holderCount > 0)
		return { isVisible: false };

	return {
		isVisible: true,
		text: $t('screen_mosaic_revoke_alert_noHolders_description'),
		variant: 'warning'
	};
};
