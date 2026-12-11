"""Validation and conversion of Symbol account restriction current state."""

from symbolchain.sc import AccountRestrictionFlags, TransactionType
from symbolchain.symbol.IdGenerator import is_mosaic_alias
from symbolchain.symbol.Network import Address

from puller.model.symbol.format import decoded_address_bytes_from_hex, is_exact_integer, is_hex_text

ACCOUNT_RESTRICTION_TRANSACTION_TYPES = frozenset({
	TransactionType.ACCOUNT_ADDRESS_RESTRICTION.value,
	TransactionType.ACCOUNT_MOSAIC_RESTRICTION.value,
	TransactionType.ACCOUNT_OPERATION_RESTRICTION.value
})
TRANSACTION_TYPE_VALUES = frozenset(transaction_type.value for transaction_type in TransactionType)


def _decode_address_value(value):
	address = decoded_address_bytes_from_hex({'value': value}, 'value', 'Symbol account restriction address')
	if Address(address).is_alias():
		raise ValueError('Alias Symbol account restriction address value is unresolved')

	return address


def _decode_mosaic_value(value):
	if not isinstance(value, str) or len(value) != 16 or not is_hex_text(value):
		raise ValueError('Invalid Symbol account restriction mosaic value')

	mosaic_id = int(value, 16)
	if is_mosaic_alias(mosaic_id):
		raise ValueError('Alias Symbol account restriction mosaic value is unresolved')

	return mosaic_id


def _decode_operation_value(value):
	if not is_exact_integer(value) or value not in TRANSACTION_TYPE_VALUES:
		raise ValueError('Invalid Symbol account restriction operation value')

	return value


VALUE_DECODER_BY_DIRECTIONAL_FLAGS = {
	AccountRestrictionFlags.ADDRESS.value: _decode_address_value,
	AccountRestrictionFlags.MOSAIC_ID.value: _decode_mosaic_value,
	(AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.OUTGOING).value: _decode_address_value,
	(AccountRestrictionFlags.TRANSACTION_TYPE | AccountRestrictionFlags.OUTGOING).value: _decode_operation_value
}
ALLOWED_ACCOUNT_RESTRICTION_FLAGS = frozenset(
	directional_flags | block_flag
	for directional_flags in VALUE_DECODER_BY_DIRECTIONAL_FLAGS
	for block_flag in (0, AccountRestrictionFlags.BLOCK.value)
)


def create_account_restriction_row(item, requested_address, observed_height):
	"""Validate an account restriction response and preserve its node payload in the persistence row."""

	if not isinstance(item, dict) or not isinstance(item.get('accountRestrictions'), dict):
		raise ValueError('Malformed Symbol account restriction response')

	entry = item['accountRestrictions']
	if not is_exact_integer(entry.get('version')):
		raise ValueError('Invalid Symbol account restriction version')
	if decoded_address_bytes_from_hex(entry, 'address', 'Symbol account restriction') != requested_address:
		raise ValueError('Symbol account restriction address does not match requested address')

	# Symbol core client/catapult/plugins/txes/restriction_account (verified 2026-12-11):
	# AccountRestrictionValueModificationObserver resolves values before storage and removes empty account state.
	# AccountRestrictions has one rule per directional slot, and AccountRestrictionsMapper.cpp skips empty slots.
	restrictions = entry.get('restrictions')
	if not isinstance(restrictions, list) or not restrictions:
		raise ValueError('Invalid Symbol account restriction restrictions')

	seen_directional_flags = set()
	for restriction in restrictions:
		_validate_restriction(restriction, seen_directional_flags)

	return {
		'address': requested_address,
		'restrictions': restrictions,
		'raw_payload': item,
		'updated_at_height': observed_height
	}


def _validate_restriction(restriction, seen_directional_flags):
	if not isinstance(restriction, dict):
		raise ValueError('Invalid Symbol account restriction rule')

	flags = restriction.get('restrictionFlags')
	if not is_exact_integer(flags) or flags not in ALLOWED_ACCOUNT_RESTRICTION_FLAGS:
		raise ValueError('Invalid Symbol account restriction restrictionFlags')

	directional_flags = flags & ~AccountRestrictionFlags.BLOCK.value
	if directional_flags in seen_directional_flags:
		raise ValueError('Duplicate Symbol account restriction directional flags')

	seen_directional_flags.add(directional_flags)
	values = restriction.get('values')
	if not isinstance(values, list) or not values:
		raise ValueError('Invalid Symbol account restriction values')

	decode_value = VALUE_DECODER_BY_DIRECTIONAL_FLAGS[directional_flags]
	# Compare decoded values so hexadecimal letter case cannot hide duplicates.
	decoded_values = {decode_value(value) for value in values}
	if len(decoded_values) != len(values):
		raise ValueError('Duplicate Symbol account restriction values')
