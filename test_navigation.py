from __future__ import annotations

import unittest
from unittest.mock import patch

from collect_rednote import fill_missing_interactions_with_zero, reset_note_list_to_top, scroll_notes
from models import Note, NoteDetail


class FakeLocator:
    def __init__(self, count: int = 1, visible: bool = True) -> None:
        self._count = count
        self._visible = visible
        self.clicked = False
        self.scrolled = False
        self.waited = False

    @property
    def first(self):
        return self

    async def count(self) -> int:
        return self._count

    async def is_visible(self) -> bool:
        return self._visible

    async def click(self, **_kwargs) -> None:
        self.clicked = True

    async def scroll_into_view_if_needed(self, **_kwargs) -> None:
        self.scrolled = True

    async def wait_for(self, **_kwargs) -> None:
        self.waited = True


class FakePage:
    def __init__(self) -> None:
        self.button = FakeLocator()
        self.items = FakeLocator()
        self.evaluated = False
        self.waited_ms: list[int] = []
        self.top_waited = False

    def locator(self, selector: str) -> FakeLocator:
        return self.items if "note-item" in selector else self.button

    async def evaluate(self, _script: str) -> None:
        self.evaluated = True

    async def wait_for_timeout(self, milliseconds: int) -> None:
        self.waited_ms.append(milliseconds)

    async def wait_for_function(self, _script: str, **_kwargs) -> None:
        self.top_waited = True


class NavigationTests(unittest.IsolatedAsyncioTestCase):
    async def test_details_reset_feed_to_first_card(self) -> None:
        page = FakePage()
        with patch("collect_rednote.log"):
            await reset_note_list_to_top(page)  # type: ignore[arg-type]
        self.assertTrue(page.button.clicked)
        self.assertTrue(page.top_waited)
        self.assertFalse(page.evaluated)
        self.assertTrue(page.items.scrolled)
        self.assertTrue(page.items.waited)
        self.assertEqual(page.waited_ms, [1_500, 500])


class InteractionFallbackTests(unittest.TestCase):
    def test_successful_detail_missing_interactions_become_zero(self) -> None:
        note = Note(like_count_home=7, detail=NoteDetail(comment_count_display=2))
        fill_missing_interactions_with_zero(note)
        self.assertEqual(note.detail.like_count, 7)
        self.assertEqual(note.detail.collect_count, 0)
        self.assertEqual(note.detail.comment_count, 2)
        self.assertEqual(note.detail.share_count, 0)
        self.assertEqual(note.detail.share_count_source, "missing_as_zero")


class VirtualCard:
    def __init__(self, page, index: int) -> None:
        self.page = page
        self.note = Note(index=index, note_id=f"note-{index}", title_home=f"note {index}")

    async def scroll_into_view_if_needed(self) -> None:
        self.page.frame = min(self.page.frame + 1, len(self.page.frames) - 1)


class VirtualItems:
    def __init__(self, page) -> None:
        self.page = page

    async def count(self) -> int:
        return len(self.page.frames[self.page.frame])

    def nth(self, position: int) -> VirtualCard:
        return VirtualCard(self.page, self.page.frames[self.page.frame][position])


class VirtualPage:
    def __init__(self) -> None:
        # RedNote keeps only an overlapping window of cards in the DOM.
        self.frames = [list(range(0, 16)), list(range(8, 25)), list(range(17, 33))]
        self.frame = 0

    async def wait_for_function(self, *_args, **_kwargs) -> None:
        return None

    async def wait_for_timeout(self, _milliseconds: int) -> None:
        return None


class VirtualizedFeedTests(unittest.IsolatedAsyncioTestCase):
    async def test_scroll_accumulates_overlapping_virtual_windows(self) -> None:
        page = VirtualPage()

        async def fake_note_items(_page):
            return VirtualItems(page)

        async def fake_parse(card, _fallback):
            return card.note

        with (
            patch("collect_rednote.note_items", side_effect=fake_note_items),
            patch("collect_rednote.parse_note_card", side_effect=fake_parse),
            patch("collect_rednote.log"),
        ):
            notes = await scroll_notes(page, 40)  # type: ignore[arg-type]

        self.assertEqual([note.index for note in notes], list(range(33)))


if __name__ == "__main__":
    unittest.main()
