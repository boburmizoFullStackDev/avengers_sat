"""Static files while developing (DEBUG=True): the time of the last change is part of the address.

`runserver` sends no caching rules, so a browser may keep an old script and run it on a new page. In production
ManifestStaticFilesStorage does the same job with a hash (see settings.STORAGES).
"""
import os

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class DevStaticFilesStorage(StaticFilesStorage):
    def url(self, name):
        url = super().url(name)
        path = finders.find(name) if name and not name.endswith('/') else None
        return f'{url}?v={int(os.path.getmtime(path))}' if path else url
