from django.contrib import admin
from django.conf.urls.i18n import i18n_patterns
from django.urls import path, include
from django.conf.urls.static import static
from django.conf import settings
from .health import health_check
from .seo import robots, sitemap

admin.site.site_header = 'Portfolio Dashboard'
admin.site.index_title = 'Portfolio Administration'

urlpatterns = [
    path('robots.txt', robots, name='robots'),
    path('sitemap.xml', sitemap, name='sitemap'),
    path('healthz/', health_check, name='health-check'),
    path('admin/', admin.site.urls),
    path('summernote/', include('django_summernote.urls')),
]

urlpatterns += i18n_patterns(
    path('', include('portfolio.urls')),
    path('c/', include('content.urls')),
    path('m/', include('marketing.urls')),
    prefix_default_language=False,
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATICFILES_DIRS[0])
