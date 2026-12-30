import brandNames from '@/contract/brands.json';
import fs from 'fs';
import path from 'path';

// Enforces docs/localization.md on the source locale.

// File locations

const LOCALE_FILE_PATH = path.join(__dirname, '../../src/main/localization/locales/en.json');
const BRANDS_DIRECTORY = path.join(__dirname, '../../src/brands');
const MAIN_SCREENS_DIRECTORY = path.join(__dirname, '../../src/main/screens');
const MAIN_COMPONENT_DIRECTORIES = [
	path.join(__dirname, '../../src/main/components'),
	path.join(__dirname, '../../src/main/app/components')
];

// Locale file sections

const MAIN_SECTION = 'main';

// Element vocabulary (guideline "Elements")

const ELEMENT_WORDS = [
	'dialog', 'alert', 'status', 'item', 'tab', 'step', 'button', 'link', 'checkbox', 'toggle', 'chip', 'widget',
	'inputLabel', 'fieldTitle', 'fieldValue', 'errorMessage', 'validationError',
	'title', 'subtitle', 'description', 'label', 'placeholder', 'hint', 'tooltip', 'message'
];
const GLOBAL_ONLY_ELEMENT_WORDS = [
	'transactionType', 'transactionDescriptionShort', 'transactionGroup', 'transactionStatus',
	'receiptType', 'month', 'feeSpeed', 'screenTitle'
];
const GLOBAL_ELEMENT_WORDS = [...ELEMENT_WORDS, ...GLOBAL_ONLY_ELEMENT_WORDS];

const SEGMENT_PATTERN = /^[A-Za-z][A-Za-z0-9]*$/;
const SECTION_PATTERN = /^[a-z][a-zA-Z0-9]*$/;

// Key owners taken from the filesystem

const toCamelCase = kebabName => kebabName.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());

// Screen folders under a given directory, in camelCase ("address-book" -> "addressBook").
const readScreenFolderNames = screensDirectory => fs.readdirSync(screensDirectory, { withFileTypes: true })
	.filter(entry => entry.isDirectory())
	.map(entry => toCamelCase(entry.name));

const collectComponentFileNames = directory =>
	fs.readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
		if (entry.isDirectory()) 
			return [entry.name, ...collectComponentFileNames(path.join(directory, entry.name))];

		return entry.name.endsWith('.jsx') ? [path.basename(entry.name, '.jsx')] : [];
	});

// Component files and folders under a given directory, in camelCase ("TransactionScreenTemplate" -> "transactionScreenTemplate").
const readComponentNames = componentsDirectory => collectComponentFileNames(componentsDirectory)
	.filter(name => /^[A-Z]/.test(name))
	.map(name => name[0].toLowerCase() + name.slice(1));

const mainScreenFolderNames = readScreenFolderNames(MAIN_SCREENS_DIRECTORY);
const mainComponentNames = MAIN_COMPONENT_DIRECTORIES.flatMap(readComponentNames);
const readBrandScreenFolderNames = brand => readScreenFolderNames(path.join(BRANDS_DIRECTORY, brand, 'screens'));
const readBrandComponentNames = brand => readComponentNames(path.join(BRANDS_DIRECTORY, brand, 'components'));

const screenFolderNames = [...mainScreenFolderNames, ...brandNames.flatMap(readBrandScreenFolderNames)];
const componentNames = [...mainComponentNames, ...brandNames.flatMap(readBrandComponentNames)];

const readBrandUniqueKeyPrefixes = brand => {
	const otherBrands = brandNames.filter(otherBrand => otherBrand !== brand);
	const otherScreenFolderNames = [...mainScreenFolderNames, ...otherBrands.flatMap(readBrandScreenFolderNames)];
	const otherComponentNames = [...mainComponentNames, ...otherBrands.flatMap(readBrandComponentNames)];
	const screenPrefixes = readBrandScreenFolderNames(brand)
		.filter(screenFolderName => !otherScreenFolderNames.includes(screenFolderName))
		.map(screenFolderName => `screen_${screenFolderName}_`);
	const componentPrefixes = readBrandComponentNames(brand)
		.filter(componentName => !otherComponentNames.includes(componentName))
		.map(componentName => `component_${componentName}_`);

	return [...screenPrefixes, ...componentPrefixes];
};

// Key grammar (guideline "Scopes", "Folder and section", "Chaining")

// Chain grammar: <element>_<name>[_<element>[_<name>]].
const getChainViolation = (chainSegments, firstElementWords) => {
	const [element, , subElement] = chainSegments;

	if (chainSegments.length < 2 || chainSegments.length > 4) 
		return 'chain must be <element>_<name>[_<element>[_<name>]]';
	if (!firstElementWords.includes(element)) 
		return `'${element}' is not an element word`;
	if (subElement !== undefined && !ELEMENT_WORDS.includes(subElement)) 
		return `'${subElement}' is not an element word`;

	return null;
};

// Scoped keys: screen_<folder>[_<section>]_<chain>, component_<componentName>[_<section>]_<chain>.
const getScopedKeyViolation = (segments, ownerNames, ownerLabel) => {
	const [, ownerName, ...rest] = segments;

	if (!ownerNames.includes(ownerName)) 
		return `unknown ${ownerLabel} '${ownerName}'`;

	const hasSection = rest.length > 0 && !ELEMENT_WORDS.includes(rest[0]);
	if (hasSection && !SECTION_PATTERN.test(rest[0])) 
		return `section '${rest[0]}' must be camelCase`;

	const chainViolation = getChainViolation(hasSection ? rest.slice(1) : rest, ELEMENT_WORDS);
	if (chainViolation && hasSection)
		return `'${rest[0]}' is not an element word, and as a section: ${chainViolation}`;

	return chainViolation;
};

// Returns the guideline violation for a key, or null when the key is valid.
const getKeyViolation = key => {
	const segments = key.split('_');

	if (segments.some(segment => !SEGMENT_PATTERN.test(segment))) 
		return 'segments must be letters and digits, starting with a letter';
	if (segments[0] === 'screen') 
		return getScopedKeyViolation(segments, screenFolderNames, 'screen folder');
	if (segments[0] === 'component') 
		return getScopedKeyViolation(segments, componentNames, 'component');

	return getChainViolation(segments, GLOBAL_ELEMENT_WORDS);
};

describe('localization/locales/en.json', () => {
	const rawText = fs.readFileSync(LOCALE_FILE_PATH, 'utf8');
	const en = JSON.parse(rawText);
	const sectionNames = Object.keys(en);
	const keysBySection = Object.fromEntries(sectionNames.map(sectionName => [sectionName, Object.keys(en[sectionName])]));
	const keys = Object.values(keysBySection).flat();

	describe('file format', () => {
		it('is canonically formatted: 4-space indent, no duplicate keys, trailing newline', () => {
			// Act & Assert:
			expect(rawText).toBe(JSON.stringify(en, null, 4) + '\n');
		});

		it('keys are sorted alphabetically, case-insensitive', () => {
			// Arrange:
			const sortKeys = sectionKeys => [...sectionKeys].sort((keyA, keyB) => (keyA.toLowerCase() < keyB.toLowerCase() ? -1 : 1));
			const expectedKeysBySection = Object.fromEntries(sectionNames
				.map(sectionName => [sectionName, sortKeys(keysBySection[sectionName])]));

			// Act & Assert:
			expect(keysBySection).toEqual(expectedKeysBySection);
		});
	});

	describe('sections', () => {
		it('has the main section followed by brand sections', () => {
			// Arrange:
			const expectedSectionNames = [MAIN_SECTION, ...brandNames.filter(brand => sectionNames.includes(brand))];

			// Act & Assert:
			expect(sectionNames).toEqual(expectedSectionNames);
		});

		it('no duplicated key is in main and in a brand section', () => {
			// Arrange:
			const brandSectionNames = sectionNames.filter(sectionName => sectionName !== MAIN_SECTION);

			// Act:
			const duplicatedKeys = brandSectionNames
				.flatMap(sectionName => keysBySection[sectionName].filter(key => keysBySection[MAIN_SECTION].includes(key)));

			// Assert:
			expect(duplicatedKeys).toEqual([]);
		});

		it('brand-unique screen or component keys are in the correct brand section', () => {
			// Act:
			const misplacedKeys = brandNames.flatMap(brand => {
				const brandUniqueKeyPrefixes = readBrandUniqueKeyPrefixes(brand);
				const otherSectionNames = sectionNames.filter(sectionName => sectionName !== brand);

				return otherSectionNames.flatMap(sectionName => keysBySection[sectionName]
					.filter(key => brandUniqueKeyPrefixes.some(keyPrefix => key.startsWith(keyPrefix)))
					.map(key => `${sectionName}.${key}`));
			});

			// Assert:
			expect(misplacedKeys).toEqual([]);
		});
	});

	describe('key structure', () => {
		it('every key follows the guideline grammar', () => {
			// Act:
			const violations = keys
				.map(key => ({ key, violation: getKeyViolation(key) }))
				.filter(entry => entry.violation !== null)
				.map(entry => `${entry.key} — ${entry.violation}`);

			// Assert:
			expect(violations).toEqual([]);
		});
	});
});
