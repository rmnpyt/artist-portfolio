"""Request-local SEO metadata and published-only multilingual sitemap."""
import json
from html import unescape
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe
from django.utils.text import Truncator
from django.utils.translation import get_language, gettext as _, override
from django.views.decorators.http import require_safe

LANGUAGES = ("fr", "en", "fa")
PUBLIC_ROUTES = frozenset(("home", "gallery", "about", "events_list", "news_list",
                           "contact", "artwork_detail", "event_detail", "news_detail"))
LABELS = {
    "home": "Art Portfolio", "gallery": "Gallery", "about": "About",
    "events_list": "Events", "news_list": "News", "contact": "Contact",
}
# Editorially written SEO copy; not generated on public requests.
DESCRIPTIONS = {
    "fr": {
        "home": "Découvrez le portfolio d’Azam Kashefikia, peintre et artiste conceptuelle à Québec : œuvres, expositions et actualités.",
        "gallery": "Explorez les œuvres et les collections de peinture d’Azam Kashefikia, artiste à Québec.",
        "about": "Découvrez le parcours artistique, la biographie et la démarche d’Azam Kashefikia.",
        "events_list": "Découvrez les expositions, ateliers et événements artistiques d’Azam Kashefikia.",
        "news_list": "Retrouvez les nouvelles et les récits du parcours artistique d’Azam Kashefikia.",
        "contact": "Communiquez avec Azam Kashefikia pour toute question sur ses œuvres, expositions ou projets artistiques.",
        "artwork_detail": "Une œuvre du portfolio artistique d’Azam Kashefikia.",
        "event_detail": "Un événement artistique présenté dans le portfolio d’Azam Kashefikia.",
        "news_detail": "Une actualité du portfolio artistique d’Azam Kashefikia.",
    },
    "en": {
        "home": "Explore the portfolio of Azam Kashefikia, a painter and concept artist based in Québec: artworks, exhibitions and news.",
        "gallery": "Explore the paintings and artwork collections of Québec-based artist Azam Kashefikia.",
        "about": "Discover Azam Kashefikia’s biography, artistic journey and approach to art.",
        "events_list": "Explore Azam Kashefikia’s exhibitions, workshops and artistic events.",
        "news_list": "Read the latest news and stories from Azam Kashefikia’s artistic journey.",
        "contact": "Contact Azam Kashefikia about artworks, exhibitions or artistic projects.",
        "artwork_detail": "An artwork from Azam Kashefikia’s art portfolio.",
        "event_detail": "An artistic event featured in Azam Kashefikia’s portfolio.",
        "news_detail": "A news item from Azam Kashefikia’s art portfolio.",
    },
    "fa": {
        "home": "نمونه‌کارهای اعظم کاشفی کیا، نقاش و هنرمند مفهومی ساکن کبک؛ آثار هنری، نمایشگاه‌ها و تازه‌ترین اخبار.",
        "gallery": "مجموعه نقاشی‌ها و آثار هنری اعظم کاشفی کیا، هنرمند ساکن کبک، را ببینید.",
        "about": "با زندگی، مسیر هنری و رویکرد هنری اعظم کاشفی کیا آشنا شوید.",
        "events_list": "با نمایشگاه‌ها، کارگاه‌ها و رویدادهای هنری اعظم کاشفی کیا آشنا شوید.",
        "news_list": "تازه‌ترین اخبار و روایت‌های مسیر هنری اعظم کاشفی کیا را بخوانید.",
        "contact": "برای پرسش درباره آثار، نمایشگاه‌ها و پروژه‌های هنری با اعظم کاشفی کیا تماس بگیرید.",
        "artwork_detail": "اثری از مجموعه آثار هنری اعظم کاشفی کیا.",
        "event_detail": "رویدادی هنری از مجموعه فعالیت‌های اعظم کاشفی کیا.",
        "news_detail": "خبری از فعالیت‌های هنری اعظم کاشفی کیا.",
    },
}


def plain(value, limit=160):
    # Space between adjacent HTML blocks; decode entities, then normalize whitespace.
    import re
    text = strip_tags(re.sub(r"</(?:p|div|li|h[1-6])\s*>|<br\s*/?>", " ", str(value or ""), flags=re.I))
    return Truncator(" ".join(unescape(text).split())).chars(limit)


def origin(request):
    configured = settings.SEO_SITE_ORIGIN.rstrip("/")
    if configured:
        parsed = urlsplit(configured)
        if (parsed.scheme not in ("https", "http") or not parsed.hostname or
                parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
            raise ValueError("SEO_SITE_ORIGIN must be an HTTP(S) origin without a path")
        return configured
    return request.build_absolute_uri("/").rstrip("/")


def route_url(request, route, language, kwargs=None):
    with override(language):
        return origin(request) + reverse(route, kwargs=kwargs)


def alternate_urls(request, route, kwargs=None):
    links = [{"code": code, "url": route_url(request, route, code, kwargs)} for code in LANGUAGES]
    return links + [{"code": "x-default", "url": links[0]["url"]}]


def image_url(request, field=None):
    path = field.url if field else static("img/azam.kashefi.jpg")
    return origin(request) + path if path.startswith("/") else path


def json_ld(value):
    # A literal closing script tag in editorial content must never become markup.
    return mark_safe(json.dumps(value, ensure_ascii=False).replace("&", "\\u0026")
                     .replace("<", "\\u003c").replace(">", "\\u003e"))


def metadata(request, context):
    route = request.resolver_match.url_name
    language = get_language() or "fr"
    if language not in LANGUAGES:
        language = "fr"
    brand = "اعظم کاشفی کیا" if language == "fa" else "Azam Kashefikia"
    obj = context.get("artwork") or context.get("event") or context.get("news")
    profile = context.get("profile")
    if route == "event_detail" and obj.post_type == "news":
        # Existing event URL for news remains accessible; index only its blog URL.
        route = "news_detail"
    kwargs = {"slug": obj.slug} if obj else None
    alternates = alternate_urls(request, route, kwargs)
    canonical = next(x["url"] for x in alternates if x["code"] == language)
    title = str(_(LABELS[route])) if route in LABELS else plain(obj.title, 200)
    description = DESCRIPTIONS[language][route]
    img = None
    kind = "website"
    person = {"@type": "Person", "name": brand,
              "url": route_url(request, "home", language)}
    graph = []
    if route == "home":
        graph.append({**person, "image": image_url(request)})
    elif route == "about" and profile:
        artist = plain(profile.full_name, 200) or brand
        brand = artist
        description = plain(profile.short_bio or profile.long_bio) or description
        img = profile.portrait
        graph.append({**person, "name": artist, "description": description,
                      "url": canonical, "image": image_url(request, img)})
    elif route == "artwork_detail":
        description = plain(obj.description) or description
        img = obj.image
        artwork = {"@type": "VisualArtwork", "name": title, "description": description,
                   "url": canonical, "image": image_url(request, img), "creator": person}
        if obj.medium:
            artwork["artMedium"] = plain(obj.medium)
        if obj.year_created:
            artwork["dateCreated"] = str(obj.year_created)
        graph.append(artwork)
    elif route in ("news_detail", "event_detail"):
        description = plain(obj.excerpt or obj.body) or description
        img = obj.cover_image
        if route == "news_detail":
            kind = "article"
            article = {"@type": "BlogPosting", "headline": title, "description": description,
                       "url": canonical, "about": person}
            if img:
                article["image"] = image_url(request, img)
            if obj.published_at:
                article["datePublished"] = obj.published_at.isoformat()
            graph.append(article)
        elif obj.start_date and obj.location_name:
            event = {"@type": "Event", "name": title, "description": description,
                     "url": canonical, "startDate": obj.start_date.isoformat(),
                     "location": {"@type": "Place", "name": plain(obj.location_name)}}
            if obj.location_address:
                event["location"]["address"] = obj.location_address
            if obj.end_date:
                event["endDate"] = obj.end_date.isoformat()
            if img:
                event["image"] = image_url(request, img)
            graph.append(event)
    if route != "home":
        crumbs = [{"@type": "ListItem", "position": 1, "name": str(_("Home")),
                   "item": route_url(request, "home", language)}]
        parent = {"artwork_detail": "gallery", "event_detail": "events_list",
                  "news_detail": "news_list"}.get(route)
        if parent:
            crumbs.append({"@type": "ListItem", "position": 2,
                           "name": str(_(LABELS[parent])),
                           "item": route_url(request, parent, language)})
        crumbs.append({"@type": "ListItem", "position": len(crumbs) + 1,
                       "name": title, "item": canonical})
        graph.append({"@type": "BreadcrumbList", "itemListElement": crumbs})
    return {"title": f"{brand} - {title}" if route == "home" else f"{title} - {brand}",
            "description": description, "canonical": canonical, "alternates": alternates,
            "image": image_url(request, img), "kind": kind, "site_name": brand,
            "locale": {"fr": "fr_CA", "en": "en_CA", "fa": "fa_IR"}[language],
            "alternate_locales": [{"fr": "fr_CA", "en": "en_CA", "fa": "fa_IR"}[code]
                                  for code in LANGUAGES if code != language],
            "json_ld": json_ld({"@context": "https://schema.org", "@graph": graph})}


def render_public(request, template, context=None):
    context = dict(context or {})
    context["seo"] = metadata(request, context)
    return render(request, template, context)


@require_safe
def robots(request):
    # noindex headers, not crawl-blocking rules, protect operational pages.
    text = "User-agent: *\nDisallow:\n" if settings.SEO_INDEXABLE else "User-agent: *\nDisallow: /\n"
    return HttpResponse(text + f"Sitemap: {origin(request)}/sitemap.xml\n", content_type="text/plain; charset=utf-8")


@require_safe
def sitemap(request):
    from content.models import ArtistProfile, Post
    from portfolio.models import ArtWork
    routes = [(r, None) for r in ("home", "gallery", "events_list", "news_list", "contact")]
    if ArtistProfile.objects.filter(is_published=True).count() == 1:
        routes.append(("about", None))
    routes.extend(("artwork_detail", {"slug": slug}) for slug in
                  ArtWork.objects.filter(is_published=True).values_list("slug", flat=True))
    routes.extend(("news_detail" if typ == Post.PostType.NEWS else "event_detail", {"slug": slug})
                  for slug, typ in Post.objects.filter(is_published=True).values_list("slug", "post_type"))
    ns = "http://www.sitemaps.org/schemas/sitemap/0.9"
    xhtml = "http://www.w3.org/1999/xhtml"
    ET.register_namespace("", ns)
    ET.register_namespace("xhtml", xhtml)
    root = ET.Element(f"{{{ns}}}urlset")
    for route, kwargs in routes:
        links = alternate_urls(request, route, kwargs)
        for entry in links[:-1]:
            url = ET.SubElement(root, f"{{{ns}}}url")
            ET.SubElement(url, f"{{{ns}}}loc").text = entry["url"]
            for link in links:
                ET.SubElement(url, f"{{{xhtml}}}link", rel="alternate",
                              hreflang=link["code"], href=link["url"])
    return HttpResponse(ET.tostring(root, encoding="utf-8", xml_declaration=True),
                        content_type="application/xml; charset=utf-8")
