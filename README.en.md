<p align="center"><img src="docs/icon.png" width="120" alt="Gradal Desktop"> &nbsp; <img src="docs/icon-scan.png" width="120" alt="Gradal Scan"></p>

<h1 align="center">Gradal Desktop — make the test on your computer, grade it with your phone</h1>

<p align="center"><b><a href="https://school-desktop.pages.dev/?lang=en">School Desktop: the page and downloads</a></b> · <a href="README.md">العربية</a></p>

**Gradal Desktop** for Windows and Mac writes test questions from your textbook, prints the papers, and keeps and analyses the grades. With it comes **Gradal Scan** for iPhone and Android: a light app that grades the papers with the camera, prepares the grade record and syncs everything with the computer. Free and open source, in Arabic and English.

[![Watch Gradal Desktop in a short video (in Arabic)](docs/demo.gif)](https://youtu.be/WdonDtOXY3U)

<p align="center">
  <a href="https://github.com/ibnkabed/gradal-desktop/releases/latest/download/Gradal-Desktop.exe"><img src="https://img.shields.io/badge/Windows-Gradal%20Desktop-1E7BF5?style=for-the-badge" alt="Gradal Desktop, Windows"></a>
  &nbsp;
  <a href="https://github.com/ibnkabed/gradal-desktop/releases/latest/download/Gradal-Desktop-Mac.dmg"><img src="https://img.shields.io/badge/Mac-Gradal%20Desktop-111111?style=for-the-badge&logo=apple&logoColor=white" alt="Gradal Desktop, Mac"></a>
  &nbsp;
  <a href="#which-one-do-i-download"><img src="https://img.shields.io/badge/Gradal%20Scan-iPhone%20%2B%20Android-0f766e?style=for-the-badge" alt="Gradal Scan"></a>
</p>

> **This is the special edition for teachers who work on a computer.** For one phone app that does everything without a computer, get the **full Gradal**: [on HUAWEI AppGallery](https://appgallery.huawei.com/app/C120071553), or from [its repository](https://github.com/ibnkabed/gradal-app).

## Which one do I download?

| Version | For | What it does |
|---|---|---|
| [Gradal Desktop for Windows](https://github.com/ibnkabed/gradal-desktop/releases/latest/download/Gradal-Desktop.exe) | Windows 10 or 11 | Questions, papers, students, grades, analysis |
| [Gradal Desktop for Mac](https://github.com/ibnkabed/gradal-desktop/releases/latest/download/Gradal-Desktop-Mac.dmg) | macOS 12 or later, Apple silicon | The same as on Windows |
| [Gradal Scan for Android](https://github.com/ibnkabed/gradal-desktop/releases/latest/download/Gradal-Scan-Android.apk) | Android 8 or later, HUAWEI or not | Camera grading and the grade record |
| [Gradal Scan for iPhone](https://github.com/ibnkabed/gradal-desktop/releases/latest/download/Gradal-Scan-iPhone.ipa) | iOS 17 or later, installed with [Downloadal](https://downloadal.pages.dev) | Camera grading and the grade record |

Either phone works with either computer.

## On the computer

- **Writes the questions from your book:** add it as a PDF, choose the pages, set the sections and how many questions each has, then review and edit before approving. Or write them yourself.
- **With your own free key:** it uses an AI provider you choose, such as Gemini, with a free key you paste once and your system keeps.
- **One paper to answer and to grade:** the answer circles are beside each question's options, so students answer on the question paper itself and your phone grades it. A separate answer sheet with each student's name and number is there too, and the answer model.
- **Knows your students:** from an Excel or PDF list, or by pasting the names.
- **Explains the results:** statistics, every question, weak skills, who needs you first and why, and groups for the next lesson.
- **Keeps and exports:** the grade record as PDF and Excel, the graded papers with right, wrong and the mark on them, and a full backup.
- **Light and dark,** following the computer or the phone.

## On the phone

- **The question paper:** choose the student, then take the pages in any order; the wrong answers and the mark show at once, then the next student.
- **The answer sheet:** point the camera at it; it knows the test and the student, grades it and saves it by itself, offline. It also reads a picture, and takes a paper by hand.
- **Review any paper:** its picture with right and wrong marked, and change what you want.
- **The grade record:** totals, sections or every question, and per class; send it as PDF or Excel, print it, or save it the phone's usual ways.
- **Sync:** grades and pictures reach the computer by themselves while both are on the same Wi-Fi. What you grade elsewhere waits on the phone until you are back.

Gradal Scan does not make tests; they come from the computer.

## Start

1. Install Gradal Desktop. If Windows warns, choose “More info”, then “Run anyway”. On a Mac, open System Settings › Privacy & Security and choose “Open Anyway”, once.
2. Add your classes, then make a test and print its papers.
3. Install Gradal Scan on your phone. On the computer choose “Phone”, then “Link a phone”, and scan the square.
4. Grade the papers; the grades reach the computer.

## Privacy

No account, no server, no tracking. Names and grades stay on your computer and phone, and what travels between them is encrypted. Details: [docs/PRIVACY.md](docs/PRIVACY.md).

## For developers

- `app/` the desktop program (Python), `mac/` the Mac window and build, `ios/` and `android/` the phone apps, `shared/` the sheet layout and the sync protocol, `site/` the old address, sent to School Desktop's page.
- Build on Windows with `python tools/build_windows.py`, on a Mac with `python mac/build.py`. Tests: `python -m pytest app/tests`.
- GitHub Actions runs both phone apps in simulators beside a real sync server, then checks what reached the computer.

## Support

A problem or a question? Write on the [support page](https://ibnkabed-support.pages.dev/?app=gradal-desktop&lang=en), or choose Support in the app.

## License

MIT (see [LICENSE](LICENSE)). Copyright (c) 2026 IbnKabed
