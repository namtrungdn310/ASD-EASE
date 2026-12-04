"""Sinh CA/TLS/VAPID cho từng laptop. Không cài CA hoặc mở firewall tự động."""
from __future__ import annotations
import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
import json
from pathlib import Path
import re
import socket
import os
import secrets
from pwa_config import local_hostname, lan_address

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from local_dev import ROOT, read_env, write_env, definitions, lan_addresses


def private_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_bytes(data)
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def private_bytes(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def setup(root, host, contact, *, https_port=8443, certificate_port=8444, credentials=None,
          hostname=None, use_hostname=False, ip_mode=False):
    address = lan_address(host)
    for port in [https_port, certificate_port]:
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Cổng PWA phải là số nguyên 1..65535.')
    if https_port == certificate_port:
        raise ValueError('Cổng HTTPS và tải CA phải khác nhau.')
    local = root/'infra/pwa/local'
    settings_file = local/'settings.json'
    previous = json.loads(settings_file.read_text(encoding='utf-8')) if settings_file.exists() else {}
    if previous and previous.get('settingsVersion', 1) not in (1, 2):
        raise ValueError('Phiên bản cấu hình PWA chưa được hỗ trợ.')
    if previous.get('settingsVersion') == 2 and not re.fullmatch('[a-f0-9]{8}', previous.get('machineId', '')):
        raise ValueError('Cấu hình PWA thiếu mã máy; khôi phục cấu hình, không tự đổi danh tính.')
    if previous.get('settingsVersion') == 2: local_hostname(previous.get('hostname'))
    machine_id = previous.get('machineId') or secrets.token_hex(4)
    old_hostname = previous.get('hostname')
    hostname = local_hostname(hostname or old_hostname or f'asd-ease-{machine_id}.local')
    if old_hostname and hostname != old_hostname:
        raise ValueError('Tên PWA đã được lưu; đổi tên sẽ đổi ứng dụng đã cài. Giữ tên hiện tại.')
    # Giữ origin IP đang được iPhone sử dụng; chuyển rõ bằng --use-hostname sau thử mDNS.
    mode = previous.get('addressMode', 'ip' if previous else 'hostname')
    if use_hostname: mode = 'hostname'
    if ip_mode: mode = 'ip'
    if mode not in ('ip', 'hostname'): raise ValueError('addressMode không hợp lệ.')
    contact = contact or previous.get('contact', '')
    contact = contact.removeprefix('mailto:')
    if not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', contact):
        raise ValueError('Cần email liên hệ: npm run pwa:setup -- --contact ban@example.com')
    env = read_env(root/'.env')
    directory = Path(credentials) if credentials else root/env.get('MQTT_LOCAL_DIR', 'infra/mosquitto/local/dev')
    directory = directory.resolve()
    if not directory.is_relative_to((root/'infra/mosquitto/local').resolve()) or not (directory/'backend.env').is_file():
        raise ValueError('Chạy npm run dev để tạo bộ cấu hình local trước, rồi chạy pwa:setup.')
    tls = local/'tls'; tls.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    if (tls/'ca-key.pem').exists() != (tls/'ca.pem').exists():
        raise ValueError('Bộ CA local thiếu tệp; khôi phục bộ CA đầy đủ trước khi setup lại.')
    if previous and not (tls/'ca.pem').exists():
        raise ValueError('Cấu hình đã có nhưng CA bị mất; khôi phục CA, không tự đổi chứng chỉ iPhone đã tin.')
    if (tls/'ca-key.pem').exists() and (tls/'ca.pem').exists():
        ca_key = serialization.load_pem_private_key((tls/'ca-key.pem').read_bytes(), None)
        ca = x509.load_pem_x509_certificate((tls/'ca.pem').read_bytes())
        if ca_key.public_key().public_numbers() != ca.public_key().public_numbers():
            raise ValueError('Khóa và chứng chỉ CA local không khớp; cần khôi phục cùng một bộ.')
        if ca.not_valid_after_utc <= now + timedelta(days=7):
            raise ValueError('CA local gần hết hạn; cần tạo bộ CA mới và cài lại trên điện thoại.')
    else:
        ca_key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f'ASD-EASE Local CA - {socket.gethostname()}')])
        ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5))
            .not_valid_after(now+timedelta(days=730)).add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=False, content_commitment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                encipher_only=None, decipher_only=None), critical=True).sign(ca_key, hashes.SHA256()))
        private_file(tls/'ca-key.pem', private_bytes(ca_key))
        (tls/'ca.pem').write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (tls/'ca.cer').write_bytes(ca.public_bytes(serialization.Encoding.DER))
    names = [x509.IPAddress(address), x509.IPAddress(ipaddress.ip_address('127.0.0.1')),
             x509.DNSName('localhost'), x509.DNSName(hostname)]
    reuse = False
    if (tls/'server-key.pem').exists() != (tls/'server.pem').exists():
        raise ValueError('Bộ chứng chỉ server thiếu tệp; khôi phục cùng bộ trước khi setup lại.')
    if (tls/'server-key.pem').exists() and (tls/'server.pem').exists():
        key = serialization.load_pem_private_key((tls/'server-key.pem').read_bytes(), None)
        leaf = x509.load_pem_x509_certificate((tls/'server.pem').read_bytes())
        try: leaf.verify_directly_issued_by(ca)
        except Exception as error: raise ValueError('Chứng chỉ server không thuộc CA đang dùng.') from error
        if key.public_key().public_numbers() != leaf.public_key().public_numbers():
            raise ValueError('Khóa và chứng chỉ server không khớp; khôi phục cùng bộ.')
        reuse = (leaf.not_valid_after_utc > now+timedelta(days=7)
                 and set(leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value) == set(names))
    if not reuse:
        server_key = ec.generate_private_key(ec.SECP256R1())
        leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)]))
            .issuer_name(ca.subject).public_key(server_key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=5)).not_valid_after(min(now+timedelta(days=90), ca.not_valid_after_utc))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName(names), critical=False)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256()))
        private_file(tls/'server-key.pem', private_bytes(server_key))
        private_file(tls/'server.pem', leaf.public_bytes(serialization.Encoding.PEM))
    vapid = local/'push/private.pem'
    if previous and not vapid.exists():raise ValueError('Khóa VAPID bị mất; khôi phục khóa để giữ đăng ký thông báo.')
    if vapid.exists():
        vapid_key=serialization.load_pem_private_key(vapid.read_bytes(),None)
        if not isinstance(vapid_key,ec.EllipticCurvePrivateKey) or not isinstance(vapid_key.curve,ec.SECP256R1):
            raise ValueError('Khóa VAPID không hợp lệ; không tự thay khóa.')
    if not vapid.exists():private_file(vapid, private_bytes(ec.generate_private_key(ec.SECP256R1())))
    origin = f'https://{hostname if mode == "hostname" else host}:{https_port}'
    backend = read_env(directory/'backend.env')
    origins = list(dict.fromkeys([*backend.get('CORS_ORIGINS', 'http://localhost:5173').split(','), origin,
                                 f'https://{hostname}:{https_port}', f'https://{host}:{https_port}']))
    write_env(directory/'backend.env', {'CORS_ORIGINS':','.join(origins), 'PWA_PUBLIC_ORIGIN':origin,
        'WEB_PUSH_ENABLED':'true', 'WEB_PUSH_PRIVATE_KEY_FILE':'/app/pwa-push/private.pem',
        'WEB_PUSH_SUBJECT':'mailto:'+contact})
    settings = {'settingsVersion':2, 'machineId':machine_id, 'hostname':hostname,
        'addressMode':mode, 'bindAddress':host, 'host':host, 'httpsPort':https_port, 'certificatePort':certificate_port,
        'backendPort':int(env.get('BACKEND_HOST_PORT', '8002')), 'origin':origin, 'contact':contact,
        'caFingerprint':ca.fingerprint(hashes.SHA256()).hex()}
    private_file(settings_file, (json.dumps(settings, indent=2)+'\n').encode())
    return settings


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host'); parser.add_argument('--contact'); parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--hostname'); parser.add_argument('--use-hostname', action='store_true')
    parser.add_argument('--ip-mode', action='store_true')
    args = parser.parse_args()
    try:
        header = ROOT/'ai/edge_firmware/include/network_config.h'
        host = args.host or definitions(header.read_text(encoding='utf-8-sig')).get('MQTT_BROKER_HOST')
        if host not in lan_addresses():raise ValueError('IP này chưa có trên laptop; kiểm tra Wi-Fi/Hotspot.')
        settings = setup(ROOT, host, args.contact, hostname=args.hostname, use_hostname=args.use_hostname, ip_mode=args.ip_mode)
        if not args.quiet:
            print('PWA: '+settings['origin']+'/#teacher')
            print(f"Ten co dinh: https://{settings['hostname']}:{settings['httpsPort']}/#teacher")
            print(f"Tai CA tren iPhone: http://{host}:{settings['certificatePort']}/ca.cer")
            print('CA SHA-256: '+settings['caFingerprint'])
            print('Da tao cau hinh local. Chay lai npm run dev; chua tu cai CA hoac mo firewall.')
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
