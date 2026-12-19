"""Non-secret startup VPN handoff state and live tunnel health."""

from contextlib import closing, nullcontext
import json, os, time, uuid, urllib.request
from database import connect
from pathlib import Path
import vpn_gateway


def _db(path):
    c = connect(path)
    c.execute(
        'CREATE TABLE IF NOT EXISTS vpn_activation('
        'id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)'
    )
    c.commit()
    return c


def read(path):
    with closing(_db(path)) as c:
        row = c.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()

    # A settings-only opt-in can exist before a configuration is applied.
    # Keep the same defaults for that saved state as for a new installation.
    defaults = {'requested': False, 'status': 'not_applied'}
    return {**defaults, **json.loads(row[0])} if row else defaults


def write(path, **fields):
    with closing(_db(path)) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()
        data = json.loads(row[0]) if row else {}
        data.update(fields)
        data['updated_at'] = time.time()
        c.execute(
            'INSERT INTO vpn_activation VALUES(1,?) '
            'ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
            (json.dumps(data),),
        )
        c.commit()
    return data


def queue(path, data_dir, profile_id, phase='build'):
    import vpn_testing

    state = vpn_testing.latest(path, data_dir)
    test = state.get('test')
    if (
        not test
        or test['status'] != 'passed'
        or test['profile_changed']
        or test['profile_id'] != profile_id
    ):
        raise ValueError('Upload and pass the VPN tests again before building.')

    import vpn_config

    profile = vpn_config.status(path, data_dir)
    current = read(path)
    if current.get('status') in ('pending', 'applying'):
        return current

    return write(
        path,
        id=uuid.uuid4().hex,
        requested=True,
        feature_enabled=True,
        desired_on=True,
        status='pending',
        phase=phase,
        profile_id=profile_id,
        provider=profile['provider'],
        lan_subnets=profile['lan_subnets'],
        error='',
    )


def claim(path):
    with closing(_db(path)) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()
        data = json.loads(row[0]) if row else {}
        if data.get('status') != 'pending':
            return None

        data.update(status='applying', updated_at=time.time())
        c.execute('UPDATE vpn_activation SET payload=? WHERE id=1', (json.dumps(data),))
        c.commit()
        return data


def required():
    gateway = vpn_gateway.instance()
    return gateway.requested if gateway else os.environ.get('M3U_VPN_REQUIRED', '').lower() == 'true'


def healthy():
    if not required():
        return False
    gateway = vpn_gateway.instance()
    if gateway:
        return gateway.status()['gateway_healthy']

    try:
        # The health HTTP response can lag a stopped tunnel. Check its shared interface first.
        flags = int(Path('/sys/class/net/tun0/flags').read_text().strip(), 16)
        if not flags & 1:
            return False

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open('http://127.0.0.1:9990/', timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def status(path):
    data = read(path)
    data.pop('profile_id', None)
    data['app_vpn_active'] = healthy()
    data['memory_only'] = not bool(data.get('persistent') or data.get('profile_saved'))
    data['desired_on'] = bool(data.get('desired_on', data.get('requested') or required()))
    data['network_protected'] = required()
    data['configured'] = bool(data.get('persistent') or data.get('profile_saved'))
    data['enabled'] = feature_enabled(data)
    data['control_available'] = (
        data['configured'] and time.time() - data.get('control_heartbeat', 0) < 20
    )

    gateway = vpn_gateway.instance()
    if gateway:
        from vpn_enrollment import available

        data.update(
            gateway.status(),
            control_available=bool(gateway.profile_available or gateway.requested),
            configured=gateway.profile_available,
            mode='gateway',
            control_status='applied',
            control_error='',
            profile_service_ready=available(),
        )
        data['status'] = (
            'active' if data['app_vpn_active']
            else 'disconnected' if data['desired_on']
            else 'off'
        )
        data['vpn_public_ip'] = data['gateway_egress'] if data['app_vpn_active'] else None
        return data

    # Host mode reports installation and power changes through separate queues.
    if data.get('status') in ('pending', 'applying'):
        data['control_status'] = data['status']
        data['status'] = 'switching'
    elif data.get('control_status') in ('pending', 'applying'):
        data['status'] = 'switching'
    elif required():
        data['status'] = (
            'active' if data['desired_on'] and data['app_vpn_active']
            else 'disconnected' if data['desired_on']
            else 'switching'
        )
    elif data['configured']:
        data['status'] = 'disconnected' if data['desired_on'] else 'off'
    return data


def feature_enabled(data):
    # Existing applied installations opted into VPN before this separate setting existed.
    return bool(
        data.get('feature_enabled', data.get('persistent') or data.get('requested') or required())
    )


def _commit_control(connection, data, gateway):
    # Close direct connections before committing an On request. Off can open
    # the direct path only after the user's choice has been persisted.
    previous = gateway.requested if gateway else False
    requested = bool(data.get('desired_on'))
    if gateway and requested:
        gateway.select(True)
    try:
        connection.execute(
            'INSERT INTO vpn_activation VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
            (json.dumps(data),),
        )
        connection.commit()
    except Exception:
        if gateway:
            gateway.select(previous)
        raise
    if gateway:
        gateway.select(requested)


def set_enabled(path, enabled, allow_interrupt=False):
    if type(enabled) is not bool:
        raise ValueError('Choose whether to use a VPN.')
    if type(allow_interrupt) is not bool:
        raise ValueError('Confirm whether playback may be interrupted.')

    gateway = vpn_gateway.instance()
    with (gateway.lock if gateway else nullcontext()), closing(_db(path)) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()
        data = json.loads(row[0]) if row else {}
        previous = feature_enabled(data)
        if not gateway and data.get('control_status') in ('pending', 'applying'):
            raise ValueError('Wait for the current connection change to finish.')

        configured = (
            gateway.profile_available
            if gateway
            else bool(data.get('persistent') or data.get('profile_saved'))
        )
        switching = configured and (
            (enabled and not previous and not required()) or (not enabled and required())
        )
        if switching and not gateway and time.time() - data.get('control_heartbeat', 0) >= 20:
            raise ValueError('VPN connection manager is unavailable. The setting has not changed.')

        data.update(feature_enabled=enabled, updated_at=time.time())
        if not enabled or (enabled and not previous and configured):
            data['desired_on'] = enabled
        if switching:
            data.update(
                control_id=uuid.uuid4().hex,
                control_status='pending',
                control_error='',
                allow_interrupt=allow_interrupt,
            )
        elif not enabled:
            data.update(control_status='applied', control_error='')

        if gateway:
            data.update(control_status='applied', control_error='', allow_interrupt=False)
            if not enabled:
                data['gateway_activation_pending'] = False
        _commit_control(c, data, gateway)
    return status(path)


def protection_missing(path, wizard_requested=False):
    data = read(path)
    wanted = data.get('desired_on', data.get('requested') or wizard_requested or required())
    return (bool(wanted) and not required()) or (required() and not healthy())


def request_control(path, enabled, allow_interrupt=False):
    if type(enabled) is not bool:
        raise ValueError('Choose VPN on or off.')
    if type(allow_interrupt) is not bool:
        raise ValueError('Confirm whether playback may be interrupted.')

    gateway = vpn_gateway.instance()
    with (gateway.lock if gateway else nullcontext()), closing(_db(path)) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()
        data = json.loads(row[0]) if row else {}

        if not gateway and not (data.get('persistent') or data.get('profile_saved')):
            raise ValueError('Pass the VPN test and save a configuration before using the power button.')
        if gateway and enabled and not gateway.profile_available:
            raise ValueError('Add and verify a WireGuard profile in Settings first.')
        if not feature_enabled(data):
            raise ValueError('Enable Use a VPN in Settings before using the power button.')
        if not gateway and time.time() - data.get('control_heartbeat', 0) >= 20:
            raise ValueError('VPN connection manager is unavailable. Try again when it is running.')
        if not gateway and data.get('control_status') in ('pending', 'applying'):
            raise ValueError('The connection is already switching.')

        data.update(
            desired_on=enabled,
            control_id=uuid.uuid4().hex,
            control_status='pending',
            control_error='',
            allow_interrupt=allow_interrupt,
            updated_at=time.time(),
        )
        if gateway:
            data.update(
                control_status='applied',
                allow_interrupt=False,
                gateway_activation_pending=False,
            )
        _commit_control(c, data, gateway)
    return status(path)


def claim_control(path):
    with closing(_db(path)) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()
        data = json.loads(row[0]) if row else {}
        if data.get('control_status') != 'pending':
            return None

        data.update(control_status='applying', updated_at=time.time())
        c.execute('UPDATE vpn_activation SET payload=? WHERE id=1', (json.dumps(data),))
        c.commit()
        return data
