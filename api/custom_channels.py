"""Plex TV channel guides, playlist exports, and playback routes."""

import time
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

from flask import Response, has_request_context, jsonify, request, stream_with_context

import core
import custom_channels as service
import plex_auth
from media import browser
from media.scheduled_channel import segments_at
from settings import load_settings
from .episode_test import stream_plan
from .http import json_error

service.install(core)


def local_url(identity):
    service.channel(identity)
    return f'http://127.0.0.1:{load_settings().port}/stream/custom/{identity}.ts'


def programme(p, state):
    ads = state.get('ads') or {}
    return {
        'title': p['title'],
        'subtitle': 'With commercials' if ads.get('enabled') else '',
        'description': 'Custom Plex channel',
        'categories': ['TV'],
        'season': p['season'],
        'episode': p['episode'],
        'start': datetime.fromtimestamp(p['start'], timezone.utc).isoformat(),
        'stop': datetime.fromtimestamp(p['stop'], timezone.utc).isoformat(),
    }


def channel_logo(row):
    category = row.get('category_id') if row.get('kind') == 'category' else None
    if category not in {identity for identity, _name, _tags in service.CATEGORY_CHANNELS}:
        return ''
    return f'/static/icons/categories/{category}.png?v=1'


def _guide_item(row, state, now):
    window_end = now + 5 * 86400
    entries = [
        programme(entry, state)
        for entry in state['programmes']
        if entry['stop'] > now and entry['start'] < window_end
    ]
    current = next(
        (entry for entry in entries if datetime.fromisoformat(entry['start']).timestamp() <= now),
        None,
    )
    upcoming = [entry for entry in entries if entry is not current]
    return {
        'number': row['number'],
        'name': row['name'],
        'group': 'Custom Channels',
        'logo': channel_logo(row),
        'tvg_id': 'custom-' + row['id'],
        'generated': True,
        'available': True,
        'play_url': '/guide/play/custom/' + row['id'],
        'now': current,
        'next': upcoming[0] if upcoming else None,
        'upcoming': upcoming,
    }


def guide_items():
    if not service.settings()['enabled']:
        return []
    now = time.time()
    items = []
    for row in service.read('channels.json', []):
        if not row['enabled']:
            continue
        try:
            state = service.schedule(row['id'], now)
        except (OSError, ValueError, KeyError):
            continue
        items.append(_guide_item(row, state, now))
    return items


def playout(identity, now):
    while True:
        state = service.schedule(identity, now)
        yield from segments_at(state, now)
        now = state['cursor']


def playlist_lines(base):
    lines = []
    for item in guide_items():
        name = item['name'].replace('\n', ' ').replace('\r', ' ')
        logo = f' tvg-logo="{base.rstrip("/")}{item["logo"]}"' if item.get('logo') else ''
        lines.append(
            f'#EXTINF:-1 tvg-id="{item["tvg_id"]}" tvg-chno="{item["number"]}"'
            f'{logo} group-title="Custom Channels",{name}'
        )
        identity = item['tvg_id'].removeprefix('custom-')
        lines.append(f'{base}/stream/custom/{identity}.ts')
    return lines


def _xmltv_time(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(timezone.utc).strftime('%Y%m%d%H%M%S +0000')


def _append_programme(root, channel_id, entry):
    programme_element = ET.SubElement(
        root, 'programme',
        channel=channel_id,
        start=_xmltv_time(entry['start']),
        stop=_xmltv_time(entry['stop']),
    )
    ET.SubElement(programme_element, 'title').text = entry['title']
    ET.SubElement(programme_element, 'desc').text = entry.get('subtitle') or 'Custom Plex channel'
    # XMLTV counts both seasons and episodes from zero.
    number = ET.SubElement(programme_element, 'episode-num', system='xmltv_ns')
    number.text = f"{entry['season'] - 1}.{entry['episode'] - 1}."


def merge_epg(root, items=None):
    """Replace custom channels in the response, leaving the published XMLTV file intact."""
    if items is None:
        items = guide_items()
    identities = {item['tvg_id'] for item in items}
    for element in list(root):
        if element.tag == 'channel' and element.get('id') in identities:
            root.remove(element)
        elif element.tag == 'programme' and element.get('channel') in identities:
            root.remove(element)

    # XMLTV requires all channel definitions to precede the first programme.
    position = next((i for i, element in enumerate(root) if element.tag == 'programme'), len(root))
    for item in items:
        channel = ET.Element('channel', id=item['tvg_id'])
        ET.SubElement(channel, 'display-name').text = item['name']
        if item.get('logo'):
            origin = request.url_root.rstrip('/') if has_request_context() else ''
            ET.SubElement(channel, 'icon', src=origin + item['logo'])
        root.insert(position, channel)
        position += 1

        if item['now']:
            _append_programme(root, item['tvg_id'], item['now'])
        for entry in item['upcoming']:
            _append_programme(root, item['tvg_id'], entry)
    return root


def _no_store_json(payload):
    response = jsonify(payload)
    response.headers['Cache-Control'] = 'no-store'
    return response


def register_custom_channel_routes(app):
    def plex_action(action):
        if not request.is_json:
            return json_error('Send a JSON request.', 415)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return json_error('Send a JSON object.', 400)
        try:
            result = action(data)
        except plex_auth.PlexAuthError as exc:
            return json_error(exc, 400)
        except OSError:
            return json_error('Could not save the Plex connection. Try again.', 503)
        return _no_store_json(result)

    @app.post('/api/custom-channels/plex/sign-in')
    def plex_sign_in():
        return plex_action(lambda data: plex_auth.start_sign_in())

    @app.post('/api/custom-channels/plex/sign-in/status')
    def plex_sign_in_status():
        return plex_action(lambda data: plex_auth.check_sign_in(data.get('flow_id', '')))

    @app.post('/api/custom-channels/plex/sign-in/cancel')
    def plex_sign_in_cancel():
        def cancel(data):
            plex_auth.cancel_sign_in(data.get('flow_id', ''))
            return {'ok': True}

        return plex_action(cancel)

    @app.post('/api/custom-channels/plex/servers')
    def plex_servers():
        return plex_action(lambda data: {
            'servers': plex_auth.account_servers(),
            'account': plex_auth.public_account(),
        })

    @app.post('/api/custom-channels/plex/connect')
    def plex_connect():
        def connect(data):
            plex_auth.connect_server(data.get('server_id', ''))
            return service.payload()

        return plex_action(connect)

    @app.get('/api/custom-channels/folders')
    def custom_folders():
        try:
            result = service.browse_folders(request.args.get('path', ''))
        except (ValueError, OSError) as exc:
            return json_error(exc, 400)
        return jsonify(result)

    @app.get('/api/custom-channels')
    def custom_payload():
        return _no_store_json(service.payload())

    @app.get('/api/custom-channels/shows/<identity>')
    def custom_show(identity):
        shows = service.read('catalog.json', {}).get('shows', [])
        show = next((item for item in shows if item['id'] == identity), None)
        if not show:
            return json_error('Show not found', 404)
        return jsonify(service.summary(show, detailed=True))

    @app.patch('/api/custom-channels/settings')
    def custom_settings():
        try:
            service.save_settings(request.get_json(silent=True) or {})
        except (ValueError, TypeError) as exc:
            return json_error(exc, 400)
        return jsonify(service.payload())

    @app.post('/api/custom-channels/discover')
    def custom_discover():
        try:
            service.start_discovery()
        except ValueError as exc:
            return json_error(exc, 400)
        return jsonify(job=dict(service.JOB)), 202

    @app.post('/api/custom-channels/commercial-imports')
    def custom_commercial_import_start():
        data = request.get_json(silent=True) or {}
        try:
            row = service.start_commercial_import(data.get('name', ''), data.get('size'))
        except (ValueError, OSError) as exc:
            return json_error(exc, 400)
        return jsonify(import_=row), 201

    @app.put('/api/custom-channels/commercial-imports/<identity>')
    def custom_commercial_import_chunk(identity):
        try:
            offset = int(request.headers.get('Upload-Offset', ''))
            row = service.append_commercial_import(identity, offset, request.stream)
            if row['status'] == 'ready':
                service.start_commercial_processing(identity)
        except (ValueError, OSError) as exc:
            return json_error(exc, 400)
        current = next((item for item in service.commercial_imports() if item['id'] == identity), row)
        return jsonify(import_=current)

    @app.post('/api/custom-channels/servers')
    def custom_server():
        data = request.get_json(silent=True) or {}
        try:
            service.connect_server(str(data.get('url', '')).strip(), str(data.get('token', '')).strip())
        except ValueError as exc:
            return json_error(exc, 400)
        return jsonify(service.payload())

    @app.post('/api/custom-channels/servers/discover')
    def custom_server_discovery():
        try:
            found = service.find_servers()
        except ValueError as exc:
            return json_error(exc, 409)
        except OSError:
            return json_error('Plex discovery could not finish. Try again or enter a server address.', 503)
        return _no_store_json(dict(**service.payload(), discovery_count=len(found)))

    @app.post('/api/custom-channels')
    def custom_create():
        try:
            row = service.create_channel(request.get_json(silent=True) or {})
        except (ValueError, TypeError) as exc:
            return json_error(exc, 400)
        return jsonify(channel=row), 201

    @app.post('/api/custom-channels/bulk')
    def custom_create_bulk():
        try:
            result = service.create_channels(request.get_json(silent=True) or {})
        except (ValueError, TypeError) as exc:
            return json_error(exc, 400)
        return jsonify(result), 201

    @app.delete('/api/custom-channels/bulk')
    def custom_delete_bulk():
        try:
            result = service.delete_channels(request.get_json(silent=True) or {})
        except (ValueError, TypeError) as exc:
            return json_error(exc, 400)
        return jsonify(result)

    @app.patch('/api/custom-channels/<identity>')
    def custom_change(identity):
        try:
            service.update_channel(identity, request.get_json(silent=True) or {})
        except (ValueError, TypeError) as exc:
            return json_error(exc, 400)
        return jsonify(service.payload())

    @app.delete('/api/custom-channels/<identity>')
    def custom_delete(identity):
        try:
            service.delete_channel(identity)
        except ValueError as exc:
            return json_error(exc, 404)
        return jsonify(service.payload())

    @app.get('/guide/play/custom/<identity>')
    def custom_play(identity):
        try:
            target = local_url(identity)
        except ValueError:
            return Response('Channel unavailable', status=404)
        return browser.response_for(target, remux_only=True)

    @app.route('/stream/custom/<identity>.ts', methods=['GET', 'HEAD'])
    def custom_stream(identity):
        try:
            row = service.channel(identity)
            service.schedule(identity)
            servers = service.read('servers.json', [])
            server = next((item for item in servers if item['id'] == row.get('server_id')), None)
            if row.get('kind') != 'category' and not server:
                raise ValueError('Plex server unavailable')
        except (ValueError, StopIteration, OSError):
            return Response('Channel unavailable', status=404)
        if request.method == 'HEAD':
            return Response(content_type='video/mp2t')

        now = time.time()
        config = {
            'wall_clock_anchor': now,
            'servers': {
                item['id']: {'server': item['url'], 'token': item['token']}
                for item in servers
            },
        }
        if server:
            config.update(server=server['url'], token=server['token'])
        stream = stream_plan(
            playout(identity, now),
            config,
            request.environ.get('waitress.client_disconnected'),
            channel=row['number'],
        )
        return Response(
            stream_with_context(stream),
            content_type='video/mp2t',
            direct_passthrough=True,
            headers={'Cache-Control': 'no-store'},
        )

    @app.get('/playlist/custom-channels.m3u')
    def custom_playlist():
        base = request.url_root.rstrip('/')
        lines = [f'#EXTM3U url-tvg="{base}/epg/epg.xml"', *playlist_lines(base)]
        return Response(
            '\n'.join(lines) + '\n',
            mimetype='audio/x-mpegurl',
            headers={'Cache-Control': 'no-store'},
        )

    @app.get('/epg/custom-channels.xml')
    def custom_epg():
        root = merge_epg(ET.Element('tv'))
        xml = ET.tostring(root, encoding='utf-8', xml_declaration=True)
        return Response(xml, mimetype='application/xml')
