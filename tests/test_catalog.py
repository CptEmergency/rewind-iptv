import unittest
from unittest.mock import patch

from rewind.catalog import Title, load_catalog, load_episodes, load_movie_details, media_url, resolve_movie
from rewind.core import Source
from rewind.provider import ProviderError


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.source = Source("xtream", "https://example.com/tv?token=value", "user/name", "p a+ss")

    def test_movie_categories_extensions_and_credential_escaping(self):
        replies = [[{"category_id": "5", "category_name": "Cinema"}],
                   [{"stream_id": 11, "name": "Movie", "category_id": "5", "year": "2024",
                     "container_extension": "mkv"}]]
        with patch("rewind.catalog.api", side_effect=replies) as api:
            titles = load_catalog(self.source, "movies")
        self.assertEqual(titles[0].category, "Cinema")
        self.assertEqual(titles[0].year, "2024")
        self.assertEqual(titles[0].url, "https://example.com/tv/movie/user%2Fname/p%20a%2Bss/11.mkv?token=value")
        self.assertEqual([call.args[1] for call in api.call_args_list], ["get_vod_categories", "get_vod_streams"])

    def test_keyed_series_catalog_and_no_categories(self):
        replies = [ProviderError("Categories unavailable"), {"0": {"series_id": 20, "name": "Series", "plot": "A story"}}]
        with patch("rewind.catalog.api", side_effect=replies):
            titles = load_catalog(self.source, "series")
        self.assertEqual(titles[0].name, "Series")
        self.assertEqual(titles[0].category, "Ungrouped")
        self.assertEqual(titles[0].url, "")

    def test_missing_movie_extension_is_resolved_from_details(self):
        title = Title("11", "Movie", "movies", needs_info=True)
        payload = {"movie_data": {"container_extension": "mkv"}, "info": {"plot": "Description"}}
        with patch("rewind.catalog.api", return_value=payload):
            movie = resolve_movie(self.source, title)
        self.assertIn("/11.mkv", movie.url)
        self.assertEqual(movie.plot, "Description")
        self.assertFalse(movie.needs_info)

    def test_movie_details_keep_existing_playback_and_handle_missing_rating(self):
        title = Title("11", "Movie", "movies", cast="Existing cast", rating=7.1,
                      url="https://example.com/movie/11.mkv")
        payload = {"info": {"overview": "A synopsis", "cast": "null", "rating": "nan"},
                   "movie_data": {"container_extension": "mp4"}}
        with patch("rewind.catalog.api", return_value=payload):
            movie = load_movie_details(self.source, title)
        self.assertEqual(movie.url, title.url)
        self.assertEqual(movie.plot, "A synopsis")
        self.assertEqual(movie.cast, title.cast)
        self.assertEqual(movie.rating, title.rating)

    def test_seasons_and_episodes_are_sorted_and_urls_use_episode_ids(self):
        payload = {"episodes": {
            "2": [{"id": 900, "episode_num": 3, "title": "Third", "container_extension": "mkv"}],
            "1": [{"id": 802, "episode_num": 2, "title": "Second"}, {"id": 801, "episode_num": 1, "title": "First"}],
        }}
        with patch("rewind.catalog.api", return_value=payload):
            episodes = load_episodes(self.source, Title("20", "Series", "series"))
        self.assertEqual([(e.season, e.number) for e in episodes], [(1, 1), (1, 2), (2, 3)])
        self.assertIn("/series/user%2Fname/p%20a%2Bss/900.mkv", episodes[-1].url)

    def test_direct_urls_are_respected_and_invalid_ids_rejected(self):
        self.assertEqual(media_url(self.source, "movie", 1, "mp4", "https://cdn.example.com/movie.mkv"), "https://cdn.example.com/movie.mkv")
        with self.assertRaises(ProviderError):
            media_url(self.source, "movie", "../invalid")

    def test_non_xtream_source_has_clear_message(self):
        with self.assertRaisesRegex(ProviderError, "Xtream"):
            load_catalog(Source("m3u", "https://example.com/list"), "movies")

    def test_provider_movie_and_series_artwork_fields(self):
        for kind, field in (("movies", "stream_icon"), ("series", "cover")):
            item = {"stream_id": 11, "series_id": 20, "name": "Title", field: "/covers/title.jpg"}
            with self.subTest(kind=kind), patch("rewind.catalog.api", side_effect=[[], [item]]):
                title = load_catalog(self.source, kind)[0]
            self.assertEqual(title.image_url, "https://example.com/covers/title.jpg")
            self.assertNotIn("token=value", title.image_url)


if __name__ == "__main__":
    unittest.main()
