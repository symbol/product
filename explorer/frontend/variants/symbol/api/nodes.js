import { createApiUrl, makeRequest } from '@/app/utils/server';

/** @typedef {import('../types/Node').NodeInfo} NodeInfo */

/**
 * Fetches Symbol nodes from Explorer REST in Nodewatch order (peer nodes first, then API-only nodes).
 * @returns {Promise<NodeInfo[]>} The Symbol node list.
 */
export const fetchNodeList = async () => {
	const nodes = await makeRequest(createApiUrl('nodes'));

	return nodes.map(nodeInfoFromDTO);
};

/**
 * Maps the node info from the DTO.
 * @param {object} data - Raw data from the response.
 * @returns {NodeInfo} The mapped node info.
 */
const nodeInfoFromDTO = data => ({
	endpoint: data.endpoint,
	name: data.name,
	version: data.version,
	height: data.height,
	mainPublicKey: data.mainPublicKey,
	nodePublicKey: data.nodePublicKey,
	balance: data.balance,
	roles: data.roles
});
