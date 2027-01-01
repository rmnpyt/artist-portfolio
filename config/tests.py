from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from content.models import ArtistProfile, Post
from portfolio.models import ArtWork, ArtWorkSeries


@override_settings(
    TURNSTILE_SECRET_KEY='',
    TURNSTILE_SITE_KEY='',
    MAILCHIMP_ENABLED=False,
)
class PublicLanguageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.series = ArtWorkSeries.objects.create(title='Portrait', slug='portrait')
        cls.artwork = ArtWork.objects.create(
            title='Original artwork', slug='original-artwork',
            image='artworks/sample.jpg', description='Existing content',
            is_featured=True,
        )
        cls.artwork.series.add(cls.series)
        ArtistProfile.objects.create(full_name='Azam', short_bio='Original biography')
        Post.objects.create(title='Example event', slug='example-event', body='Original event')
        Post.objects.create(
            title='Example news', slug='example-news', body='Original news',
            post_type=Post.PostType.NEWS,
        )

    def test_default_french_regardless_of_language_header_or_cookie(self):
        self.client.cookies['django_language'] = 'fa'
        response = self.client.get('/', HTTP_ACCEPT_LANGUAGE='en')
        self.assertContains(response, '<html lang="fr" dir="ltr">')
        self.assertContains(response, 'Accueil')
        self.assertEqual(response.headers['Content-Language'], 'fr')

    def test_every_public_route_renders_in_three_languages(self):
        for prefix, lang, direction, nav in [
            ('', 'fr', 'ltr', 'Accueil'),
            ('/en', 'en', 'ltr', 'Home'),
            ('/fa', 'fa', 'rtl', 'خانه'),
        ]:
            for path in ('/', '/gallery/', '/artwork/original-artwork/', '/c/about/',
                         '/c/events/', '/c/events/example-event/', '/c/blog/',
                         '/c/blog/example-news/', '/m/contact/'):
                with self.subTest(path=prefix + path):
                    response = self.client.get(prefix + path)
                    self.assertContains(response, f'<html lang="{lang}" dir="{direction}">')
                    self.assertContains(response, nav)
                    self.assertEqual(response.headers['Content-Language'], lang)

    def test_switcher_retains_detail_slug_and_query(self):
        response = self.client.get('/fa/artwork/original-artwork/?ref=gallery')
        self.assertContains(response, 'href="/artwork/original-artwork/?ref=gallery"')
        self.assertContains(response, 'href="/en/artwork/original-artwork/?ref=gallery"')
        self.assertContains(response, 'href="/fa/artwork/original-artwork/?ref=gallery"')
        self.assertContains(response, 'Original artwork')  # original data unchanged
        self.assertContains(response, 'موجود')

    def test_gallery_preserves_series_and_initial_selection(self):
        response = self.client.get('/fa/gallery/')
        self.assertContains(response, 'class="filter-btn active"')
        self.assertContains(response, 'data-filter="portrait"')
        self.assertContains(response, 'const firstFilter')

    def test_admin_english_despite_public_language_preference(self):
        self.client.cookies['django_language'] = 'fa'
        response = self.client.get('/admin/login/', HTTP_ACCEPT_LANGUAGE='fa')
        self.assertContains(response, 'Log in')
        self.assertContains(response, '<html lang="en" dir="ltr">')
        self.assertEqual(response.headers['Content-Language'], 'en')

    def test_health_url_unchanged(self):
        response = self.client.get('/healthz/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_reverse_uses_current_public_language(self):
        for code, url in [('fr', '/gallery/'), ('en', '/en/gallery/'), ('fa', '/fa/gallery/')]:
            with translation.override(code):
                self.assertEqual(reverse('gallery'), url)
                self.assertEqual(reverse('admin:index'), '/admin/')

    def test_newsletter_validation_retains_language(self):
        response = self.client.post('/fa/m/newsletter/subscribe', {'email': ''}, follow=True)
        self.assertRedirects(response, '/fa/')
        self.assertContains(response, 'لطفاً آدرس ایمیل خود را وارد کنید.')

    def test_newsletter_refuses_external_redirect(self):
        response = self.client.post('/en/m/newsletter/subscribe', {'email': ''},
                                    HTTP_REFERER='https://example.invalid/')
        self.assertRedirects(response, '/en/')

    def test_navbar_language_switcher_uses_ordered_segments_and_current_symbol(self):
        for path, code, symbol in [
            ('/', 'fr', 'language-fr.svg'),
            ('/en/', 'en', 'language-en.svg'),
            ('/fa/', 'fa', 'language-fa.webp'),
        ]:
            with self.subTest(path=path):
                response = self.client.get(path)
                body = response.content.decode()
                navbar = body.split('<nav class="navbar">', 1)[1].split('</nav>', 1)[0]
                self.assertIn('class="language-switcher"', navbar)
                self.assertIn(symbol, navbar)
                self.assertNotIn('footer-language', body)
                self.assertLess(navbar.index('>FR</a>'), navbar.index('>EN</a>'))
                self.assertLess(navbar.index('>EN</a>'), navbar.index('>FA</a>'))
                self.assertIn(f'class="active" aria-current="page">{code.upper()}</a>', navbar)
                self.assertContains(response, '/static/img/favicon.svg')
                self.assertContains(response, '/static/img/favicon.ico')

    def test_persian_font_fallback_does_not_request_missing_font_or_google_fonts(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as media:
            with override_settings(MEDIA_ROOT=media, MEDIA_URL='/media/'):
                response = self.client.get('/fa/')
                self.assertNotContains(response, '@font-face')
                self.assertNotContains(response, 'fonts.googleapis.com')
                self.assertNotContains(response, '/media/fonts/iransans/')
                self.assertContains(self.client.get('/en/'), 'fonts.googleapis.com')

    def test_local_iransans_font_references_only_available_faces(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as media:
            folder = Path(media) / 'fonts' / 'iransans'
            folder.mkdir(parents=True)
            (folder / 'IRANSans-Regular.woff2').write_bytes(b'test-certifies-path-only')
            with override_settings(MEDIA_ROOT=media, MEDIA_URL='/media/'):
                response = self.client.get('/fa/')
                self.assertContains(response, '/media/fonts/iransans/IRANSans-Regular.woff2')
                self.assertNotContains(response, 'IRANSans-Bold')
                self.assertNotContains(self.client.get('/en/'), 'IRANSans-Regular')
                (folder / 'IRANSans-Bold.woff').write_bytes(b'test-certifies-path-only')
                self.assertContains(self.client.get('/fa/'), '/media/fonts/iransans/IRANSans-Bold.woff')
                (folder / 'IRANSans-Variable.woff2').write_bytes(b'test-certifies-path-only')
                response = self.client.get('/fa/')
                self.assertContains(response, '/media/fonts/iransans/IRANSans-Variable.woff2')
                self.assertNotContains(response, 'IRANSans-Regular')

    def test_homepage_persian_introduction(self):
        response = self.client.get('/fa/')
        self.assertContains(response, '<p class="hero-kicker">من</p>', html=True)
        self.assertContains(response, '<h1 class="hero-title">اعظم کاشفی کیا هستم</h1>', html=True)
        for path in ('/', '/en/'):
            self.assertContains(self.client.get(path), '<h1 class="hero-title">Azam Kashefikia</h1>', html=True)
