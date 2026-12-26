"""Adapted from the owner's bridge AttachmentPipeline and coalesce_media_groups.
Filter each member before grouping. Only group adjacent images so an offset
never acknowledges an unrelated update. Continue split albums in photos.py.
"""
from __future__ import annotations

FORMATS = ('.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif')


def image_item(message):
    photo = message.get("photo")
    if isinstance(photo, list) and photo:
        photo = [item for item in photo if isinstance(item, dict)
                 and isinstance(item.get("file_id"), str) and item["file_id"]
                 and all(type(item.get(k, 0)) is int for k in ("width", "height"))]
        if photo:
            largest = max(photo, key=lambda item: item.get("width", 0) * item.get("height", 0))
            return largest["file_id"], largest.get("file_size"), "photo.jpg"
    document = message.get("document")
    if isinstance(document, dict) and isinstance(document.get("file_id"), str) and document["file_id"]:
        name = document.get("file_name") or ""
        if isinstance(name, str) and (name.lower().endswith(FORMATS) or
                str(document.get("mime_type", "")).startswith("image/")):
            return document["file_id"], document.get("file_size"), name
    return None


def coalesce_media_groups(updates: list[dict]) -> list[dict]:
    """Combine Telegram album messages returned in one polling batch."""
    output: list[dict] = []
    last = None
    for update in updates:
        message = update.get("message")
        group = message.get("media_group_id") if isinstance(message, dict) else None
        chat_id = message.get("chat", {}).get("id") if isinstance(message, dict) else None
        if not isinstance(group, str) or not isinstance(chat_id, int):
            last = None
            output.append(update)
            continue
        key = (chat_id, group)
        if key != last:
            copied_update = dict(update)
            copied_message = dict(message)
            copied_message["_album_messages"] = [dict(message)]
            copied_update["message"] = copied_message
            last = key
            output.append(copied_update)
        else:
            output[-1]["update_id"] = update["update_id"]
            output[-1]["message"]["_album_messages"].append(dict(message))
    return output
