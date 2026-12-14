export const TRANSACTION_KIND = {
	TRANSFER: 'transfer',
	AGGREGATE: 'aggregate',
	REVOCATION: 'revocation',
	OTHER: 'other'
};

export const TRANSACTION_GROUP = {
	CONFIRMED: 'confirmed',
	UNCONFIRMED: 'unconfirmed'
};

export const TRANSACTION_DIRECTION = {
	INCOMING: 'incoming',
	OUTGOING: 'outgoing'
};

export const REWARD_TYPE = {
	HARVESTING: 'harvesting'
};

export const BLOCK_STATUS = {
	PENDING: 'pending',
	CREATED: 'created',
	SAFE: 'safe',
	FINALIZED: 'finalized'
};

export const STATUS_ICON_COLOR_VARIANT = {
	SEMANTIC: 'semantic',
	BODY: 'body',
	LINK: 'link'
};

export const ACCOUNT_STATE_CHANGE_ACTION = {
	SEND: 'send',
	RECEIVE: 'receive',
	NONE: 'none',
	BURN: 'burn',
	MINT: 'mint'
};

export const EVENT = {
	ADDRESS_BOOK_UPDATE: 'client.storage.contacts.update',
	TIMESTAMP_TYPE_UPDATE: 'client.storage.timestamp.update'
};

export const STORAGE_KEY = {
	ADDRESS_BOOK: 'ADDRESS_BOOK',
	TIMESTAMP_TYPE: 'TIMESTAMP_TYPE',
	USER_LANGUAGE: 'USER_LANGUAGE',
	USER_CURRENCY: 'USER_CURRENCY'
};

export const TRANSACTION_CHART_TYPE = {
	BLOCK: 'block',
	DAILY: 'daily',
	MONTHLY: 'monthly'
};

export const BACKEND_HEALTH_ERROR = {
	SYNCHRONIZATION: 'synchronization'
};

export const PAGINATION_MODE = /** @type {const} */ ({
	PAGE: 'page',
	CURSOR: 'cursor'
});

export const DATA_REFRESH_INTERVAL = 60000;
