import { $t } from '@/app/localization';
import { ContactListType } from '@/app/screens/address-book/types/AddressBook';

/** @typedef {import('@/app/types/Alert').AlertData} AlertData */

/**
 * Creates alert data for contact list type selection.
 * @param {string} listType - The selected list type (whitelist or blacklist).
 * @returns {AlertData} The alert data.
 */
export const createContactListTypeAlertData = listType => {
	if (listType === ContactListType.WHITELIST) {
		return {
			isVisible: true,
			text: $t('screen_addressBook_manageContact_alert_whitelist_description'),
			variant: 'success'
		};
	}

	return {
		isVisible: true,
		text: $t('screen_addressBook_manageContact_alert_blacklist_description'),
		variant: 'danger'
	};
};

/**
 * Creates alert data for blacklisted contact in contact details.
 * @param {boolean} isBlackListed - Whether the contact is blacklisted.
 * @returns {AlertData} The alert data.
 */
export const createBlacklistAlertData = isBlackListed => {
	if (!isBlackListed) {
		return {
			isVisible: false
		};
	}

	return {
		isVisible: true,
		text: $t('screen_addressBook_contactDetails_alert_blacklist_description'),
		variant: 'danger'
	};
};
