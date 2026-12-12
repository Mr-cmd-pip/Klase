"""Django file storage backed by Vercel Blob (public store), used when BLOB_READ_WRITE_TOKEN is set."""
import mimetypes
import os
import uuid

import requests
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

API = "https://blob.vercel-storage.com"


@deconstructible
class VercelBlobStorage(Storage):
    def __init__(self):
        self.token = os.environ["BLOB_READ_WRITE_TOKEN"]
        # Token format: vercel_blob_rw_<storeId>_<secret>; public URLs live on <storeId>.public.
        store_id = self.token.split("_")[3].lower()
        self.base_url = f"https://{store_id}.public.blob.vercel-storage.com"

    def _headers(self, **extra):
        return {"authorization": f"Bearer {self.token}", "x-api-version": "7", **extra}

    def _save(self, name, content):
        content.seek(0)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        r = requests.put(
            f"{API}/{name}",
            data=content.read(),
            headers=self._headers(**{"x-content-type": ctype, "x-add-random-suffix": "0", "x-allow-overwrite": "1"}),
            timeout=30,
        )
        r.raise_for_status()
        return name

    def get_available_name(self, name, max_length=None):
        # Keep Django's unique-suffix behaviour so uploads never overwrite each other.
        root, ext = os.path.splitext(name)
        return f"{root}_{uuid.uuid4().hex[:8]}{ext}" if self.exists(name) else name

    def exists(self, name):
        return requests.head(self.url(name), timeout=10).status_code == 200

    def url(self, name):
        return f"{self.base_url}/{name}"

    def delete(self, name):
        requests.post(f"{API}/delete", json={"urls": [self.url(name)]}, headers=self._headers(), timeout=15)

    def _open(self, name, mode="rb"):
        r = requests.get(self.url(name), timeout=30)
        r.raise_for_status()
        return ContentFile(r.content, name=name)

    def size(self, name):
        return int(requests.head(self.url(name), timeout=10).headers.get("content-length", 0))
