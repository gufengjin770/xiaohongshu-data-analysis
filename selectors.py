"""Centralized DOM selectors for the RedNote web UI.

Selectors are tuples ordered from most specific to least specific.  Keeping them
here makes inevitable website markup changes cheap to accommodate.
"""

PROFILE_READY = (".user-page", ".user-info", "#userPostedFeeds")

COOKIE = {
    "banner": (".cookie-banner", "[role='dialog'][aria-labelledby='cookie-banner-title']"),
    # Prefer the privacy-preserving choice. Accept-all is deliberately not a
    # fallback because either action dismisses the interaction blocker.
    "decline": (
        ".cookie-banner__btn--secondary",
        ".cookie-banner button:has-text('Decline optional cookies')",
        ".cookie-banner button:has-text('拒绝可选 Cookie')",
    ),
}

LOGIN = {
    "modal": (".login-modal.reds-modal-open", ".reds-modal-open .login-container"),
    "reason": (".login-modal .login-reason", ".login-container .login-reason"),
}

PROFILE = {
    "root": (".user-info", ".user-page .user-info"),
    "nickname": (".user-name", ".user-info [class*='user-name']"),
    "red_id": (".user-redId", ".user-info [class*='redId']"),
    "ip": (".user-IP", ".user-info [class*='user-IP']"),
    "description": (".user-desc", ".user-info [class*='user-desc']"),
    "avatar": (".user-info img.user-image", ".user-info img[class*='avatar']", ".user-info img"),
    "tags": (".user-tags .tag-item", ".user-info .tag-item"),
    "interactions": (".user-interactions > div", ".user-info .user-interactions > div"),
}

NOTES = {
    "container": ("#userPostedFeeds", ".user-page [id*='PostedFeeds']"),
    "item": (
        "#userPostedFeeds section.note-item",
        "#userPostedFeeds .note-item",
        ".feeds-container section.note-item",
        "section.note-item",
    ),
    "back_top": (
        ".floating-btn-sets .back-top",
        ".back-top",
        "div.back-top:has-text('回到顶部')",
    ),
    "cover_link": ("a.cover", "a[href*='/user/profile/']"),
    "title": ("a.title", "[class*='title']"),
    "cover_image": ("a.cover img", "img"),
    "like_count": (".like-wrapper .count", "[class*='like-wrapper'] [class*='count']"),
    "play_icon": (".play-icon", "[class*='play-icon']"),
}

SEARCH = {
    "ready": (".feeds-container section.note-item", "section.note-item", ".search-container"),
    "author": ("a.author .name", ".author-wrapper .name", "a.author", ".author .name"),
    "author_link": ("a.author", "a[href*='/user/profile/']"),
}

DETAIL = {
    "mask": (".note-detail-mask",),
    "container": (".note-detail-mask #noteContainer", "#noteContainer"),
    "title": (".note-detail-mask #detail-title", "#detail-title"),
    "description": (".note-detail-mask #detail-desc", "#detail-desc"),
    "hashtags": (".note-detail-mask #detail-desc a#hash-tag", "#detail-desc a[href*='search_result']"),
    "publish": (
        ".note-detail-mask .note-content .bottom-container .date",
        ".note-detail-mask #noteContainer .bottom-container .date",
    ),
    "engage_bar": (
        ".note-detail-mask .interact-container .buttons.engage-bar-style",
        ".note-detail-mask .interact-container",
    ),
    "like_count": (".left > .like-wrapper .count", ".like-wrapper .count"),
    "collect_count": (".collect-wrapper .count",),
    "comment_count": (".chat-wrapper .count",),
    "share": (".share-wrapper",),
    "comment_total": (".note-detail-mask .comments-container .total",),
    "comments": (".note-detail-mask .comments-container .comment-item",),
    "video": (".note-detail-mask video", "#noteContainer video"),
    "close": (
        ".note-detail-mask .close-circle .close",
        ".note-detail-mask .close-box",
        ".close-circle .close",
        ".close-box",
    ),
}

COMMENT = {
    "author": (".author .name", "[class*='author'] [class*='name']"),
    "author_link": (".author [data-user-id]", "a[data-user-id]", "[data-user-id]"),
    "content": (".content .note-text", ".note-text", ".content"),
    "date": (".info .date",),
    "location": (".info .location",),
    "like": (".interactions .like .count",),
    "reply": (".interactions .reply .count",),
}
