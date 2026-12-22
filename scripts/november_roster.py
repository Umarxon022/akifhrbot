"""Read the three November 2026 workbooks locally. Pipe JSON only to an authorized importer."""
import json
import sys
from pathlib import Path
from openpyxl import load_workbook


def clean(value):
    return '' if value is None else str(value).strip()


def amount(value):
    if value is None:
        return 0
    if type(value) is not int:
        raise ValueError('Expected whole UZS')
    return value * 100


def extract(directory):
    rows = []
    for filename, sheet, start, end in [
        ('Hamshira vedomosti noyabr2026.xlsx', 'Noyabr', 4, 36),
        ('shifokor akif Ноябрь (4).xlsx', 'Ноябрь', 3, 25),
        ('Admin ish xaqi vedomost.xlsx', 'Noyabr ', 16, 29),
    ]:
        ws = load_workbook(directory / filename, data_only=True)[sheet]
        doctor = sheet == 'Ноябрь'
        offset = 8 if doctor else 5
        group = []
        for i in range(start, end + 1):
            r = [c.value for c in ws[i]]
            if not any(v is not None for v in r[1:]):
                continue
            earned, advance, balance = map(amount, r[offset:offset+3])
            if not clean(r[1]) or earned - advance != balance or r[offset+2] is None:
                raise ValueError(f'{sheet} row {i} needs review')
            group.append(dict(
                name=clean(r[1]), department='Shifokorlar' if doctor else clean(r[8]),
                position='Shifokor' if doctor else clean(r[4]), phone='' if doctor else clean(r[10]),
                earned=earned, advance=advance, balance=balance, source=f'{sheet.strip()} · #{i}',
                day='' if doctor else clean(r[3]), night='' if doctor else clean(r[2]),
                doctor=dict(zip(('receipts','share','duty','inpatient','bonus','expenses'),
                                map(amount,r[2:8]))) if doctor else None))
        totals = [sum(row[k] for row in group) for k in ('earned','advance','balance')]
        if totals != [amount(c.value) for c in ws[end+1][offset:offset+3]]:
            raise ValueError(f'{sheet} totals mismatch')
        rows.extend(group)
    if len(rows)!=68 or len({r['name'].casefold() for r in rows})!=68:
        raise ValueError('Unexpected roster count')
    return dict(period='2026-11',rows=rows)


if __name__ == '__main__':
    if sys.stdout.isatty():
        raise SystemExit('Pipe confidential output to the importer')
    print(json.dumps(extract(Path(sys.argv[1]))))
