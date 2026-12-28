import { walletControllers } from '@/app/lib/controller';
import { brandConfig } from '@/brand/config/brand-config';
import { I18n } from 'i18n-js';
import { memoize } from 'lodash';

// Configuration

const DEFAULT_LANGUAGE_CODE = 'en';

const translationGetters = {
	cn: () => require('./locales/cn.json'),
	en: () => require('./locales/en.json'),
	isv: () => require('./locales/isv.json'),
	ja: () => require('./locales/ja.json'),
	ko: () => require('./locales/ko.json'),
	uk: () => require('./locales/uk.json')
	// Require new languages here
};

const languageNames = {
	cn: '汉语',
	en: 'English',
	isv: 'Medžuslovjansky',
	ja: '日本語',
	ko: '한국어',
	uk: 'Українська'
	// Add names for new languages here
};

// Logic 

const i18n = new I18n();

const MISSING_TRANSLATION_BEHAVIOR = 'report';

// Names the missing key in place of the text, and warns while developing, so that a key typo cannot pass unnoticed.
i18n.missingTranslation.register(MISSING_TRANSLATION_BEHAVIOR, (_, scope) => {
	if (__DEV__) {
		// eslint-disable-next-line no-console
		console.warn(`[localization] missing key: ${scope}`);
	}

	return `[missing: ${scope}]`;
});
i18n.missingBehavior = MISSING_TRANSLATION_BEHAVIOR;

const translate = memoize(
	(key, config) => i18n.t(key, config),
	(key, config) => (config ? key + JSON.stringify(config) : key)
);

const loadTranslations = languageCode => {
	const { main, [brandConfig.id]: brandTranslations } = translationGetters[languageCode]();

	return { ...main, ...brandTranslations };
};

const updateConfig = languageCode => {
	let updatedLanguageCode = DEFAULT_LANGUAGE_CODE;

	if (languageCode && Object.prototype.hasOwnProperty.call(translationGetters, languageCode))
		updatedLanguageCode = languageCode;
	

	translate.cache.clear();
	i18n.translations = {
		[updatedLanguageCode]: loadTranslations(updatedLanguageCode),
		[DEFAULT_LANGUAGE_CODE]: loadTranslations(DEFAULT_LANGUAGE_CODE)
	};
	i18n.defaultLocale = DEFAULT_LANGUAGE_CODE;
	i18n.locale = updatedLanguageCode;
	i18n.fallbacks = true;
};

export const initLocalization = () => {
	const languageCode = getCurrentLanguage();
	updateConfig(languageCode);
};

export const getCurrentLanguage = () => {
	return walletControllers.main.modules.localization.currentLanguage;
};

export const setCurrentLanguage = async languageCode => {
	updateConfig(languageCode);
	await walletControllers.main.modules.localization.selectLanguage(languageCode);
};

export const getLanguages = () => {
	return {
		...languageNames
	};
};

export const $t = translate;
