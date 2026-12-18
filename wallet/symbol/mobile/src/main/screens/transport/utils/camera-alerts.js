import { $t } from '@/app/localization';

/** @typedef {import('@/app/types/Alert').AlertData} AlertData */

/**
 * Creates alert data for camera status feedback.
 * Permission is checked first, then device availability.
 * @param {boolean} hasPermission - Whether camera permission has been granted.
 * @param {object|null} device - The camera device object, or null if unavailable.
 * @returns {AlertData} The alert data.
 */
export const createCameraAlertData = (hasPermission, device) => {
	if (!hasPermission) {
		return {
			isVisible: true,
			text: $t('screen_transport_alert_noPermission_description'),
			variant: 'warning'
		};
	}

	if (device == null) {
		return {
			isVisible: true,
			text: $t('screen_transport_alert_noDevice_description'),
			variant: 'warning'
		};
	}

	return {
		isVisible: false
	};
};
