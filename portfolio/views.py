from django.shortcuts import get_object_or_404
from config.seo import render_public as render
from .models import ArtWork, ArtWorkSeries
from content.models import Post
from translations.public import localize, localized


def home(request):
    featured_artworks = ArtWork.objects.filter(is_published=True, is_featured=True)
    recent_events = Post.objects.filter(
        is_published=True
    ).order_by('-published_at', '-created_at')
    
    context = {
        'featured_artworks': localize(featured_artworks),
        'recent_events': localize(recent_events)
    }
    return render(request, 'home.html', context=context)


def artwork_detail(request, slug):
    artwork = get_object_or_404(ArtWork, slug=slug, is_published=True)
    context = {
        'artwork': localized(artwork),
        'artwork_series': localize(artwork.series.all())
    }
    return render(request, 'artwork_detail.html', context=context)


def gallery(request):
    artworks = ArtWork.objects.filter(is_published=True).order_by('-year_created').prefetch_related('series')
    series = ArtWorkSeries.objects.filter(is_published=True)
    context = {
        'artworks': localize(artworks),
        'series': localize(series)
    }
    return render(request, 'gallery.html', context=context)
