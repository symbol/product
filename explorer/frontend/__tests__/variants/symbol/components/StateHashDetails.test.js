import '@testing-library/jest-dom';
import { blockWithTransactions } from '../../../../__fixtures__/local/symbol/block-info';
import { runRenderScenarioTests } from '../../../test-utils/page';
import { StateHashDetails } from '@/app/variants/symbol/components/StateHashDetails';
import { render } from '@testing-library/react';

// Constants

const SCREEN_TEXT = {
	fieldAccountState: 'field_stateHash_accountState',
	fieldNamespace: 'field_stateHash_namespace',
	fieldMosaic: 'field_stateHash_mosaic',
	fieldMultisig: 'field_stateHash_multisig',
	fieldHashLockInfo: 'field_stateHash_hashLockInfo',
	fieldSecretLockInfo: 'field_stateHash_secretLockInfo',
	fieldAccountRestriction: 'field_stateHash_accountRestriction',
	fieldMosaicRestriction: 'field_stateHash_mosaicRestriction',
	fieldMetadata: 'field_stateHash_metadata',
	fieldAccountStateDescription: 'field_stateHash_accountState_description',
	fieldNamespaceDescription: 'field_stateHash_namespace_description',
	fieldMosaicDescription: 'field_stateHash_mosaic_description',
	fieldMultisigDescription: 'field_stateHash_multisig_description',
	fieldHashLockInfoDescription: 'field_stateHash_hashLockInfo_description',
	fieldSecretLockInfoDescription: 'field_stateHash_secretLockInfo_description',
	fieldAccountRestrictionDescription: 'field_stateHash_accountRestriction_description',
	fieldMosaicRestrictionDescription: 'field_stateHash_mosaicRestriction_description',
	fieldMetadataDescription: 'field_stateHash_metadata_description',
	labelChanged: 'label_changed',
	labelUnchanged: 'label_unchanged',
	messageStateHashDescription: 'message_stateHashDescription'
};

const fieldTitles = [
	SCREEN_TEXT.fieldAccountState,
	SCREEN_TEXT.fieldNamespace,
	SCREEN_TEXT.fieldMosaic,
	SCREEN_TEXT.fieldMultisig,
	SCREEN_TEXT.fieldHashLockInfo,
	SCREEN_TEXT.fieldSecretLockInfo,
	SCREEN_TEXT.fieldAccountRestriction,
	SCREEN_TEXT.fieldMosaicRestriction,
	SCREEN_TEXT.fieldMetadata
];
const fieldDescriptions = [
	SCREEN_TEXT.fieldAccountStateDescription,
	SCREEN_TEXT.fieldNamespaceDescription,
	SCREEN_TEXT.fieldMosaicDescription,
	SCREEN_TEXT.fieldMultisigDescription,
	SCREEN_TEXT.fieldHashLockInfoDescription,
	SCREEN_TEXT.fieldSecretLockInfoDescription,
	SCREEN_TEXT.fieldAccountRestrictionDescription,
	SCREEN_TEXT.fieldMosaicRestrictionDescription,
	SCREEN_TEXT.fieldMetadataDescription
];

// Tests

describe('variants/symbol/components/StateHashDetails', () => {
	const renderStateHashDetails = config => render(<StateHashDetails stateHashes={config.stateHashes} />);

	const stateHashDetailsCases = [
		{
			description: 'renders the description and every state hash with its description and the changed and unchanged labels',
			config: { stateHashes: blockWithTransactions.stateHashes },
			expected: {
				texts: [
					SCREEN_TEXT.messageStateHashDescription,
					...fieldTitles,
					...fieldDescriptions,
					...blockWithTransactions.stateHashes.map(stateHash => stateHash.hash)
				],
				textOccurrences: {
					[SCREEN_TEXT.labelChanged]: 4,
					[SCREEN_TEXT.labelUnchanged]: 5
				}
			}
		}
	];

	runRenderScenarioTests({ renderPage: renderStateHashDetails, cases: stateHashDetailsCases });
});
