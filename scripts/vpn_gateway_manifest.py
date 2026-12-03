"""Convert an existing production VPN manifest into the fixed gateway layout."""
from __future__ import annotations

import argparse
from copy import deepcopy
import ipaddress
import json
from pathlib import Path


def production_manifest(legacy, preview, *, app_image, direct_image, tunnel_image, subnet):
    network = ipaddress.IPv4Network(subnet)
    if not network.is_private:
        raise ValueError('The Picker gateway needs a private IPv4 network.')

    settings = deepcopy(legacy['x-m3u-vpn'])
    app_name = settings['service']
    app = deepcopy(legacy['services'][app_name])
    tunnel = deepcopy(legacy['services']['gluetun'])
    if app['container_name'] != 'm3u-picker' or app['environment'].get('M3U_DATA_DIR') != '/app/data':
        raise ValueError('This migration requires the production Picker manifest.')
    if settings['ports'] != ['9999:9999']:
        raise ValueError('This migration expects only the 9999 TCP port binding.')
    normal_command = settings['normal_command']
    if normal_command[-1] != 'src.app:app':
        raise ValueError('The original production application entry point is unknown.')

    services = preview['services']
    gateway_env = services['setup']['environment']
    app['environment'].update({key: value for key, value in gateway_env.items() if key.lower().endswith('_proxy')})
    app['environment'].update(M3U_PORT='9999', M3U_VPN_GATEWAY='1', M3U_VPN_CONTAINER='m3u-picker-vpn-gateway-9999',
                              M3U_VPN_PROTECTED_PROXY='http://gluetun:8888', M3U_VPN_DIRECT_PROXY='http://direct:8888')
    app['image'] = app_image
    app['entrypoint'] = settings['normal_entrypoint']
    app['command'] = [*normal_command[:-1], 'src.gateway_runtime:application']
    for field in ('network_mode', 'depends_on', 'ports'):
        app.pop(field, None)
    app['networks'] = {'picker': None}
    handoff = {'type': 'volume', 'source': 'vpn-gateway-handoff', 'target': '/picker-vpn'}
    app['volumes'].append(handoff.copy())

    ingress = deepcopy(services['ingress'])
    ingress['image'] = app_image
    ingress['command'] = ['python', '-m', 'tcp_relay', '9999', app_name, '9999']
    ingress['ports'] = settings['ports'][:]

    direct = deepcopy(services['direct'])
    direct.pop('build', None)
    direct['image'] = direct_image

    for field in ('ports', 'profiles', 'entrypoint'):
        tunnel.pop(field, None)
    tunnel['image'] = tunnel_image
    tunnel['container_name'] = 'm3u-picker-vpn-gateway-9999'
    tunnel['networks'] = deepcopy(services['tunnel']['networks'])
    tunnel['healthcheck'] = deepcopy(services['tunnel']['healthcheck'])
    tunnel['volumes'].append(handoff.copy())
    tunnel_env = tunnel['environment']
    lan_subnets = [item.strip() for item in tunnel_env.get('FIREWALL_OUTBOUND_SUBNETS', '').split(',') if item.strip()]
    tunnel_env.update(HTTPPROXY='on', HTTPPROXY_LOG='off',
                      FIREWALL_OUTBOUND_SUBNETS=','.join(dict.fromkeys([*lan_subnets, str(network)])))

    return {
        'name': 'm3u-picker-gateway-9999',
        'services': {app_name: app, 'ingress': ingress, 'direct': direct, 'gluetun': tunnel},
        'networks': {'picker': {'internal': True, 'ipam': {'config': [{'subnet': str(network)}]}}, 'front': {}, 'wan': {}},
        'volumes': {**deepcopy(legacy['volumes']), 'vpn-gateway-handoff': {
            'driver_opts': {'type': 'tmpfs', 'device': 'tmpfs', 'o': 'size=1m,mode=0700'},
        }},
        'x-m3u-vpn': {**settings, 'gateway': True},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy', type=Path)
    parser.add_argument('preview', type=argparse.FileType('r'))
    parser.add_argument('output', type=Path)
    parser.add_argument('--app-image', required=True)
    parser.add_argument('--direct-image', required=True)
    parser.add_argument('--tunnel-image', required=True)
    parser.add_argument('--subnet', default='172.30.248.0/24')
    args = parser.parse_args()
    legacy = json.loads(args.legacy.read_text(encoding='utf-8-sig'))
    graph = production_manifest(legacy, json.load(args.preview), app_image=args.app_image,
                                direct_image=args.direct_image, tunnel_image=args.tunnel_image, subnet=args.subnet)
    # The manifest carries settings already present in the installation. Avoid
    # dumping either resolved environment or configured mount paths to stdout.
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(graph, handle, indent=2)
        handle.write('\n')


if __name__ == '__main__':
    main()
