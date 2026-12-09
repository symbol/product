import re

from common.symbol.ReceiptTypes import RECEIPT_GROUP_LABELS, RECEIPT_TYPE_GROUPS, RECEIPT_TYPE_LABELS
from flask import abort, request
from symbolchain.CryptoTypes import PublicKey
from symbolchain.sc import NamespaceRegistrationType, TransactionType
from symbolchain.symbol.IdGenerator import generate_namespace_path
from symbolchain.symbol.Network import Address, Network

from rest.db.SymbolDatabase import (
	AccountHarvestQuery,
	AccountListQuery,
	AccountSortField,
	NamespaceQuery,
	ReceiptQuery,
	SortOrder,
	TransactionQuery
)

NAMESPACE_MAX_OFFSET = 100000
NAMESPACE_ALIAS_TYPES = {0: 'none', 1: 'mosaic', 2: 'address'}
NAMESPACE_REGISTRATION_TYPES = {
	registration_type.value: registration_type.name.lower() for registration_type in NamespaceRegistrationType
}
RECEIPT_MAX_OFFSET = 100000
TRANSACTION_MAX_OFFSET = 100000
ACCOUNT_LIST_MAX_OFFSET = 100000
MAX_TRANSACTION_HEIGHT = 9223372036854775807
MOSAIC_ID_PATTERN = re.compile(r'[0-9A-Fa-f]{16}', re.ASCII)
NAMESPACE_NAME_LEVEL_PATTERN = r'[a-z0-9][a-z0-9_-]{0,63}'
NAMESPACE_NAME_PATTERN = re.compile(
	rf'{NAMESPACE_NAME_LEVEL_PATTERN}(?:\.{NAMESPACE_NAME_LEVEL_PATTERN}){{0,2}}', re.ASCII)
MAX_NAMESPACE_NAME_SIZE = 64
MAX_NAMESPACE_DEPTH = 3


def validate_allowed_query_parameters(allowed_parameters):
	unsupported_parameters = sorted(set(request.args.keys()) - allowed_parameters)
	if unsupported_parameters:
		abort(400, f'Unsupported query parameter: {unsupported_parameters[0]}')


def parse_block_height(raw_height):
	height = int(raw_height)
	if height < 1:
		raise ValueError('Height must be greater than or equal to 1')

	return height


def parse_transaction_hash(value):
	if not re.fullmatch(r'[0-9A-Fa-f]{64}', value or '', re.ASCII):
		raise ValueError('Hash must be a 64-character hexadecimal string')

	return value.upper()


def parse_receipt_query(height=None):
	limit = parse_bounded_integer('limit', get_scalar_parameter('limit', '10'), 1, 100)
	offset = parse_bounded_integer('offset', get_scalar_parameter('offset', '0'), 0, RECEIPT_MAX_OFFSET)
	group = get_scalar_parameter('group')
	if group is not None and group not in RECEIPT_GROUP_LABELS:
		raise ValueError('Invalid receipt group')

	receipt_type_arg = get_scalar_parameter('receiptType')
	included_receipt_type_args = request.args.getlist('includedReceiptTypes')
	if receipt_type_arg is not None and included_receipt_type_args:
		raise ValueError('receiptType and includedReceiptTypes cannot be used together')

	receipt_type = _parse_receipt_type(receipt_type_arg) if receipt_type_arg is not None else None
	included_receipt_types = tuple(
		_parse_receipt_type(value, 'includedReceiptTypes') for value in included_receipt_type_args)
	if group is not None:
		if receipt_type is not None and RECEIPT_TYPE_GROUPS[receipt_type] != group:
			raise ValueError('Receipt type does not belong to group')

		if any(RECEIPT_TYPE_GROUPS[value] != group for value in included_receipt_types):
			raise ValueError('Receipt type does not belong to group')

	return ReceiptQuery(
		limit=limit,
		offset=offset,
		height=height,
		receipt_group=group,
		receipt_type=RECEIPT_TYPE_LABELS[receipt_type] if receipt_type is not None else None,
		included_receipt_types=tuple(RECEIPT_TYPE_LABELS[value] for value in included_receipt_types),
		target_address=_parse_address('targetAddress'),
		sender_address=_parse_address('senderAddress'))


def parse_account_harvest_query(network):
	address_value = get_scalar_parameter('address')
	if not address_value:
		raise ValueError('Address is required')

	address = parse_account_address(address_value, network)
	limit = parse_bounded_integer('limit', get_scalar_parameter('limit', '10'), 1, 100)
	offset = parse_bounded_integer('offset', get_scalar_parameter('offset', '0'), 0, RECEIPT_MAX_OFFSET)
	sort = get_scalar_parameter('sort', 'DESC').upper()
	if sort not in ('ASC', 'DESC'):
		raise ValueError('Sort must be either ASC or DESC')

	is_rewarded_only = _parse_boolean('rewardedOnly', get_scalar_parameter('rewardedOnly'))
	return AccountHarvestQuery(address, limit, offset, SortOrder(sort), is_rewarded_only=is_rewarded_only)


def parse_account_list_query(native_mosaic_id):
	limit = parse_bounded_integer('limit', get_scalar_parameter('limit', '10'), 1, 100)
	offset = parse_bounded_integer('offset', get_scalar_parameter('offset', '0'), 0, ACCOUNT_LIST_MAX_OFFSET)
	sort_field_value = get_scalar_parameter('sort_field', 'BALANCE').upper()
	try:
		sort_field = AccountSortField(sort_field_value)
	except ValueError as error:
		raise ValueError('sort_field must be ID, IMPORTANCE, BALANCE, or HEIGHT') from error

	sort_order = get_scalar_parameter('sort_order', 'DESC').upper()
	if sort_order != SortOrder.DESC.value:
		raise ValueError('sort_order must be DESC')

	mosaic_id = get_scalar_parameter('mosaic_id')
	if mosaic_id is not None:
		if not MOSAIC_ID_PATTERN.fullmatch(mosaic_id):
			raise ValueError('Invalid mosaic_id')

		mosaic_id = mosaic_id.upper()

	if sort_field == AccountSortField.BALANCE and mosaic_id is None:
		mosaic_id = native_mosaic_id

	if sort_field != AccountSortField.BALANCE and mosaic_id is not None:
		raise ValueError('mosaic_id can only be used with BALANCE')

	is_harvesting = _parse_boolean('is_harvesting', get_scalar_parameter('is_harvesting'))
	return AccountListQuery(sort_field, mosaic_id, limit, offset, is_harvesting)


def parse_namespace_query():
	limit = parse_bounded_integer('limit', get_scalar_parameter('limit', '10'), 1, 100)
	offset = parse_bounded_integer('offset', get_scalar_parameter('offset', '0'), 0, NAMESPACE_MAX_OFFSET)
	sort_value = get_scalar_parameter('sort', 'DESC').upper()
	if sort_value not in ('ASC', 'DESC'):
		raise ValueError('Sort must be either ASC or DESC')

	alias_type_value = get_scalar_parameter('aliasType')
	alias_type = None
	if alias_type_value is not None:
		alias_type = parse_bounded_integer('aliasType', alias_type_value, 0, 2)

	registration_type_value = get_scalar_parameter('registrationType')
	registration_type = None
	if registration_type_value is not None:
		registration_type = parse_bounded_integer('registrationType', registration_type_value, 0, 1)

	return NamespaceQuery(
		limit=limit,
		offset=offset,
		sort=SortOrder(sort_value),
		alias_type=NAMESPACE_ALIAS_TYPES[alias_type] if alias_type is not None else None,
		registration_type=NAMESPACE_REGISTRATION_TYPES[registration_type] if registration_type is not None else None,
		owner_address=_parse_address('ownerAddress'))


def parse_transaction_query():
	limit = parse_bounded_integer('limit', get_scalar_parameter('limit', '10'), 1, 250)
	offset = parse_bounded_integer('offset', get_scalar_parameter('offset', '0'), 0, TRANSACTION_MAX_OFFSET)
	height_arg = get_scalar_parameter('height')
	height = parse_bounded_integer('height', height_arg, 1, MAX_TRANSACTION_HEIGHT) if height_arg is not None else None
	types = _parse_transaction_types(get_scalar_parameter('transactionTypes'))
	address = _parse_address('address')
	sender_address = _parse_address('senderAddress')
	signer_public_key = _parse_public_key('signerPublicKey')
	recipient_address = _parse_address('recipientAddress')
	if address is not None and sender_address is not None:
		raise ValueError('address cannot be combined with senderAddress')

	if address is not None and (signer_public_key is not None or recipient_address is not None):
		raise ValueError('address cannot be combined with signerPublicKey or recipientAddress')

	transfer_mosaic_id = parse_mosaic_id(get_scalar_parameter('mosaic'))
	order_value = get_scalar_parameter('order', 'DESC').upper()
	if order_value != SortOrder.DESC.value:
		raise ValueError('order must be DESC')

	return TransactionQuery(
		limit=limit,
		offset=offset,
		height=height,
		transaction_types=types,
		address=address,
		sender_address=sender_address,
		signer_public_key=signer_public_key,
		recipient_address=recipient_address,
		transfer_mosaic_id=transfer_mosaic_id)


def _parse_transaction_types(value):
	if value is None:
		return ()

	if not value:
		raise ValueError('transactionTypes must not be empty')

	type_names = value.split(',')
	if any(not type_name for type_name in type_names):
		raise ValueError('transactionTypes must not contain empty values')

	transaction_types = []
	for type_name in type_names:
		normalized_name = type_name.upper()
		if normalized_name not in TransactionType.__members__:
			raise ValueError(f'Unknown transactionTypes value: {type_name}')

		transaction_types.append(TransactionType[normalized_name].value)

	return tuple(transaction_types)


def _parse_public_key(name):
	value = get_scalar_parameter(name)
	if value is None:
		return None

	try:
		return PublicKey(value).bytes
	except ValueError as error:
		raise ValueError(f'Invalid {name}') from error


def parse_mosaic_id(value):
	if value is None:
		return None

	if MOSAIC_ID_PATTERN.fullmatch(value):
		return value.upper()

	parts = value.split('.')
	if len(parts) > MAX_NAMESPACE_DEPTH:
		raise ValueError('Invalid mosaic')

	if any(len(part) > MAX_NAMESPACE_NAME_SIZE for part in parts):
		raise ValueError('Invalid mosaic')

	try:
		return f'{generate_namespace_path(value)[-1]:016X}'
	except ValueError as error:
		raise ValueError('Invalid mosaic') from error


def parse_namespace_id(value):
	if MOSAIC_ID_PATTERN.fullmatch(value):
		return value.upper()

	if not NAMESPACE_NAME_PATTERN.fullmatch(value):
		raise ValueError('Invalid namespace')

	return f'{generate_namespace_path(value)[-1]:016X}'


def _parse_boolean(name, value):
	if value is None:
		return False

	normalized_value = value.lower()
	if normalized_value == 'true':
		return True

	if normalized_value == 'false':
		return False

	raise ValueError(f'{name} must be true or false')


def get_scalar_parameter(name, default=None):
	values = request.args.getlist(name)
	if not values:
		return default

	if len(values) != 1:
		raise ValueError(f'{name} must not be repeated')

	return values[0]


def parse_bounded_integer(name, value, minimum, maximum):
	try:
		parsed_value = int(value)
	except (TypeError, ValueError) as error:
		raise ValueError(f'{name} must be an integer') from error

	if parsed_value < minimum or parsed_value > maximum:
		raise ValueError(f'{name} must be between {minimum} and {maximum}')

	return parsed_value


def _parse_receipt_type(value, parameter_name='receiptType'):
	if ',' in value:
		if parameter_name == 'includedReceiptTypes':
			raise ValueError('includedReceiptTypes must be repeated query parameters')

		raise ValueError('Receipt type must be an integer')

	try:
		receipt_type = int(value)
	except (TypeError, ValueError) as error:
		raise ValueError('Receipt type must be an integer') from error

	if receipt_type not in RECEIPT_TYPE_LABELS:
		raise ValueError('Unsupported receipt type')

	return receipt_type


def _parse_address(name):
	value = get_scalar_parameter(name)
	if value is None:
		return None

	try:
		if not any(network.is_valid_address_string(value) for network in Network.NETWORKS):
			raise ValueError(f'Invalid {name}')

		return Address(value).bytes
	except (TypeError, ValueError) as error:
		raise ValueError(f'Invalid {name}') from error


def parse_account_query(network):
	_validate_query_parameters({'address', 'publicKey'})
	address = get_scalar_parameter('address')
	public_key = get_scalar_parameter('publicKey')
	if (address is None) == (public_key is None):
		raise ValueError('Exactly one of address or publicKey is required')

	if address is not None:
		return parse_account_address(address, network), None

	return None, _parse_account_search_public_key(public_key)


def _validate_query_parameters(allowed_parameters):
	if set(request.args.keys()) - allowed_parameters:
		raise ValueError('Unsupported query parameter')


def parse_account_address(value, network):
	if not network.is_valid_address_string(value):
		raise ValueError('Invalid address')

	return Address(value).bytes


def _parse_account_search_public_key(value):
	if not re.fullmatch(r'[0-9A-Fa-f]{64}', value, re.ASCII) or value == '0' * 64:
		raise ValueError('Invalid publicKey')

	return PublicKey(value).bytes
