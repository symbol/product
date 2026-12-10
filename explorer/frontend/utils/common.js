import { TRANSACTION_CHART_TYPE } from '@/app/constants';
import { getTransactionTypeInfo } from '@/variant/transaction/transaction-types';

/**
 * Checks if the value is numeric.
 * @param {any} value - Value.
 * @returns {boolean} True if the value is numeric, false otherwise.
 * @example
 * isNumeric(123); // true
 * isNumeric('123'); // true
 * isNumeric('abc'); // false
 * isNumeric(null); // false
 * isNumeric(undefined); // false
 * isNumeric(NaN); // false
 * isNumeric(Infinity); // false
 */
const isNumeric = value =>
	(typeof value === 'number' && isFinite(value)) ||
	(typeof value === 'string' && value.trim() !== '' && !isNaN(value));

/**
 * Converts date to a readable text string.
 * @param {string} dateStr - Date string.
 * @param {Function} translate - Translation function.
 * @param {object} config - Configuration object.
 * @param {string} config.type - Date type 'local' or 'UTC'.
 * @param {boolean} config.hasTime - Whether to include time.
 * @param {boolean} config.hasSeconds - Whether to include seconds.
 * @param {boolean} config.hasDays - Whether to include days.
 * @returns {string} Formatted date.
 * @example
 * formatDate('2021-01-01T00:00:00.000Z', translate, { type: 'local', hasTime: true, hasSeconds: true, hasDays: true });
 */
export const formatDate = (dateStr, translate, config = {}) => {
	const { type, hasTime = false, hasSeconds = false, hasDays = true } = config;
	const months = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];

	const addZero = num => {
		return 0 <= num && 10 > num ? '0' + num : num + '';
	};

	const dateObj = dateToLocalDate(dateStr);
	const isLocal = 'local' === type;
	const seconds = addZero(isLocal ? dateObj.getSeconds() : dateObj.getUTCSeconds());
	const minutes = addZero(isLocal ? dateObj.getMinutes() : dateObj.getUTCMinutes());
	const hour = addZero(isLocal ? dateObj.getHours() : dateObj.getUTCHours());
	const monthIndex = isLocal ? dateObj.getMonth() : dateObj.getUTCMonth();
	const month = 'function' === typeof translate ? translate('month_' + months[monthIndex]) : months[monthIndex];
	const day = isLocal ? dateObj.getDate() : dateObj.getUTCDate();
	const year = isLocal ? dateObj.getFullYear() : dateObj.getUTCFullYear();

	let formattedDate = `${month}`;
	formattedDate += hasDays ? ` ${day}` : '';
	formattedDate += `, ${year}`;
	formattedDate += hasTime ? ` • ${hour}:${minutes}` : '';
	formattedDate += hasTime && hasSeconds ? `:${seconds}` : '';

	return formattedDate;
};

const UTC_DATE_WITHOUT_TIMEZONE_REGEX = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/;

/**
 * Parses a date.
 * Datetime strings without a timezone designator (`YYYY-MM-DD HH:mm[:ss[.sss]]`, as returned by REST) are parsed as UTC,
 * because `new Date()` would parse them as local time. Any other value is passed to `new Date()`.
 * @param {string|number|Date} date - Date.
 * @returns {Date} Parsed date.
 */
export const dateToLocalDate = date => {
	if ('string' === typeof date && UTC_DATE_WITHOUT_TIMEZONE_REGEX.test(date))
		return new Date(`${date.replace(' ', 'T')}Z`);

	return new Date(date);
};

/**
 * Converts number to a short string (e.g. "1K", "12M").
 * @param {number} num - Number.
 * @returns {string} Short string.
 * @example
 * numberToShortString(1234567); // "1.23M"
 */
export const numberToShortString = num => {
	if (!isNumeric(num))
		return '';

	const value = num.toString().replace(/[^0-9.]/g, '');

	if (1000 > value)
		return '' + value;

	let si = [
		{ v: 1e3, s: 'K' },
		{ v: 1e6, s: 'M' },
		{ v: 1e9, s: 'B' }
	];

	let index;
	for (index = si.length - 1; 0 < index; --index) {
		if (value >= si[index].v)
			break;
	}

	return (value / si[index].v).toFixed(2).replace(/\.0+$|(\.[0-9]*[1-9])0+$/, '$1') + si[index].s;
};

/**
 * Converts number to a string.
 * @param {number} num - Number.
 * @returns {string} String.
 * @example
 * numberToString(1234567); // "1 234 567"
 */
export const numberToString = num => {
	if (!isNumeric(num))
		return '';

	return num.toString().replace(/\B(?<!\.\d*)(?=(\d{3})+(?!\d))/g, ' ');
};

/**
 * Truncates a number to a specified decimal.
 * @param {number} num - Number.
 * @param {number} decimal - Decimal.
 * @returns {number} Truncated number.
 * @example
 * truncateDecimals(1.2345, 2); // 1.23
 */
export const truncateDecimals = (num, decimal) => {
	if (!isNumeric(num))
		return '';

	const multiplier = Math.pow(10, decimal);
	const adjustedNum = num * multiplier;
	let truncatedNum;

	if (adjustedNum < 0)
		truncatedNum = Math.ceil(adjustedNum);
	else
		truncatedNum = Math.floor(adjustedNum);

	return truncatedNum / multiplier;
};

/**
 * Formats an average transaction-per-block value with precision that scales down as the value grows.
 * Small averages keep decimals to avoid overstating low activity, while larger ones are shown as integers.
 * @param {number} num - Average value.
 * @returns {number} Formatted average.
 * @example
 * formatTransactionsPerBlock(0.0042); // 0
 * formatTransactionsPerBlock(2.37); // 2.3
 * formatTransactionsPerBlock(12.6); // 13
 */
export const formatTransactionsPerBlock = num => {
	if (!isNumeric(num))
		return '';

	if (num < 1)
		return truncateDecimals(num, 2);

	if (num < 5)
		return truncateDecimals(num, 1);

	return Math.round(num);
};

/**
 * Truncates a string.
 * @param {string} str - String.
 * @param {string} type - Type.
 * @returns {string} Truncated string.
 * @example
 * truncateString('NAGJG3QFWYZ37LMI7IQPSGQNYADGSJZGJRD2DIYA', 'address'); // "NAGJG3...DIYA"
 * truncateString('NAGJG3QFWYZ37LMI7IQPSGQNYADGSJZGJRD2DIYA', 'address-short'); // "...IYA"
 * truncateString('DF63A631B0D29C807CBEE57FECBB6C7AC424A3171B70F82547922FCB0E7C0E6C', 'hash'); // "DF63...0E6C"
 */
export const truncateString = (str, type) => {
	if (typeof str !== 'string')
		return '';

	const trunc = (text, cut, lengthFirst, lengthSecond) => {
		if (cut === 'start' && lengthFirst < text.length)
			return '...' + text.substring(text.length - lengthFirst, text.length);
		if (cut === 'middle' && lengthFirst + lengthSecond < text.length)
			return text.substring(0, lengthFirst) + '...' + text.substring(text.length - lengthSecond, text.length);
		if (cut === 'end' && lengthFirst < text.length)
			return text.substring(0, lengthFirst) + '...';

		return text;
	};

	switch (type) {
	case 'address':
		return trunc(str, 'middle', 6, 3);
	case 'address-short':
		return trunc(str, 'start', 3);
	case 'hash':
		return trunc(str, 'middle', 4, 4);
	default:
		return trunc(str, 'end', 9);
	}
};

/**
 * Replaces empty value with a placeholder.
 * @param {any} value - Value.
 * @returns {(any|string)} Transformed value.
 * @example
 * nullableValueToText(null); // "-"
 * nullableValueToText(undefined); // "-"
 * nullableValueToText(123); // 123
 */
export const nullableValueToText = value => {
	return value === null || value === undefined ? '-' : value;
};

/**
 * Transforms array into the text string.
 * @param {Array} value - Array.
 * @returns {string} Text string.
 * @example
 * arrayToText([]); // "-"
 * arrayToText(['one', 'two']); // "one, two"
 */
export const arrayToText = value => {
	return value.length === 0 ? '-' : value.join(', ');
};

/**
 * Extracts root namespace name from the namespace name.
 * @param {string} namespaceName - Namespace name.
 * @returns {string} Root namespace name.
 * @example
 * getRootNamespaceName('nem'); // "nem"
 * getRootNamespaceName('nem.xem'); // "nem"
 */
export const getRootNamespaceName = namespaceName => namespaceName.split('.')[0];

/**
 * Transforms transaction data row for CSV export.
 * @param {object} row - Data row.
 * @param {Function} translate - Translation function.
 * @returns {object} Transformed data row.
 */
export const formatTransactionCSV = (row, translate) => {
	return {
		[translate('table_field_type')]: translate(getTransactionTypeInfo(row.type).localeKey),
		[translate('table_field_senderAddress')]: row.senderAddress,
		[translate('table_field_recipientAddress')]: row.recipientAddress,
		[translate('table_field_amount')]: row.amount,
		[translate('table_field_fee')]: row.fee,
		[translate('table_field_timestamp')]: row.timestamp,
		[translate('table_field_height')]: row.height,
		[translate('table_field_hash')]: row.hash,
		[translate('table_field_value')]: row.value.map(item => `${item.amount}(${item.name})`).join(' ')
	};
};

/**
 * Transforms account data row for CSV export.
 * @param {object} row - Data row.
 * @param {Function} translate - Translation function.
 * @returns {object} Transformed data row.
 */
export const formatAccountCSV = (row, translate) => {
	return {
		[translate('table_field_address')]: row.address,
		[translate('table_field_balance')]: row.balance,
		[translate('table_field_importance')]: row.importance,
		[translate('table_field_isMultisig')]: row.isMultisig ? translate('value_true') : translate('value_false'),
		[translate('table_field_isHarvestingActive')]: row.isHarvestingActive ? translate('value_true') : translate('value_false'),
		[translate('table_field_description')]: row.description
	};
};

/**
 * Transforms block data row for CSV export.
 * @param {object} row - Data row.
 * @param {Function} translate - Translation function.
 * @returns {object} Transformed data row.
 */
export const formatBlockCSV = (row, translate) => {
	return {
		[translate('table_field_height')]: row.height,
		[translate('table_field_harvester')]: row.harvester,
		[translate('table_field_transactionCount')]: row.transactionCount,
		[translate('table_field_totalFee')]: row.totalFee,
		[translate('table_field_timestamp')]: row.timestamp
	};
};

/**
 * Transforms harvested block data row for CSV export.
 * @param {object} row - Data row.
 * @param {Function} translate - Translation function.
 * @returns {object} Transformed data row.
 */
export const formatHarvestedBlockCSV = (row, translate) => {
	return {
		[translate('table_field_height')]: row.height,
		[translate('table_field_type')]: translate(`rewardType_${row.type}`),
		[translate('table_field_amount')]: row.amount,
		[translate('table_field_timestamp')]: row.timestamp
	};
};

/**
 * Transforms mosaic data row for CSV export.
 * @param {object} row - Data row.
 * @param {Function} translate - Translation function.
 * @returns {object} Transformed data row.
 */
export const formatMosaicCSV = (row, translate) => {
	return {
		[translate('table_field_name')]: row.name,
		[translate('table_field_amount')]: row.amount
	};
};

/**
 * Decodes transaction message text from hex string.
 * @param {string} text - Hex string.
 * @returns {string} Decoded text.
 * @example
 * decodeTransactionMessage('48656C6C6F'); // "Hello"
 */
export const decodeTransactionMessage = text => {
	return Buffer.from(text, 'hex').toString();
};

/**
 * Converts transaction chart filter to type.
 * @param {object} filter - Transaction chart filter.
 * @param {boolean} filter.isPerDay - The daily transaction chart.
 * @param {boolean} filter.isPerMonth - The monthly transaction chart.
 * @returns {string} Transaction chart type.
 */
export const transactionChartFilterToType = filter => {
	return filter.isPerDay
		? TRANSACTION_CHART_TYPE.DAILY
		: filter.isPerMonth
			? TRANSACTION_CHART_TYPE.MONTHLY
			: TRANSACTION_CHART_TYPE.BLOCK;
};

/**
 * Formats transaction chart data.
 * @param {Array} data - Transaction chart data.
 * @param {string} type - Transaction chart type.
 * @param {Function} translate - Translation function.
 * @returns {Array} Formatted transaction chart data.
 */
export const formatTransactionChart = (data, type, translate) => {
	return data.map(item => {
		switch (type) {
		case TRANSACTION_CHART_TYPE.DAILY:
			return [formatDate(item[0], translate), item[1]];
		case TRANSACTION_CHART_TYPE.MONTHLY:
			return [formatDate(item[0], translate, { hasDays: false }), item[1]];
		default:
			return [translate('chart_label_block', { height: item[0] }), item[1]];
		}
	});
};

/**
 * Creates expiration label.
 * @param {number} expirationHeight - Expiration height.
 * @param {number} chainHeight - Current chain height.
 * @param {boolean} isUnlimitedDuration - Whether duration is unlimited.
 * @param {Function} translate - Translation function.
 * @returns {object} Expiration label.
 */
export const createExpirationLabel = (expirationHeight, chainHeight, isUnlimitedDuration, translate) => {
	const isActive = isUnlimitedDuration || chainHeight < expirationHeight;
	const status = isActive ? 'active' : 'inactive';
	const text = isActive ? translate('label_active') : translate('label_expired');

	return { status, text };
};
