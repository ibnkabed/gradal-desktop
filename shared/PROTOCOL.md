# How Gradal Scan talks to Gradal Desktop

Protocol 1. The phone and the computer talk directly over the same Wi-Fi, on TCP port 47815, plain HTTP with every body
sealed by the apps themselves. There is no server anywhere else. The computer's side is `app/gd/sync.py`; the phones' are
`ios/GradalScan/Link` and `android/.../Link.kt`. The port is open only while phone linking is on.

## Sealing

A sealed body is `nonce (12 bytes) + AES-256-GCM ciphertext + tag (16 bytes)` of a UTF-8 JSON object. The *purpose*, a
short text, is the authenticated data, so a message cannot be replayed as another kind of message.

## Finding the computer

`GET /hello` → `{"app": "gradal-desktop", "protocol": 1, "id": "<computer id>"}`, the only unsealed answer. The phone tries
the addresses it knows, then every address of its own /24 network, and accepts only the computer id it is linked with. While linking it keeps trying for at least 25 seconds and three rounds, because the computer may be busy.

## Linking

The computer shows a QR code, `gradal://link?h=<address,address>&p=<port>&c=<code>`, and the same code to type. The code is
16 characters of `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` (80 bits), lives 10 minutes, links one phone and dies after 20 wrong tries.

- Key: SHA-256 of `gradal-desktop-pair:` followed by the code in capitals, without dashes.
- `POST /pair`, purpose `pair`: `{"deviceId": "<8 to 64 characters>", "name": "<the phone's name>"}`
- Answer, purpose `pair-reply`: `{"key": "<base64, 32 bytes>", "id": "<computer id>", "name": "<computer name>"}`; 401 for a wrong or dead code.

From then on only that phone and that computer know the key. Removing the phone on the computer ends it.

## Messages

`POST /m` with the header `x-device: <deviceId>`, purpose `<deviceId>:request`; the answer's purpose is `<deviceId>:reply`.
401 means the phone is no longer linked. A body is at most 60 MB.

### sync

`{"op": "sync", "since": <rev>, "epoch": "<epoch>", "now": "<the phone's time>", "scans": [at most 20]}`

`{"accepted": [ids], "refused": [ids], "rev": <rev>, "epoch": "<epoch>", "full": <bool>, "records": {"classes": [], "students": [], "quizzes": [], "scans": []}, "school": {"schoolName": "", "teacher": ""}}`

- A sent paper has `id, quizId, studentId, gradalId, answers, scannedAt, updatedAt, edited, deleted`, and `image` (base64 JPEG,
  at most 4 MB) the first time. A paper graded on its question paper also has `paperCode`, the code of the layout it was printed in;
  its photo is one JPEG with the pages under each other, page 1 on top. The newer `updatedAt` wins; the phone's clock is corrected with `now`.
- `refused`: the test does not exist on the computer. The phone keeps the paper and does not send it again.
- `records` holds everything changed after `since`, with `deleted: true` for what was deleted. The computer's record replaces
  the phone's, unless the phone's own is still waiting to be sent.
- `epoch` changes when a backup is restored on the computer. Then, and on the first sync, `full` is true: the phone drops
  everything that is not waiting, then stores the records.
- A written test carries `paperSheets`, at most four, the current one last: each printed layout of its question paper, as
  `{"code", "version", "pages", "questions": [{"page": 1, "bubbles": [[x, y], ...]}]}` in millimetres. The page's barcode holds that code
  and the page, from 0. A phone that does not know them ignores them.
- Never sent to a phone: the questions' text, national ids, AI keys, drafts.

### image

`{"op": "image", "scanId": "<id>"}` → `{"image": "<base64 JPEG, or empty>"}`: the photo of a paper graded on another phone.
