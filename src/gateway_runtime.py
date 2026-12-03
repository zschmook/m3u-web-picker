"""Production WSGI entry point that starts egress before background provider work."""
import os

import vpn_gateway

if not vpn_gateway.enabled():
    raise RuntimeError('The VPN gateway must be enabled for this entry point.')

_scheduler = os.environ.get('M3U_DISABLE_SCHEDULER')
os.environ['M3U_DISABLE_SCHEDULER'] = 'true'
import core
import vpn_enrollment

vpn_enrollment.initialize(core.DB_PATH)
if _scheduler is None:
    os.environ.pop('M3U_DISABLE_SCHEDULER', None)
else:
    os.environ['M3U_DISABLE_SCHEDULER'] = _scheduler

from app import app as application

core.start_scheduler_once()
