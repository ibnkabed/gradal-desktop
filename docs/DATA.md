# Where Gradal Desktop keeps the teacher's data

Everything is in one folder of the teacher's own account: `%LOCALAPPDATA%\Gradal Desktop` on Windows,
`~/Library/Application Support/Gradal Desktop` on Mac.

| Item | What it holds |
|---|---|
| `gradal.json` | classes, students, tests with their questions and keys, graded papers, follow-up lessons, linked phones, settings |
| `pages/` | the photo of each graded paper |
| `books/` | the textbooks the teacher added |
| `logs/` | what went wrong, without names or grades |

AI keys are not in these files: Windows Credential Manager or the macOS Keychain keeps them.

Each record has `id`, `updatedAt` (UTC, milliseconds), `rev` (this computer's running count) and `deleted`. The answer
key accepts one letter or several (`"B"`, `"AC"`), and an empty key is a question that does not count; an answer is `""` when
blank and two letters when two were marked, which never earns the point. A paper earns the points of each question whose
single marked letter the key accepts. When a student has more than one paper in a test, the newest counts.

A written test also keeps `paperSheets`: where the circles sit on its question paper, page by page. When a change to the
questions moves the circles, the test gets a new layout with its own code, and the last four stay, so papers printed before
the change are still graded. A paper graded that way has `paperCode`, and its photo holds all its pages, one under the other.

A backup, made from the app's settings, is one ZIP with the data, the photos and the books.
