"""Responder LAN độc lập; chỉ quảng bá danh tính HTTPS, không có credential."""
import argparse
import asyncio
import ipaddress
import json
import socket
import sys
from pwa_config import lan_address, local_hostname
from zeroconf import DNSAddress, DNSOutgoing, DNSQuestion, IPVersion, RecordUpdateListener, ServiceInfo
from zeroconf.asyncio import AsyncZeroconf
from zeroconf.const import _TYPE_A, _TYPE_AAAA, _CLASS_IN, _FLAGS_QR_QUERY
from zeroconf._utils.time import current_time_millis


async def lookup(zc, hostname, seconds=1.5):
    """Query A/AAAA trực tiếp, không dùng DNS cache/getaddrinfo của Windows."""
    host = local_hostname(hostname) + '.'
    class Records(RecordUpdateListener):
        def async_update_records(self, zc, now, records): pass
    listener=Records()
    questions=[DNSQuestion(host,kind,_CLASS_IN) for kind in (_TYPE_A,_TYPE_AAAA)]
    zc.zeroconf.add_listener(listener,questions)
    try:
        await asyncio.sleep(0)
        for _ in range(2):
            outgoing=DNSOutgoing(_FLAGS_QR_QUERY)
            for question in questions:outgoing.add_question(question)
            zc.zeroconf.async_send(outgoing)
            await asyncio.sleep(seconds/2)
        return sorted({str(ipaddress.ip_address(record.address))
                       for record in zc.zeroconf.cache.entries_with_name(host)
                       if isinstance(record, DNSAddress) and not record.is_expired(current_time_millis())})
    finally:zc.zeroconf.remove_listener(listener)


def check_addresses(found, address):
    if any(value != address for value in found):
        raise ValueError('PWA_HOSTNAME_CONFLICT: tên đã trỏ đến máy khác; không tự đổi tên.')


class HostGuard(RecordUpdateListener):
    def __init__(self, hostname, address, conflict):
        self.hostname, self.address, self.conflict = hostname + '.', address, conflict

    def async_update_records(self, zc, now, records):
        for update in records:
            record = update.new
            if (isinstance(record, DNSAddress) and record.name.lower() == self.hostname
                    and not record.is_expired(now) and str(ipaddress.ip_address(record.address)) != self.address):
                self.conflict.set()


async def serve(hostname, address, port, *, duration=None):
    hostname = local_hostname(hostname); lan_address(address)
    zc = AsyncZeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
    registered = False
    conflict = asyncio.Event()
    guard = HostGuard(hostname, address, conflict)
    info = ServiceInfo('_https._tcp.local.', f'{hostname[:-6]}._https._tcp.local.',
                       addresses=[socket.inet_aton(address)], port=port, server=hostname+'.',
                       properties={'path':'/#teacher'}, host_ttl=30, other_ttl=30)
    tasks = []
    try:
        check_addresses(await lookup(zc, hostname), address)
        zc.zeroconf.add_listener(guard, None)
        await (await zc.async_register_service(info, allow_name_change=False))
        registered = True
        print(json.dumps({'status':'ready','hostname':hostname,'address':address}), flush=True)
        async def stdin_stop():
            while True:
                line = await asyncio.to_thread(sys.stdin.readline)
                if not line or line.strip() == 'stop': return
        tasks = [asyncio.create_task(conflict.wait()), asyncio.create_task(
            asyncio.sleep(duration) if duration else stdin_stop())]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if tasks[0] in done: raise ValueError('PWA_HOSTNAME_CONFLICT: phát hiện máy khác dùng cùng tên.')
    finally:
        for task in tasks: task.cancel()
        zc.zeroconf.remove_listener(guard)
        if registered: await (await zc.async_unregister_service(info))
        await zc.async_close()


async def main(args):
    if args.probe:
        zc = AsyncZeroconf(interfaces=[args.address], ip_version=IPVersion.V4Only)
        try: print(json.dumps({'addresses':await lookup(zc,args.hostname)}), flush=True)
        finally: await zc.async_close()
    else: await serve(args.hostname,args.address,args.port,duration=args.duration)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hostname',required=True); parser.add_argument('--address',required=True)
    parser.add_argument('--port',type=int,default=8443); parser.add_argument('--probe',action='store_true')
    parser.add_argument('--duration',type=float)
    args = parser.parse_args()
    try: asyncio.run(main(args))
    except (ValueError, OSError) as error:
        print(str(error),file=sys.stderr); sys.exit(1)
    except Exception:
        print('PWA_MDNS_FAILED: kiểm tra tên bị trùng, interface và multicast LAN.',file=sys.stderr); sys.exit(1)
