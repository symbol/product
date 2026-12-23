import { SymbolRouteName } from './config';
import { Harvesting } from '../screens/harvesting/Harvesting';
import { CreateMosaic } from '../screens/mosaic/CreateMosaic';
import { CreatedMosaicList } from '../screens/mosaic/CreatedMosaicList';
import { ModifyMosaic } from '../screens/mosaic/ModifyMosaic';
import { RevokeMosaic } from '../screens/mosaic/RevokeMosaic';

/** @typedef {import('@/contract/types/Router').RouteItem} RouteItem */

/** @type {RouteItem[]} */
export const routes = [
	{ name: SymbolRouteName.Harvesting, component: Harvesting },
	{ name: SymbolRouteName.CreateMosaic, component: CreateMosaic },
	{ name: SymbolRouteName.ModifyMosaic, component: ModifyMosaic },
	{ name: SymbolRouteName.RevokeMosaic, component: RevokeMosaic },
	{ name: SymbolRouteName.CreatedMosaicList, component: CreatedMosaicList }
];
