from django.middleware.locale import LocaleMiddleware
from django.utils import translation


class SiteLocaleMiddleware(LocaleMiddleware):
    """Public URL controls language; operational/admin endpoints stay English."""

    def process_request(self, request):
        super().process_request(request)
        if request.path_info.startswith(('/admin/', '/summernote/')) or request.path_info in ('/admin', '/summernote', '/healthz/'):
            translation.activate('en')
            request.LANGUAGE_CODE = 'en'


class SearchIndexingMiddleware:
    """Explicitly noindex local previews and non-public dynamic endpoints."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings
        from .seo import PUBLIC_ROUTES
        response = self.get_response(request)
        route = getattr(request.resolver_match, "url_name", None)
        if (not settings.SEO_INDEXABLE or
                (route not in PUBLIC_ROUTES and route not in ("sitemap", "robots")) or
                response.status_code >= 400):
            response.headers["X-Robots-Tag"] = "noindex"
        return response
