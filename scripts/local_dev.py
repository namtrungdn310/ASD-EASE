"""Chuẩn bị cấu hình cho npm run dev; stdout chỉ có metadata, không có secret."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess

from setup_local_mqtt import provision

ROOT = Path(__file__).resolve().parents[1]
HEADER = Path('ai/edge_firmware/include/network_config.h')


def read_env(path):
    if not path.exists():
        return {}
    return {key.strip(): value.strip().strip('\"\'')
            for line in path.read_text(encoding='utf-8-sig').splitlines()
            if line.strip() and not line.lstrip().startswith('#') and '=' in line
            for key, value in [line.split('=', 1)]}


def write_env(path, updates):
    lines = path.read_text(encoding='utf-8-sig').splitlines() if path.exists() else []
    seen = set()
    for index, line in enumerate(lines):
        key = line.split('=', 1)[0].strip()
        if key in updates:
            lines[index] = f'{key}={updates[key]}'
            seen.add(key)
    lines += [f'{key}={value}' for key, value in updates.items() if key not in seen]
    wire = '\n'.join(lines) + '\n'
    if not path.exists() or path.read_text(encoding='utf-8-sig') != wire:
        path.write_text(wire, encoding='utf-8', newline='\n')


def definitions(source):
    result = {}
    pattern = r'^\s*#define\s+(\w+)\s+("(?:\\.|[^"\\])*"|[^\s/]+)'
    for name, token in re.findall(pattern, source, re.M):
        try:
            result[name] = json.loads(token)
        except ValueError:
            raise ValueError(f'Không đọc được #define {name}; dùng chuỗi trong nháy kép hoặc số nguyên.') from None
    return result


def set_definitions(source, updates):
    for name, value in updates.items():
        line = f'#define {name} {json.dumps(value, ensure_ascii=False)}'
        pattern = rf'^\s*#define\s+{re.escape(name)}\s+[^\r\n]*$'
        if re.search(pattern, source, re.M):
            source = re.sub(pattern, lambda _: line, source, flags=re.M)
        else:
            source += '\n' + line + '\n'
    return source


def usable_ip(value):
    try:
        address = ipaddress.ip_address(value)
        return address.version == 4 and address.is_private and not (
            address.is_loopback or address.is_link_local or address.is_unspecified or address.is_multicast)
    except ValueError:
        return False


def lan_addresses():
    preferred = []
    adapters = []
    if os.name == 'nt':
        query = ('@(Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } | '
                 'ForEach-Object { $_.IPv4Address.IPAddress }) | ConvertTo-Json -Compress')
        run = subprocess.run(['powershell', '-NoProfile', '-Command', query], capture_output=True, text=True)
        if run.returncode == 0 and run.stdout.strip():
            values = json.loads(run.stdout)
            preferred = values if isinstance(values, list) else [values]
        # Hotspot không có gateway và có thể không đăng ký vào hostname/DNS.
        run = subprocess.run(['powershell', '-NoProfile', '-Command',
            '@(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.AddressState -eq "Preferred" } | '
            'ForEach-Object { $_.IPAddress }) | ConvertTo-Json -Compress'], capture_output=True, text=True)
        if run.returncode == 0 and run.stdout.strip():
            values = json.loads(run.stdout)
            adapters = values if isinstance(values, list) else [values]
    all_ips = {entry[4][0] for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    return list(dict.fromkeys(value for value in [*preferred, *adapters, *sorted(all_ips)] if usable_ip(value)))


def primary_lan_addresses():
    """Chỉ tự chọn adapter vật lý đang có gateway; không đoán IP WSL/VMware/VPN."""
    if os.name != 'nt':
        return []  # Máy khác vẫn dùng IP hợp lệ đã điền trong header.
    query = ('@(Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and '
             '$_.NetAdapter.HardwareInterface -and $_.NetAdapter.Status -eq "Up" } | '
             'ForEach-Object { $_.IPv4Address.IPAddress }) | ConvertTo-Json -Compress')
    run = subprocess.run(['powershell', '-NoProfile', '-Command', query],
                         capture_output=True, text=True)
    if run.returncode != 0 or not run.stdout.strip():
        return []
    try:
        values = json.loads(run.stdout)
    except ValueError:
        return []
    values = values if isinstance(values, list) else [values]
    return list(dict.fromkeys(value for value in values if isinstance(value, str) and usable_ip(value)))


def prepare(root=ROOT, *, addresses=None, primary_addresses=None, provisioner=provision):
    root = Path(root).resolve()
    if addresses is None:
        addresses = lan_addresses()
        if primary_addresses is None:
            primary_addresses = primary_lan_addresses()
    elif primary_addresses is None:
        primary_addresses = addresses  # Địa chỉ do caller/test cung cấp có chủ đích.
    if not addresses:
        raise ValueError('Chưa có IPv4 LAN. Kết nối laptop với Wi-Fi/router/hotspot trước.')
    header = root / HEADER
    exists = header.exists()
    source = (header if exists else header.with_name('network_config.example.h')).read_text(encoding='utf-8-sig')
    config = definitions(source)
    host = str(config.get('MQTT_BROKER_HOST', ''))
    if host not in addresses or not usable_ip(host):
        candidates = list(dict.fromkeys(ip for ip in primary_addresses
                                       if usable_ip(ip) and ip in addresses))
        if len(candidates) != 1:
            raise ValueError('Chưa xác định được duy nhất một IPv4 LAN vật lý để tự cập nhật. '
                             f'IP broker đã cấu hình ({host or "chưa có"}) hiện không khả dụng trên laptop. '
                             'Nếu dùng Mobile hotspot: bật lại và tắt chế độ tự tắt/Power saving, rồi chạy lại lệnh. '
                             'Điền MQTT_BROKER_HOST bằng IP laptop trên mạng ESP đang dùng. '
                             'IP LAN vật lý: ' + (', '.join(candidates) or 'chưa tìm thấy') + '.')
        host = candidates[0]
    host_changed = host != str(config.get('MQTT_BROKER_HOST', ''))
    port = config.get('MQTT_BROKER_PORT', 1883)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('MQTT_BROKER_PORT phải là số nguyên1..65535.')
    if config.get('MQTT_USE_TLS', 0) != 0:
        raise ValueError('Launcher local dùng broker LAN plaintext. Không tự hạ TLS; đối chiếu cấu hình TLS riêng trước.')
    device_id = config.get('MQTT_DEVICE_ID', 'ESP32-001')
    if not isinstance(device_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', device_id):
        raise ValueError('MQTT_DEVICE_ID không hợp lệ.')

    environment = read_env(root / '.env')
    project = environment.get('COMPOSE_PROJECT_NAME', 'asd-ease-local')
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', project):
        raise ValueError('COMPOSE_PROJECT_NAME không hợp lệ.')
    directory = (root / environment.get('MQTT_LOCAL_DIR', './infra/mosquitto/local/dev')).resolve()
    if not directory.is_relative_to(root / 'infra/mosquitto/local'):
        raise ValueError('MQTT_LOCAL_DIR cho launcher phải nằm trong infra/mosquitto/local/ đã được Git bỏ qua.')
    fresh = not directory.exists() or not any(directory.iterdir())
    if fresh:
        provisioner(directory, device_id=device_id)
    required = ['backend.env', 'firmware-device.json', 'device-registry.json', 'passwords', 'acl']
    if not all((directory / name).is_file() for name in required):
        raise ValueError('Thư mục local chưa đủ credential/registry/ACL. Giữ nguyên để đối chiếu, không ghi đè cấu hình dở.')
    identity = json.loads((directory / 'firmware-device.json').read_text())
    registry = json.loads((directory / 'device-registry.json').read_text())
    if identity.get('device_id') != device_id or identity.get('data_origin') != 'DEVICE':
        raise ValueError('Device ID trong header khác bộ credential local. Đối chiếu trước; không tự đổi identity.')
    if not any(row.get('device_id') == device_id and row.get('data_origin') == 'DEVICE'
               and row.get('transport') == 'mqtt' and row.get('mqtt_username') == identity.get('username') for row in registry):
        raise ValueError('Registry không khớp identity MQTT của thiết bị.')
    backend = read_env(directory / 'backend.env')
    if any(len(backend.get(key, '')) < 32 for key in ['OPERATOR_TOKEN', 'COOKIE_SECRET']):
        raise ValueError('Bộ local thiếu secret người vận hành/cookie hợp lệ.')
    if not identity.get('password') or not identity.get('username') or identity['username'] == backend.get('MQTT_USERNAME'):
        raise ValueError('Credential thiết bị phải riêng với backend.')

    raw_port=int(environment.get('RAW_HOST_PORT','8003'))
    if not 1<=raw_port<=65535:raise ValueError('RAW_HOST_PORT phải thuộc 1..65535.')
    raw_token=identity.get('http_token','')
    if raw_token:
        registered=next(row for row in registry if row.get('device_id')==device_id)
        if raw_token!=registered.get('http_token'):raise ValueError('HTTP identity không khớp registry; giữ cấu hình để đối chiếu.')
    updated = set_definitions(source, {
        'ASD_NETWORK_ENABLED': 1, 'MQTT_DEVICE_ID': device_id,
        'MQTT_BROKER_HOST': host, 'MQTT_BROKER_PORT': port,
        'MQTT_USERNAME': identity['username'], 'MQTT_PASSWORD': identity['password'],
        'MQTT_USE_TLS': 0, 'ASD_ALLOW_INSECURE_LAN': 1, 'BACKEND_HOST': host,
        'BACKEND_PORT':raw_port,'DEVICE_HTTP_TOKEN':raw_token,'ASD_RAW_ENABLED':int(bool(raw_token)),
    })
    changed = not exists or updated != source
    if changed:
        header.write_text(updated, encoding='utf-8', newline='\n')
    lan_hosts = list(dict.fromkeys([host, *(ip for ip in addresses if usable_ip(ip))]))
    origins = ','.join(['http://localhost:5173', 'http://127.0.0.1:5173', *(f'http://{ip}:5173' for ip in lan_hosts)])
    pwa_file = root / 'infra/pwa/local/settings.json'
    if pwa_file.is_file():
        from pwa_config import managed_origins
        pwa = json.loads(pwa_file.read_text(encoding='utf-8'))
        for origin in managed_origins(pwa, lan_hosts):
            origins += ',' + origin
    write_env(directory / 'backend.env', {'CORS_ORIGINS': origins,
        'AUTO_SESSION_ENABLED': 'true', 'AUTO_SESSION_DEVICE_ID': device_id})
    relative = './' + directory.relative_to(root).as_posix()
    compose = {'COMPOSE_PROJECT_NAME': project, 'MQTT_LOCAL_DIR': relative,
               'MQTT_BIND_IP': host, 'MQTT_HOST_PORT': str(port), 'APP_BIND_IP': '127.0.0.1',
               'RAW_BIND_IP':host,'RAW_HOST_PORT':str(raw_port)}
    write_env(root / '.env', compose)
    return {'compose': compose, 'credentialsDirectory': str(directory), 'deviceId': device_id,
            'brokerHost': host, 'lanHosts': lan_hosts, 'brokerPort': port, 'firmwareChanged': changed,
            'brokerHostChanged': host_changed,
            'wifiConfigured': all(config.get(key) not in (None, '', 'CHANGE_ME') for key in ['WIFI_SSID', 'WIFI_PASSWORD'])}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.parse_args()
    try:
        print(json.dumps(prepare(), ensure_ascii=False))
    except ValueError as error:
        import sys
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
    except (OSError, subprocess.CalledProcessError):
        # Không dump biến config, header hay đầu vào JSON có secret.
        import sys
        print('Không chuẩn bị được cấu hình local. Kiểm tra network_config.h/IP LAN và bộ credential local.', file=sys.stderr)
        raise SystemExit(1)
