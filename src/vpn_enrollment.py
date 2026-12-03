"""Hand temporary Settings uploads to Gluetun without access to its saved keys."""
from __future__ import annotations

from contextlib import closing
import hashlib
import http.client
import json
import logging
import os
from pathlib import Path
import threading
import time

import vpn_config
import vpn_gateway
import vpn_runtime
import vpn_testing


HANDOFF = Path('/picker-vpn')
LOG = logging.getLogger(__name__)


def available() -> bool:
    try:
        return time.time() - (HANDOFF / 'ready').stat().st_mtime < 20
    except OSError:
        return False


def _read(name: str) -> str:
    try:
        return (HANDOFF / name).read_text(encoding='ascii').strip()
    except FileNotFoundError:
        return ''


def _publish(name: str, body: bytes):
    target = HANDOFF / name
    temp = HANDOFF / ('.' + name + '.upload')
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as handle:
        handle.write(body)
    temp.replace(target)


def _current_upload(db_path, job):
    current = vpn_config._read(db_path)
    if current.get('profile_id') != job['profile_id']:
        raise ValueError('The uploaded profile changed. Test the current profile again.')
    return vpn_config.profile_for_test(db_path, job['profile_id'])


def _test(db_path, gateway, job):
    staged = False
    try:
        configuration = _current_upload(db_path, job).encode('ascii')
        digest = hashlib.sha256(configuration).hexdigest()
        vpn_testing.update(db_path, job['id'], 'running', 'Checking normal internet access')
        direct = gateway.probe_egress(gateway.direct)
        with gateway.lock:
            if gateway.requested:
                raise ValueError('Turn VPN routing off before replacing its profile.')
            gateway.set_profile_available(False)
        _publish('candidate.conf', configuration)
        staged = True
        vpn_testing.update(db_path, job['id'], 'running', 'Waiting for Gluetun and verifying VPN egress')
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            _current_upload(db_path, job)
            if _read('running') == digest:
                try:
                    if gateway.probe_egress(gateway.protected) != direct:
                        break
                except (OSError, ValueError, http.client.HTTPException):
                    pass
            time.sleep(2)
        else:
            raise ValueError('Gluetun did not pass the VPN connection and egress checks.')

        # Serialize final promotion against a replacement or deletion in Settings.
        with vpn_config._LOCK:
            _current_upload(db_path, job)
            _publish('commit', digest.encode('ascii'))
            deadline = time.monotonic() + 12
            while _read('saved') != digest:
                if time.monotonic() >= deadline:
                    raise ValueError('Gluetun did not confirm the saved profile.')
                time.sleep(0.25)
            _save(db_path, job)
    except Exception as error:
        message = str(error) if isinstance(error, ValueError) else 'The profile could not be tested or saved.'
        vpn_testing.update(db_path, job['id'], 'failed', message, {'passed': False, 'error': message})
    finally:
        if staged:
            (HANDOFF / 'commit').unlink(missing_ok=True)
            (HANDOFF / 'candidate.conf').unlink(missing_ok=True)


def _save(db_path, job):
    # Save the Settings metadata and result together. Secret bytes have already
    # moved from memory into the volume owned exclusively by Gluetun.
    with closing(vpn_testing._db(db_path)) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()
        current = json.loads(row[0]) if row else {}
        now = time.time()
        current.update(
            profile_saved=True, gateway_profile_saved=True, saved_profile_id=job['profile_id'],
            saved_provider=job['provider'], saved_lan_subnets=job['lan_subnets'],
            gateway_activation_pending=vpn_runtime.feature_enabled(current), updated_at=now,
        )
        db.execute('INSERT INTO vpn_activation VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                   (json.dumps(current),))
        result = {'passed': True, 'configuration_saved': True,
                  'checks': {'tunnel_healthy': True, 'egress_changed': True, 'dns_resolved': True}}
        db.execute('UPDATE vpn_connection_tests SET status=?,stage=?,updated_at=?,results_json=? WHERE id=?',
                   ('passed', 'VPN tests passed; configuration saved', now, json.dumps(result), job['id']))
        db.commit()


def _activate_when_idle(db_path, gateway):
    if not gateway.status()['gateway_healthy']:
        return
    state = vpn_runtime.read(db_path)
    if not state.get('gateway_activation_pending'):
        return
    import dvr

    with gateway.lock, closing(vpn_runtime._db(db_path)) as db:
        if gateway.connections or dvr.active_recording_count():
            return
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT payload FROM vpn_activation WHERE id=1').fetchone()
        state = json.loads(row[0]) if row else {}
        if state.get('gateway_activation_pending') and vpn_runtime.feature_enabled(state) and gateway.healthy:
            state.update(desired_on=True, control_status='applied', gateway_activation_pending=False, updated_at=time.time())
            vpn_runtime._commit_control(db, state, gateway)


def start(db_path, gateway):
    def worker():
        while not gateway.closed.is_set():
            try:
                saved = _read('saved')
                ready = bool(saved) and available() and _read('running') == saved
                gateway.set_profile_available(ready)
                if available() and (job := vpn_testing.claim(db_path)):
                    _test(db_path, gateway, job)
                _activate_when_idle(db_path, gateway)
            except Exception as error:
                LOG.warning('VPN profile worker will retry (%s)', type(error).__name__)
            gateway.closed.wait(2)

    with closing(vpn_testing._db(db_path)) as db:
        db.execute("UPDATE vpn_connection_tests SET status='failed',stage='Profile test interrupted by restart' WHERE status='running'")
        db.commit()
    for name in ('commit', 'candidate.conf'):
        (HANDOFF / name).unlink(missing_ok=True)
    threading.Thread(target=worker, name='vpn-profile-enrollment', daemon=True).start()


def initialize(db_path):
    saved = vpn_runtime.read(db_path)
    has_vpn_intent = bool(saved.get('desired_on', saved.get('requested') or vpn_runtime.required()))
    gateway = vpn_gateway.start(has_vpn_intent)
    if gateway:
        start(db_path, gateway)
