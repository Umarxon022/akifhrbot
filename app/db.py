import os
from datetime import datetime, timezone
from sqlalchemy.pool import NullPool
from sqlalchemy import create_engine, MetaData, Table, Column, String, Integer, Text, ForeignKey, UniqueConstraint, BigInteger

url = os.environ.get('DATABASE_URL', 'sqlite:///./akif-demo.db')
if url.startswith('postgres://'):
    url = url.replace('postgres://', 'postgresql+psycopg://', 1)
if url.startswith('postgresql://'):
    url = url.replace('postgresql://', 'postgresql+psycopg://', 1)
engine_options = {'poolclass': NullPool} if os.environ.get('VERCEL') and not url.startswith('sqlite') else {}
engine = create_engine(url, connect_args={'check_same_thread': False} if url.startswith('sqlite') else {}, pool_pre_ping=True, **engine_options)
meta = MetaData()
def now(): return datetime.now(timezone.utc).isoformat()
users = Table('users', meta, Column('id', String, primary_key=True), Column('email', String, unique=True, nullable=False), Column('name', String, nullable=False), Column('password', Text, nullable=False), Column('role', String, nullable=False), Column('employee_id', String), Column('department_id', String), Column('telegram_id', String, unique=True), Column('totp', Text), Column('active', Integer, nullable=False, default=1))
sessions = Table('sessions', meta, Column('token', String, primary_key=True), Column('user_id', ForeignKey('users.id'), nullable=False), Column('expires', BigInteger, nullable=False), Column('csrf', String, nullable=False))
departments = Table('departments', meta, Column('id', String, primary_key=True), Column('name', String, unique=True, nullable=False), Column('active', Integer, nullable=False, default=1))
employees = Table('employees', meta, Column('id', String, primary_key=True), Column('name', String, nullable=False), Column('department_id', ForeignKey('departments.id'), nullable=False), Column('position', String, nullable=False), Column('phone', String), Column('start_date', String, nullable=False), Column('status', String, nullable=False), Column('base', BigInteger, nullable=False), Column('method', String, nullable=False), Column('details', Text, nullable=False, default='{}'))
records = Table('records', meta, Column('id', String, primary_key=True), Column('kind', String, nullable=False), Column('employee_id', ForeignKey('employees.id')), Column('title', String, nullable=False), Column('status', String, nullable=False), Column('date', String, nullable=False), Column('data', Text, nullable=False), Column('created_by', String, nullable=False), Column('created_at', String, nullable=False), Column('version', Integer, nullable=False, default=1))
payroll = Table('payroll', meta, Column('id', String, primary_key=True), Column('employee_id', ForeignKey('employees.id'), nullable=False), Column('period', String, nullable=False), Column('status', String, nullable=False), Column('net', BigInteger, nullable=False), Column('data', Text, nullable=False), Column('created_by', String, nullable=False), Column('approved_by', String), Column('version', Integer, nullable=False, default=1), UniqueConstraint('employee_id', 'period'))
payments = Table('payments', meta, Column('id', String, primary_key=True), Column('payroll_id', ForeignKey('payroll.id'), nullable=False), Column('amount', BigInteger, nullable=False), Column('reference', String, unique=True, nullable=False), Column('date', String, nullable=False), Column('created_by', String, nullable=False))
audit = Table('audit', meta, Column('id', String, primary_key=True), Column('actor', String, nullable=False), Column('action', String, nullable=False), Column('target', String, nullable=False), Column('details', Text, nullable=False), Column('at', String, nullable=False))
settings = Table('settings', meta, Column('key', String, primary_key=True), Column('value', Text, nullable=False))
links = Table('links', meta, Column('hash', String, primary_key=True), Column('user_id', ForeignKey('users.id'), nullable=False), Column('expires', BigInteger, nullable=False))
attendance = Table('attendance', meta, Column('id', String, primary_key=True), Column('employee_id', ForeignKey('employees.id'), nullable=False), Column('day', String, nullable=False), Column('check_in', String, nullable=False), Column('check_out', String), UniqueConstraint('employee_id', 'day'))
files = Table('files', meta, Column('id', String, primary_key=True), Column('record_id', ForeignKey('records.id'), nullable=False), Column('name', String, nullable=False), Column('body', Text, nullable=False), Column('mime', String, nullable=False))
notifications = Table('notifications', meta, Column('id', String, primary_key=True), Column('user_id', ForeignKey('users.id'), nullable=False), Column('text', Text, nullable=False), Column('status', String, nullable=False), Column('attempts', Integer, nullable=False, default=0), Column('created_at', String, nullable=False), Column('last_error', String), Column('dedupe', String, unique=True, nullable=False))
telegram_updates = Table('telegram_updates', meta, Column('id', BigInteger, primary_key=True), Column('received_at', String, nullable=False))

telegram_pairings = Table('telegram_pairings', meta,
    Column('telegram_id', String, primary_key=True),
    Column('code_hash', String, unique=True, nullable=False),
    Column('expires', BigInteger, nullable=False))

employee_invites = Table('employee_invites', meta,
    Column('employee_id', ForeignKey('employees.id'), primary_key=True),
    Column('code_hash', String, unique=True, nullable=False),
    Column('secret', Text, nullable=False),
    Column('expires', BigInteger, nullable=False))

phone_challenges = Table('phone_challenges', meta,
    Column('id', String, primary_key=True),
    Column('telegram_id', String, nullable=False),
    Column('employee_id', ForeignKey('employees.id'), nullable=False),
    Column('created', BigInteger, nullable=False),
    Column('secret', Text),
    Column('attempts', Integer, nullable=False, default=0))
