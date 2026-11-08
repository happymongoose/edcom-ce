import copy,json
from datetime import datetime,timezone
from Crypto.PublicKey import RSA
import pytest
from api import dkim_rotation as m
def test_staging_is_2048_bit_preserves_active_keys_and_never_exposes_private_material():
 old=RSA.generate(1024).export_key().decode()
 settings={'selector':'dkim','entries':{'sender.example':{'private':old,'txtvalue':'existing-record'},'other.example':{'private':old}}}
 original=copy.deepcopy(settings);p=m.stage(settings,['sender.example'],'edcom202611',datetime(2026,11,8,tzinfo=timezone.utc));v=m.public(p)
 assert settings==original and RSA.import_key(p['entries']['sender.example']['private']).size_in_bits()==2048
 assert v['records'][0]['name']=='edcom202611._domainkey.sender.example' and not v['activation_performed']
 assert 'PRIVATE KEY' not in json.dumps(v) and 'private' not in json.dumps(v)
 bad=copy.deepcopy(p);bad['entries']['sender.example']['txtvalue']='wrong'
 with pytest.raises(ValueError):m.public(bad)
 for domains,chosen in [(['sender.example'],'dkim'),(['missing.example'],'edcom202611'),(['sender.example']*2,'edcom202611'),(['sender.example'],'bad\r\n')]:
  with pytest.raises(ValueError):m.stage(settings,domains,chosen)
def test_wrong_scope_and_exact_dns_publication_are_explicit(tmp_path,monkeypatch):
 from test_deliverability_checks import config,Lookup
 from api.deliverability_checks import observation
 old=RSA.generate(1024).export_key().decode();settings={'entries':{'sender.example':{'private':old}}}
 p=m.stage(settings,['sender.example'],'next');p['owner_cid']=config()['owner_cid']
 path=tmp_path/'plan.json';path.write_text(json.dumps(p));monkeypatch.setattr(m,'PLAN',path)
 row=m.observation(config(),Lookup(),observation,active_settings=settings);assert not row['evidence']['all_published']
 record=m.public(p)['records'][0]
 row=m.observation(config(),Lookup({(record['name'],'TXT'):[record['value']]}),observation,active_settings=settings)
 assert row['evidence']['all_published'] and row['status']=='warning'
 stale=m.observation(config(),Lookup(),observation,active_settings=dict(settings,selector='changed'))
 assert stale['evidence']['source_current'] is False and not stale['evidence']['all_published']
 p['owner_cid']='different-owner';path.write_text(json.dumps(p))
 with pytest.raises(ValueError):m.observation(config(),Lookup(),observation,active_settings=settings)
