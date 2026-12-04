"""Participant codes only; no names, diagnoses, or fabricated measurements."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import select
from app.db.models import CaptureRun, OperationalRecord
from app.services.operational_store import read_record, write_record


@lru_cache(maxsize=1)
def seed_groups():
    return json.loads(Path(__file__).with_name('subject_catalog_seed.json').read_text(encoding='utf-8'))['groups']


def catalog(db):
    groups = {g['group_id']: {**g, 'subject_ids': set(g['subject_ids'])} for g in seed_groups()}
    rows = db.scalars(select(OperationalRecord).where(OperationalRecord.namespace.in_(
        ['subject_group', 'subject_registration', 'capture_import', 'capture_annotations']))).all()
    codes = set()
    for row in rows:
        value = json.loads(row.payload_json)
        if row.namespace == 'subject_group':
            groups[row.key] = {**value, 'subject_ids': set()}
        elif row.namespace == 'subject_registration':
            codes.add(row.key)
        elif row.namespace == 'capture_annotations':
            if value: codes.add(value[-1]['subject_id'])
        elif value.get('subject_id'):
            codes.add(value['subject_id'])
    for text in db.scalars(select(CaptureRun.result_json).where(CaptureRun.state == 'LABELED')):
        if text: codes.add(json.loads(text)['subject_id'])
    others = set()
    for code in codes:
        match = next((g for g in groups.values() if code.startswith(g['prefix']) and code[len(g['prefix']):].isdigit()), None)
        if match: match['subject_ids'].add(code)
        else: others.add(code)
    result = []
    for group in groups.values():
        codes = sorted(group['subject_ids'], key=lambda code: int(code[len(group['prefix']):]))
        next_number = max((int(code[len(group['prefix']):]) for code in codes), default=0) + 1
        result.append({**group, 'subject_ids': codes, 'next_subject_id': group['prefix'] + str(next_number).zfill(group['padding'])})
    if others:
        result.append({'group_id':'other','name':'Mã đã lưu khác','kind':'other','prefix':'','padding':0,
                       'subject_ids':sorted(others),'next_subject_id':None})
    return {'groups': result}


def add_school(db, name):
    name = ' '.join(name.split())
    if len(name) < 2: raise HTTPException(422, 'SCHOOL_NAME_REQUIRED')
    normalized = unicodedata.normalize('NFKD', name.replace('đ', 'd').replace('Đ', 'D'))
    code = re.sub(r'[^A-Z0-9]+', '_', normalized.encode('ascii', 'ignore').decode().upper()).strip('_')
    if code.startswith('TRUONG_'): code = code[7:]
    if not code or not code[0].isalnum() or len(code) > 48:
        raise HTTPException(422, 'SCHOOL_CODE_INVALID')
    existing = next((g for g in catalog(db)['groups'] if g['group_id'] == code), None)
    if existing: return existing
    group = {'group_id':code, 'name':name, 'kind':'school', 'prefix':code+'_', 'padding':3}
    write_record(db, 'subject_group', code, group)
    return {**group, 'subject_ids':[], 'next_subject_id':code+'_001'}


def register_subject(db, group_id, subject_id, capture_id):
    # Called within the label transaction: a failed save cannot consume a new ID.
    existing = read_record(db, 'subject_registration', subject_id, {})
    if existing.get('capture_id') == capture_id and existing.get('group_id') == group_id:
        return  # Idempotent retry of this exact capture.
    group = next((g for g in catalog(db)['groups'] if g['group_id'] == group_id), None)
    if not group or group['next_subject_id'] is None:
        raise HTTPException(422, 'SUBJECT_GROUP_INVALID')
    if subject_id != group['next_subject_id']:
        raise HTTPException(409, 'SUBJECT_CODE_CHANGED_REFRESH')
    write_record(db, 'subject_registration', subject_id, {'capture_id':capture_id, 'group_id':group_id})
