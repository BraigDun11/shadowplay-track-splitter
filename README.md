# ShadowPlay Track Splitter

**EN** | [RU ниже](#ru)

Splits the **PC-sound and microphone tracks** that get mixed into one audio stream after you repair a
damaged NVIDIA ShadowPlay recording (for example with [untrunc](https://github.com/anthwlock/untrunc)).

## v1.5.1 — experimental rebuild

This pre-release keeps the current interface and packet-preserving output, but changes how chunk boundaries are decided:
- The dynamic segmenter now uses the global alternating schedule as a weak anchor in low-evidence regions, including recordings with mostly stereo PC sound. Clear local audio evidence can still move boundaries.
- When stereo/level analysis cannot find a schedule, the program makes a guarded second attempt using a repeating AAC payload-byte fingerprint. It requires repeated, consistent runs and measurable separation; it is not used when the normal detector succeeds.
- The existing AAC packets are still copied without re-encoding.

This is an experimental build. Synthetic regression tests are included, but it still needs comparison against the same real recordings that worked well in v1.3.

## The problem

You record with ShadowPlay with *separate audio tracks* (game + mic). The recording gets corrupted
(crash, power loss). After repair the picture is fine, but:

- the audio is **about twice as long** as the video;
- it plays ~1 second of PC sound, ~1 second of microphone, PC, mic ... on **one** track;
- the second audio track is empty.

The same problem is reported in untrunc issues
([#273](https://github.com/anthwlock/untrunc/issues/273), [#219](https://github.com/anthwlock/untrunc/issues/219),
[#78](https://github.com/anthwlock/untrunc/issues/78)).

## What this tool does

It finds the strict ~1-second schedule of the interleaved chunks and **rebuilds the two tracks from the
original AAC packets - no re-encoding, no quality loss, no AI**. Each track is just its own chunks one after
another; nothing is inserted or shifted. The result is the video with two audio tracks plus both tracks as separate `.m4a` files.

## Use (Windows)

1. Download `ShadowPlayTrackSplitter.exe` from [Releases](../../releases).
2. You need [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) (essentials build). Put `ffmpeg.exe` next to the
   program, or add it to PATH, or pick it in the settings. If ffmpeg is not found, the program downloads it by itself
   into `Documents\ShadowPlay Track Splitter\ffmpeg`.
3. Run the program, choose the repaired video, press **Split tracks**.
4. You get, next to the video: `*_fixed.mp4` (two audio tracks), `*_track1_PC.m4a`, `*_track2_MIC.m4a`
   and `*_report.txt`.

Options:

- **Swap tracks** - if PC and mic came out the other way round.
- **Stretch video to match audio length** - repair tools sometimes give the picture wrong timestamps, so the
  video is shorter than the sound and the lag grows towards the end. This option rescales video timestamps
  (no re-encoding). Use it when the log says the audio is much longer than the video.

### Settings (gear in the corner)
- Folder for the results (default `Documents\ShadowPlay Track Splitter\Fixed`); the program checks free disk space before starting and warns you if it is not enough.
- Shows whether ffmpeg is installed and lets you point to `ffmpeg.exe`.
- The mode is chosen by you (no automatic guessing).

### How to tell that you have this problem

You repaired a ShadowPlay recording (two audio tracks) with [untrunc](https://github.com/anthwlock/untrunc) and:
- untrunc printed `duplicate codecs found, but no (simple) track order found` and `pruned empty 'mp4a' track`;
- the repaired video has one audio track that is about **twice as long as the picture** (PC sound and microphone alternate in ~1 s pieces), and the second track is empty.

That is exactly what this tool separates.

### Extract tracks from a normal video

If the video is fine and already has several audio tracks (for example PC + mic), the second mode
**Extract tracks** keeps one track in the video and saves the others as separate audio files, without
re-encoding. Example: a video with PC sound only, plus a separate audio file with your microphone.
It also works with a video that has a single audio track: choose "No sound" to get a silent video plus
the audio as a separate file.

### v1.2 changes
- Drag a video file into the window - it is picked up and analysed automatically (needs `tkinterdnd2`).
- Existing results are never overwritten: `_fixed`, `_fixed1`, `_fixed2`, ...
- Optional saving of the separate audio files.
- Reports (`*_features.npz`) are stored in `Documents\ShadowPlay Track Splitter\Reports`.

### Important: repair the video first

If the program says `moov atom not found`, the file is the *original damaged recording* - it has no index and
cannot be read by any program. Repair it first (for example with [untrunc](https://github.com/anthwlock/untrunc)
and a healthy reference video), then open the **repaired** file here.

Command line: `python cli.py video.mp4 [--swap] [--match-video] [--save-features]`
or `python cli.py video.mp4 --extract --keep 1` (extract mode).

## How it works (short)

The microphone track has identical left and right channels, the PC track does not. That gives a reliable
fingerprint of each packet. The chunks follow a fixed schedule (in our recordings 47 + 47 packets of 1024
samples), so the tool fits a periodic schedule to the fingerprints (rare phase shifts allowed) instead of
guessing every border separately. The strict schedule gives the rhythm, the real signal gives the exact edge of every chunk.

## Status and limits - please read

- Developed and verified on **one real recording** (about 1 hour 4 minutes per track) and on synthetic tests
  (`tests/test_synthetic.py`, bit-exact). Other recordings may be structured differently.
- Works with **AAC** audio and relies on "mic = identical left/right channels, PC = real stereo".
- If something is wrong, open an issue and attach `*_report.txt`; run with `--save-features` to also produce a
  small `*_features.npz` that lets the schedule be analysed without your video.
- The exe is not code-signed; Windows SmartScreen or an antivirus may warn about it. You can run
  `python gui.py` from source instead (needs Python 3 and `pip install numpy`).

## Build

`build_exe.bat` (needs Python), or let GitHub Actions do it (`.github/workflows/build.yml`).

License: MIT. Author: kevin. Developed together with kloudi (Claude, Anthropic's AI assistant).

---

<a name="ru"></a>
## RU

> **v1.5.1 — экспериментальная сборка.** Глобальный ритм чередования теперь служит слабой опорой там, где звуковые признаки неуверенны; при неудаче обычного поиска программа дополнительно проверяет повторяющийся рисунок байтов AAC. Сегментация по-прежнему может подстраиваться под ясные локальные признаки. Сборка требует проверки на тех же реальных записях, на которых хорошо работала 1.3.

> **v1.2:** перетаскивание видео в окно; режим «достать дорожки» работает и для видео с одной дорожкой
> (получится видео без звука + отдельный аудиофайл); результаты не перезаписываются (`_fixed`, `_fixed1`, ...);
> отчёты лежат в `Документы\ShadowPlay Track Splitter\Reports`; сохранение отдельных аудиофайлов — по галочке.

> **Как понять, что у вас эта проблема.** Вы восстановили запись ShadowPlay (две дорожки звука) через untrunc, и он написал
> `duplicate codecs found, but no (simple) track order found` и `pruned empty 'mp4a' track`; в итоговом видео одна
> дорожка звука почти вдвое длиннее картинки (ПК и микрофон чередуются кусками по ~1 с), а вторая пустая.
> Именно это программа и разделяет.


Разделяет **звук с ПК и микрофон**, которые смешались в один аудиопоток после восстановления повреждённой
записи NVIDIA ShadowPlay (например, программой untrunc).

**Проблема.** Вы пишете ShadowPlay с раздельными дорожками (игра + микрофон). Запись повреждается. После
восстановления картинка есть, но звук вдвое длиннее видео, на одной дорожке по очереди играют ~1 секунда
ПК, ~1 секунда микрофон, а вторая дорожка пустая.

**Что делает программа.** Находит строгое расписание кусков по ~1 секунде и **пересобирает две дорожки из
исходных AAC-пакетов: без перекодирования, без потери качества, без нейросетей**. Каждая дорожка — просто её
собственные куски подряд: ничего не вставляется и не сдвигается.

**Как пользоваться (Windows).**
1. Скачайте `ShadowPlayTrackSplitter.exe` в разделе [Releases](../../releases).
2. Нужен [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) (сборка essentials): положите `ffmpeg.exe` рядом с
   программой, добавьте в PATH или выберите в настройках. Если ffmpeg не найден, программа скачает его сама в
   `Документы\ShadowPlay Track Splitter\ffmpeg`.
3. Запустите, выберите восстановленное видео, нажмите **«Разделить дорожки»**.
4. Рядом с видео появятся `*_fixed.mp4` (две дорожки), `*_track1_PC.m4a`, `*_track2_MIC.m4a`, `*_report.txt`.

**Режим «Достать дорожки».** Если видео целое и в нём уже есть несколько дорожек (ПК + микрофон), программа
оставит в видео одну из них, а остальные сохранит отдельными аудиофайлами, без перекодирования.

**Важно.** Если пишет `moov atom not found`, это исходная повреждённая запись: у неё нет индекса, и её не
читает ни одна программа. Сначала восстановите видео (например, untrunc), потом откройте здесь
**восстановленный** файл.

Если ПК и микрофон оказались наоборот, включите **«Поменять дорожки местами»**. Если звук всё сильнее
отстаёт от картинки к концу, включите **«Растянуть видео под длину звука»**.

**Автор:** kevin, разработано совместно с kloudi (Claude, ИИ-ассистент Anthropic).

**Статус.** Проверено на одной реальной записи и на синтетических тестах. На других записях расписание может
быть иным: если что-то не так, создайте issue и приложите `*_report.txt` (и `*_features.npz`, если запускали
с `--save-features`).
