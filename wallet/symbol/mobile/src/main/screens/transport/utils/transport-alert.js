import { TransportValidationResult } from '../types/TransportValidation';
import { $t } from '@/app/localization';

/** @typedef {import('@/app/types/Alert').AlertData} AlertData */
/** @typedef {import('@/app/types/Network').NetworkIdentifier} NetworkIdentifier */

/**
 * Creates alert data from a parse error or a validation result.
 * @param {Error | null} error - Parse error, or null if parsing succeeded.
 * @param {string | null} validationResult - A {@link TransportValidationResult} value, or null if valid.
 * @param {object} context - Context required to build alert messages.
 * @param {import('./transport-actions').TransportUriObject | null} context.transportUriObject - The parsed transport URI object.
 * @param {NetworkIdentifier} context.networkIdentifier - Current network identifier.
 * @returns {AlertData} The alert data.
 */
export const createTransportAlertData = (error, validationResult, { transportUriObject, networkIdentifier }) => {
	if (error) {
		return {
			isVisible: true,
			text: $t('screen_transport_alert_parseError_description', { message: error.message }),
			variant: 'danger'
		};
	}

	switch (validationResult) {
	case TransportValidationResult.UNSUPPORTED_CHAIN:
		return {
			isVisible: true,
			text: $t('screen_transport_alert_chainNameSupport_description', { chainName: transportUriObject.chainName }),
			variant: 'warning'
		};
	case TransportValidationResult.INACTIVE_CHAIN:
		return {
			isVisible: true,
			text: $t('screen_transport_alert_chainNameActive_description', { chainName: transportUriObject.chainName }),
			variant: 'warning'
		};
	case TransportValidationResult.NETWORK_MISMATCH:
		return {
			isVisible: true,
			text: $t('screen_transport_alert_networkIdentifierMismatch_description', {
				requestNetwork: transportUriObject.networkIdentifier,
				currentNetwork: networkIdentifier
			}),
			variant: 'warning'
		};
	case TransportValidationResult.CHAIN_ID_MISMATCH:
		return {
			isVisible: true,
			text: $t('screen_transport_alert_chainIdMismatch_description'),
			variant: 'warning'
		};
	default:
		return { isVisible: false };
	}
};
