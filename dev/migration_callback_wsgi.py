"""Native callback-only WSGI boundary. No workers, schedulers or migrations."""
import os
import re

CALLBACK = re.compile(r'/api/(events|stats|queue|limits|testlogs)/[A-Za-z0-9_-]{1,128}\Z')
LINK = re.compile(r'/api/links/[A-Za-z0-9_-]{1,128}\Z')


def callback_only_application(native):
    def application(environ, start_response):
        path, method = environ.get('PATH_INFO', ''), environ.get('REQUEST_METHOD', '')
        allowed = (method == 'POST' and CALLBACK.fullmatch(path)) or (method == 'GET' and LINK.fullmatch(path))
        if not allowed:
            start_response('503 Service Unavailable', [('Content-Type', 'text/plain'), ('Content-Length', '0')])
            return []
        if method == 'POST':
            try: length = int(environ.get('CONTENT_LENGTH') or '0')
            except ValueError: length = -1
            if not 0 <= length <= 2 * 1024 * 1024:
                start_response('413 Payload Too Large', [('Content-Length', '0')]); return []
        return native(environ, start_response)
    return application


def create_application():
    # Import configuration exactly once, then override ONLY local transport/file
    # locations. Preserved customer settings never get rewritten on disk.
    import psycopg2.extensions
    import api.shared.config
    params = psycopg2.extensions.parse_dsn(os.environ['postgres_conn'])
    params = {key: params[key] for key in ('user', 'password', 'dbname', 'sslmode') if key in params}
    params.update(host='database', port=5432)
    os.environ['postgres_conn'] = psycopg2.extensions.make_dsn(**params)
    os.environ.update(redis_host='cache', redis_port='6379', queue_host='cache', queue_proto='redis')
    for name, folder in [('s3_databucket', 'data'), ('s3_imagebucket', 'images'),
                         ('s3_transferbucket', 'transfer'), ('s3_blockbucket', 'blocks')]:
        os.environ[name] = '/buckets/' + folder
    # Never enable synchronous Celery execution or start a consumer in this API.
    os.environ.pop('SYNC_TASKS', None)
    os.environ.pop('celery_worker', None)
    from api.app import application
    return callback_only_application(application)
