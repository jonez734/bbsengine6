# file lifecycle and data integrity

- [x] Check the file size before loading; reject files larger than 1 MiB while
  allowing files exactly 1 MiB, and report the reason to the user.
- [x] Distinguish missing, unreadable, oversized, invalidly encoded, and empty
  files. A failed load must not silently become an empty editable buffer.
- [x] Preserve the input file's newline convention and whether it ends with a
  newline when saving; test LF, CRLF, and files without a final newline.
- [x] Define text encoding behavior (UTF-8); report decode errors without
  replacing or discarding source data.
- [x] Save safely so a write failure cannot truncate the original file; use a
  same-directory temporary file and atomic replacement where supported, while
  preserving existing permissions where practical.
- [x] Keep the buffer's modified state accurate after save, save-as, and failed
  writes; do not mark a failed save as clean.
- [x] Before replacing a buffer or closing a window/editor, protect modified
  content with save, discard, and cancel choices.
- [x] Test empty/new files, missing paths, read-only files, permission/write
  failures, invalid UTF-8, newline variants, exact-limit size, and oversized
  files.
