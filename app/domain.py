"""Deterministic payroll rules. All money is stored in integer tiyin."""
from decimal import Decimal, ROUND_HALF_UP


def money(value):
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0 or amount > Decimal('1000000000000'):
        raise ValueError('Invalid money amount')
    return int((amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def calculate(base, method, units, commission_base=0, commission_bps=0,
              bonus=0, allowance=0, deductions=0, tax_bps=0):
    if not Decimal(str(units)).is_finite() or Decimal(str(units)) > Decimal('1000000'):
        raise ValueError('Invalid payroll units')
    if method not in ('monthly', 'hourly', 'daily', 'shift', 'commission', 'hybrid'):
        raise ValueError('Unknown compensation method')
    if not 0 <= commission_bps <= 10000 or not 0 <= tax_bps <= 10000:
        raise ValueError('Rate must be between 0 and 10000 basis points')
    if any(x < 0 for x in (base, units, commission_base, bonus, allowance, deductions)):
        raise ValueError('Negative payroll inputs')
    basic = base if method in ('monthly', 'hybrid') else 0 if method == 'commission' else int((Decimal(base) * Decimal(str(units))).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    commission = (commission_base * commission_bps + 5000) // 10000 if method in ('commission', 'hybrid') else 0
    gross = basic + commission + bonus + allowance
    tax = (gross * tax_bps + 5000) // 10000
    net = gross - tax - deductions
    if net < 0:
        raise ValueError('Deductions exceed earnings')
    return dict(basic=basic, commission=commission, bonus=bonus, allowance=allowance,
                gross=gross, tax=tax, deductions=deductions, net=net)
