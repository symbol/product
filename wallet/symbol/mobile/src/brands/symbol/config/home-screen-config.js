import { HarvestingHomeWidget } from '../screens/harvesting/widgets/HarvestingHomeWidget';
import { AddressBookHomeWidget } from '@/app/screens/address-book/widgets/AddressBookHomeWidget';
import { MultisigHomeWidget } from '@/app/screens/multisig/widgets/MultisigHomeWidget';

/** @typedef {import('@/contract/types/Config').HomeScreenConfig} HomeScreenConfig */

/** @type {HomeScreenConfig} */
export const homeScreenConfig = {
	widgets: [
		{ id: 'addressBook', Component: AddressBookHomeWidget },
		{ id: 'multisig', Component: MultisigHomeWidget },
		{ id: 'harvesting', Component: HarvestingHomeWidget }
	]
};
