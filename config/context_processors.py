from pathlib import Path

from django.conf import settings
from django.urls import translate_url
from django.utils.translation import get_language


def language_links(request):
    """Switch to the same route and slug; preserve query parameters."""
    query = request.GET.urlencode()
    names = {'fr': 'Français', 'en': 'English', 'fa': 'فارسی'}
    links = []
    supported = dict(settings.LANGUAGES)
    for code in ('fr', 'en', 'fa'):
        if code not in supported:
            continue
        url = translate_url(request.path, code)
        if query:
            url += '?' + query
        links.append({'code': code, 'name': names[code], 'url': url})
    return {'language_links': links}


def persian_fonts(request):
    """Only reference licensed, self-hosted files actually in the media volume."""
    if get_language() != 'fa':
        return {}
    directory = Path(settings.MEDIA_ROOT) / 'fonts' / 'iransans'
    faces = []

    def add_face(basename, weight):
        for extension in ('woff2', 'woff'):
            filename = f'{basename}.{extension}'
            if (directory / filename).is_file():
                faces.append({
                    'url': settings.MEDIA_URL.rstrip('/') + '/fonts/iransans/' + filename,
                    'weight': weight,
                    'format': extension,
                })
                return True
        return False

    if not add_face('IRANSans-Variable', '100 900'):
        if add_face('IRANSans-Regular', '400'):
            add_face('IRANSans-Bold', '700')
    return {'persian_font_faces': faces}
