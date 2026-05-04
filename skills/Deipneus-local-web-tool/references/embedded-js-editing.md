# Editing Embedded JavaScript in Python Strings

When the frontend is embedded as `HTML_PAGE = r"""..."""` in a Python file, modifying the JS with `str.replace()` is error-prone because code patterns appear in multiple places.

## The Problem

Replacing `loadBrowse(null);` to insert code before it matched an internal function call in the middle of the script (inside `goBack()`), not the one at the end. This broke `goBack()` and orphaned the new code outside any function scope.

## Rules

1. Use `content.rfind()` for the LAST occurrence when targeting end-of-script patterns
2. Print surrounding context before replacing to confirm it's the right spot
3. Verify brace balance after: `js.count('{') == js.count('}')`
4. Check browser console for JS errors after every edit
5. Use unique sentinel comments instead of relying on repeatable code patterns

## Image Thumbnails Pattern

Store as base64 in SQLite, 96px max, JPEG quality 70. Use separate icon endpoint, not inline base64 in listings. Requires `python-multipart` for FastAPI file uploads.
