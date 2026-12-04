"""Chẩn đoán PWA chỉ đọc; không sửa header/CA/firewall hoặc phát cảnh báo."""
import json
from pathlib import Path
import socket
import ssl
import urllib.request
from datetime import datetime, timezone
from cryptography import x509
from pwa_config import local_hostname, lan_address
from local_dev import ROOT, lan_addresses


def diagnose(root=ROOT):
    directory = Path(root)/'infra/pwa/local'
    settings = json.loads((directory/'settings.json').read_text(encoding='utf-8'))
    hostname = local_hostname(settings['hostname'])
    address = str(lan_address(settings.get('bindAddress',settings['host'])))
    port = settings['httpsPort']
    print('Địa chỉ cố định: https://'+hostname+':'+str(port)+'/#teacher')
    print('Origin đang dùng: '+settings['origin'])
    network = address in lan_addresses()
    print('LAN: '+('OK '+address if network else 'FAIL: IP đã lưu không còn trên laptop; chạy lại npm run dev trên mạng đúng.'))
    ca = x509.load_pem_x509_certificate((directory/'tls/ca.pem').read_bytes())
    cert = x509.load_pem_x509_certificate((directory/'tls/server.pem').read_bytes())
    cert.verify_directly_issued_by(ca)
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    cert_ok = hostname in san.get_values_for_type(x509.DNSName) and min(cert.not_valid_after_utc,ca.not_valid_after_utc)>datetime.now(timezone.utc)
    print('Chứng chỉ tên cố định: '+('OK' if cert_ok else 'FAIL: chạy lại pwa:setup để đối chiếu.'))
    try:
        found={row[4][0] for row in socket.getaddrinfo(hostname,port,type=socket.SOCK_STREAM)}
        dns_ok=found=={address}
        print('Phân giải trên laptop: '+('OK' if dns_ok else 'FAIL')+' '+', '.join(sorted(found)))
    except OSError:
        dns_ok=False;print('Phân giải trên laptop: FAIL; kiểm mDNS và UDP 5353 trong LAN.')
    tls_ok=False
    try:
        # Kết nối IP nhưng xác minh đúng hostname, độc lập với lỗi DNS.
        context=ssl.create_default_context(cafile=str(directory/'tls/ca.pem'))
        with socket.create_connection((address,port),timeout=4) as connection:
            with context.wrap_socket(connection,server_hostname=hostname): pass
        tls_ok=True;print('Gateway/TLS: OK')
    except (OSError,ssl.SSLError):print('Gateway/TLS: FAIL; kiểm npm run dev và TCP '+str(port)+'.')
    api_ok=False
    if tls_ok and dns_ok:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=context))
        try:
            with opener.open(f'https://{hostname}:{port}/api/v1/health',timeout=5) as response:
                api_ok=response.status==200
            print('Backend qua HTTPS: '+('OK' if api_ok else 'FAIL'))
        except (OSError,ValueError):print('Backend qua HTTPS: FAIL; kiểm Docker/backend.')
    print('iPhone: cần mở địa chỉ trên máy thật; kiểm tra laptop không chứng minh điện thoại đã vào được.')
    return network and cert_ok and dns_ok and tls_ok and api_ok


if __name__ == '__main__':
    try:raise SystemExit(0 if diagnose() else 1)
    except (OSError,ValueError,KeyError):
        raise SystemExit('Cấu hình/chứng chỉ PWA chưa đầy đủ. Chạy npm run pwa:setup; không xóa khóa để sửa lỗi.') from None
