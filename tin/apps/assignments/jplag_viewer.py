import json
import mimetypes
import re
from pathlib import Path
from zipfile import ZipFile

from django.conf import settings
from django.http import Http404, HttpResponse


def viewer_asset(path, base_url):
    if path == "favicon.ico" or path.startswith("assets/"):
        entry = path
    elif path in ("", "overview", "info") or path.startswith(
        ("comparison/", "cluster/", "error/", "old/")
    ):
        entry = "index.html"
    else:
        raise Http404

    if not Path(settings.JPLAG_JAR_PATH).is_file():
        raise Http404("JPlag viewer is unavailable")
    asset_name = f"report-viewer/{entry}"
    with ZipFile(settings.JPLAG_JAR_PATH) as jar:
        if asset_name not in jar.namelist():
            raise Http404
        content = jar.read(asset_name)

    if entry == "index.html":
        content = content.decode("utf-8").replace("<head>", f'<head><base href="{base_url}">')
        content = content.replace('href="/favicon.ico"', f'href="{base_url}favicon.ico"')
        content = content.replace('"/assets/', f'"{base_url}assets/')
    elif entry.endswith(".js"):
        content = content.decode("utf-8")
        content, count = re.subn(
            r'(history:[\w$]+)\("/"\)(?=,routes:\[\{path:"/",name:"FileUploadView")',
            lambda match: f"{match.group(1)}({json.dumps(base_url)})",
            content,
        )
        if count != 1:
            raise Http404("Unsupported JPlag viewer version")
        content = content.replace('"/assets/', f'"{base_url}assets/')
        content = content.replace(
            "fetch(`${window.location.origin}/${e}`)",
            'fetch(new URL(e.replace(/^\\/+/, ""), document.baseURI))',
        )
    return HttpResponse(
        content, content_type=mimetypes.guess_type(entry)[0] or "application/octet-stream"
    )
