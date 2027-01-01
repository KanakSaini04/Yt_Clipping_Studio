"""Official social publishing adapters (YouTube Shorts & Instagram Reels)."""

from .base import PublisherAdapter
from .instagram import InstagramReelsPublisher
from .youtube import YouTubeShortsPublisher

__all__ = ["PublisherAdapter", "YouTubeShortsPublisher", "InstagramReelsPublisher"]
