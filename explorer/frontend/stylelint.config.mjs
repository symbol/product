import { createRequire } from 'node:module';
// stylelint-config-rational-order is unmaintained and its plugin cannot be loaded by stylelint 17+,
// so only its property groups are reused here and enforced by stylelint-order directly
const require = createRequire(import.meta.url);
const rationalOrderGroups = require('stylelint-config-rational-order/config/configCreator')();
const rationalOrderSpecialProperties = require('stylelint-config-rational-order/groups/special');

export default {
	extends: ['stylelint-config-standard-scss'],
	plugins: ['stylelint-order'],
	rules: {
		'order/properties-order': rationalOrderGroups,
		'property-no-unknown': [true, { ignoreProperties: rationalOrderSpecialProperties }],
		'font-family-no-missing-generic-family-keyword': null,
		'font-family-name-quotes': 'always-unless-keyword',
		'color-function-notation': 'legacy',
		'color-function-alias-notation': null,
		'selector-class-pattern': '([a-z]+([A-Z][a-z0-9]+)*)',
		'selector-id-pattern': '([a-z]+([A-Z][a-z0-9]+)*)'
	}
};
