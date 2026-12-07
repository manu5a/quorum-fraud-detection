from flask import current_app, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address


def _default_limit():
    return current_app.config["RATE_LIMIT_DEFAULT"]


limiter = Limiter(get_remote_address, default_limits=[_default_limit], storage_uri="memory://")


@limiter.request_filter
def _skip_static_files():
    # Pages load a handful of small files; counting them would eat the allowance.
    return request.endpoint == "static"
