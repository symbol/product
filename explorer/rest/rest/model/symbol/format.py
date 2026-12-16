import re
from decimal import Decimal

from symbolchain.sc import AccountRestrictionFlags

MOSAIC_ID_PATTERN = re.compile(r'[0-9A-Fa-f]{16}', re.ASCII)
ACCOUNT_RESTRICTION_KIND_LABELS = {
	AccountRestrictionFlags.ADDRESS.value: 'Address',
	AccountRestrictionFlags.MOSAIC_ID.value: 'Mosaic',
	AccountRestrictionFlags.TRANSACTION_TYPE.value: 'Operation'
}


def to_hex_or_none(value):
	return value.hex().upper() if value else None


def to_hex(value):
	return value.hex().upper()


def str_or_none(value):
	return str(value) if value is not None else None


def format_amount(amount, divisibility):
	"""Formats a relative mosaic amount using the explicit mosaic divisibility."""

	return float(Decimal(amount) / (Decimal(10) ** divisibility))


def format_account_restriction_type(flags):
	"""Formats the display label for validated account restriction flags."""

	permission = 'Block' if flags & AccountRestrictionFlags.BLOCK.value else 'Allow'
	direction = 'Outgoing' if flags & AccountRestrictionFlags.OUTGOING.value else 'Incoming'
	kind_flag = flags & ~(AccountRestrictionFlags.BLOCK | AccountRestrictionFlags.OUTGOING).value
	return f'{permission} {direction} {ACCOUNT_RESTRICTION_KIND_LABELS[kind_flag]}'
