"""Crypto/setup on temporary files only; never install a certificate."""
import json
from pathlib import Path
import sys
import pytest
from cryptography import x509

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from setup_pwa import setup


def workspace(tmp_path):
    credentials = tmp_path / 'infra/mosquitto/local/dev'
    credentials.mkdir(parents=True)
    (credentials/'backend.env').write_text('CORS_ORIGINS=http://localhost:5173\nEXISTING=preserved\n')
    (tmp_path/'.env').write_text('MQTT_LOCAL_DIR=infra/mosquitto/local/dev\n')
    return tmp_path


def test_each_laptop_generates_distinct_keys_with_same_contact_and_preserves_them_on_network_change(tmp_path):
    a=workspace(tmp_path/'a'); b=workspace(tmp_path/'b')
    first=setup(a,'192.168.137.1','demo@example.com')
    setup(b,'192.168.137.1','demo@example.com')
    key=a/'infra/pwa/local/push/private.pem'
    original=key.read_bytes()
    ca=(a/'infra/pwa/local/tls/ca.pem').read_bytes()
    second=setup(a,'172.20.10.3',None)
    assert key.read_bytes()==original
    assert (b/'infra/pwa/local/push/private.pem').read_bytes()!=original
    assert second['caFingerprint']==first['caFingerprint']
    assert (a/'infra/pwa/local/tls/ca.pem').read_bytes()==ca
    leaf=x509.load_pem_x509_certificate((a/'infra/pwa/local/tls/server.pem').read_bytes())
    root=x509.load_pem_x509_certificate(ca)
    leaf.verify_directly_issued_by(root)
    assert '172.20.10.3' in str(leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value)
    env=(a/'infra/mosquitto/local/dev/backend.env').read_text()
    assert 'EXISTING=preserved' in env and 'https://172.20.10.3:8443' in env
    assert 'WEB_PUSH_SUBJECT=mailto:demo@example.com' in env
    assert 'PRIVATE KEY' not in json.dumps(second)


@pytest.mark.parametrize('host',['0.0.0.0','127.0.0.1','8.8.8.8','169.254.1.1','224.0.0.1'])
def test_setup_rejects_non_lan_hosts(tmp_path,host):
    with pytest.raises(ValueError):setup(workspace(tmp_path),host,'demo@example.com')


def test_setup_refuses_partial_ca_instead_of_replacing_phone_trust(tmp_path):
    root=workspace(tmp_path)
    setup(root,'192.168.137.1','demo@example.com')
    (root/'infra/pwa/local/tls/ca-key.pem').unlink()
    with pytest.raises(ValueError):setup(root,'192.168.137.1',None)


def test_legacy_migration_keeps_ip_until_explicit_switch_and_keeps_keys(tmp_path):
    root=workspace(tmp_path)
    first=setup(root,'192.168.137.1','demo@example.com')
    settings=root/'infra/pwa/local/settings.json'
    legacy={key:value for key,value in first.items() if key not in ['settingsVersion','machineId','hostname','addressMode','bindAddress']}
    legacy['origin']='https://192.168.137.1:8443'
    settings.write_text(json.dumps(legacy))
    ca=(root/'infra/pwa/local/tls/ca.pem').read_bytes()
    vapid=(root/'infra/pwa/local/push/private.pem').read_bytes()
    migrated=setup(root,'192.168.137.1',None)
    assert migrated['addressMode']=='ip' and migrated['origin']==legacy['origin']
    stable=setup(root,'192.168.137.1',None,use_hostname=True)
    assert stable['origin']==f'https://{migrated["hostname"]}:8443'
    moved=setup(root,'172.20.10.3',None)
    assert moved['origin']==stable['origin'] and moved['machineId']==stable['machineId']
    assert (root/'infra/pwa/local/tls/ca.pem').read_bytes()==ca
    assert (root/'infra/pwa/local/push/private.pem').read_bytes()==vapid


def test_leaf_is_reused_and_hostname_cannot_silently_change(tmp_path):
    root=workspace(tmp_path); first=setup(root,'192.168.137.1','demo@example.com')
    leaf=root/'infra/pwa/local/tls/server.pem'
    original=leaf.read_bytes(); setup(root,'192.168.137.1',None)
    assert original==leaf.read_bytes()
    with pytest.raises(ValueError,match='Tên PWA'):setup(root,'192.168.137.1',None,hostname='other.local')
    from pwa_config import managed_origins
    assert first['origin'] in managed_origins(first,['192.168.137.1'])
    assert managed_origins({'origin':'https://evil.test:8443','httpsPort':8443},['192.168.137.1'])==[]


@pytest.mark.parametrize('hostname',['BAD.local','x.local.evil.test','-x.local','x-.local','https://x.local','x.local:8443','*.local'])
def test_invalid_hostname_rejected_before_setup(tmp_path,hostname):
    with pytest.raises(ValueError):setup(workspace(tmp_path),'192.168.137.1','demo@example.com',hostname=hostname)


@pytest.mark.parametrize('missing',['tls/ca.pem','tls/server-key.pem','push/private.pem'])
def test_missing_key_material_never_silently_rotates_existing_trust(tmp_path,missing):
    root=workspace(tmp_path);setup(root,'192.168.137.1','demo@example.com')
    (root/'infra/pwa/local'/missing).unlink()
    with pytest.raises(ValueError):setup(root,'192.168.137.1',None)
