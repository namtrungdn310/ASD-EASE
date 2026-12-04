"""Quy tắc cấu hình PWA dùng chung cho setup và launcher, không đọc secret."""
import ipaddress
import re
from urllib.parse import urlsplit


def local_hostname(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.local', value):
        raise ValueError('Hostname cần dạng asd-ease-tenmay.local, chữ thường/số/gạch nối, không có URL hoặc cổng.')
    return value


def managed_origins(settings, addresses):
    """Chỉ nhận origin HTTPS chính và tên dự phòng khớp cấu hình đã validate."""
    parsed = urlsplit(settings.get('origin', ''))
    if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        return []
    port = settings.get('httpsPort', 8443)
    if type(port) is not int or not 1 <= port <= 65535:
        return []
    candidates = set(addresses)
    if settings.get('settingsVersion') == 2:
        candidates.add(local_hostname(settings.get('hostname')))
    if parsed.hostname not in candidates or parsed.port != port:
        return []
    return list(dict.fromkeys([parsed.geturl(), *(
        [f'https://{settings["hostname"]}:{port}'] if settings.get('settingsVersion') == 2 else [])]))


def lan_address(host):
    address = ipaddress.IPv4Address(host)
    if not address.is_private or address.is_loopback or address.is_link_local or address.is_unspecified or address.is_multicast:
        raise ValueError('Chọn IPv4 LAN của laptop, không dùng IP công cộng/loopback.')
    return address
