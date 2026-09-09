"""SSL 补丁：修复 Windows 证书存储导致 aiohttp/dashscope 导入崩溃"""
import ssl as _ssl
import os as _os

try:
    import certifi as _certifi
    _os.environ.setdefault('SSL_CERT_FILE', _certifi.where())
    _os.environ.setdefault('REQUESTS_CA_BUNDLE', _certifi.where())
except ImportError:
    pass

_orig_load = _ssl.SSLContext.load_default_certs
def _noop_load(self, purpose=_ssl.Purpose.SERVER_AUTH):
    pass
_ssl.SSLContext.load_default_certs = _noop_load

_orig_create = _ssl.create_default_context
def _safe_create(*a, **kw):
    ctx = _ssl.SSLContext(_ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    ctx.load_default_certs = lambda *a, **kw: None
    return ctx
_ssl.create_default_context = _safe_create
