/**
 * @typedef {object} NamespaceListItem
 * @property {string} name - The full namespace name.
 * @property {string} id - The namespace id.
 * @property {string} creator - The namespace owner address.
 * @property {number} subNamespaceCount - The number of descendant namespaces.
 * @property {string|null} registrationTimestamp - The namespace registration timestamp.
 * @property {number} registrationHeight - The height at which the namespace was registered.
 * @property {number} expirationHeight - The namespace expiration height, or zero for unlimited duration.
 * @property {boolean} isUnlimitedDuration - Whether the namespace has unlimited duration.
 */

/**
 * @typedef {object} NamespaceMosaicGroup
 * @property {string} namespaceId - The hex ID of the namespace.
 * @property {string} namespaceName - The full namespace name.
 * @property {import('./Mosaic').MosaicInfo[]} data - The mosaics linked to the namespace.
 */

/**
 * @typedef {NamespaceListItem & {subNamespaces: string[], namespaceMosaics: NamespaceMosaicGroup[]}} NamespaceInfo
 * @property {string[]} subNamespaces - The full names of descendant namespaces.
 * @property {NamespaceMosaicGroup[]} namespaceMosaics - The mosaics grouped by their linked namespace.
 */

export {};
