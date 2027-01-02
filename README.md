# M.A.V.I.S.

**Mini Assistant for Viewing Intelligent Sessions**: a tiny ESP32-S3 desk assistant that tracks your Claude Code limits and tells you when Claude needs you.

![Simulated screens with sample data](docs/preview.png)

*Simulated screens with sample data. The display is in Vietnamese by default and can be switched to English in settings.*

## Features

- **Usage limits**: 5-hour and weekly usage, with time left until each reset. The white marker shows how much of the window has passed; if the bar is ahead of it, you are using your limit faster than an even pace.
- **Forecast**: at your average pace since the window started, when each limit will run out, or that you have enough until it resets. The dim part of the bar shows the projected usage at reset. This is an estimate, and it needs the first 5% of a window before it appears.
- **Current work**: up to four Claude Code sessions with their state, current action, and plan progress
- **Several sessions at once**: the home page lists two active sessions and counts them all; the jobs page shows up to four
- **Sub agents**: how many are running, shown as small helpers under the mascot; open a session to see what up to three of them are doing
- **Background commands**: a session stays "working" until its background commands finish. Dev servers, and commands that run over 10 minutes without new output, are not counted.
- **Alerts**: on-screen notice when Claude needs you, when a job finishes, when usage reaches 80% or 95%, and once per window when a limit is on course to run out early. The RGB LED blinks amber while Claude is waiting and pulses green when a job is done. With voice set up, Mavis says a short line when a job finishes ("The work is done, sir.") instead of chiming.
- **Sounds**: a different chime for "Claude needs you", "job done", and "limit running low", with volume control and quiet hours from 22:00 to 07:00
- **Mascot**: its face follows the current state
- **Voice questions (optional)**: say "Mavis" followed by your question, or tap the mascot, and ask in English or Vietnamese about your limits, running sessions, one session by name, or the date and time. These are answered on your PC and use no Claude tokens. Any other question goes to Claude Haiku through your signed-in Claude plan: it uses a little of your limit, and stops when less than 10% of the 5-hour or 5% of the weekly window is left. Haiku can only talk; it cannot open files or run commands. Speech is recognized on your PC, so only the text of such a question is sent, plus a screenshot when you ask about your screen. Haiku answers in the language you asked in, English or Vietnamese; the built-in answers stay in English. Both are in the manner of a butler.
- **Exact arithmetic**: "4729 times 863", "15% của 2 triệu 350 nghìn", then "chia cho 3". Your PC calculates it, and the screen shows the sum so you can see it was heard correctly. For a worded problem Claude Haiku only writes the expression.
- **PC volume and brightness by voice**: "Mavis, turn it down", "volume 50", "mute", "brighter", "tăng độ sáng", "âm lượng 30". This changes the default sound output of your computer and every screen that allows it (built-in, or external with DDC/CI on). For Mavis's own speaker and display say "your volume", "speak up", "dim your screen" or "nói nhỏ lại". Clear commands are understood on your PC with no tokens used; badly misheard ones go to Claude Haiku, which may only pick the setting and the level.
- **YouTube by voice**: "Mavis, open YouTube", "play Shape of You", "mở bài Lạc Trôi", "next song", "bài trước", "tạm dừng", "phát tiếp". It opens in Chrome and brings it to the front (your default browser if Chrome is not installed), plays the first video YouTube finds, and carries on with similar songs. Song titles are mended by Claude Haiku when your limits allow. Next, previous, pause and resume use the Windows media controls, so they also reach other players shown there. Whatever is playing is paused while you talk to Mavis.
- **Ask about your screen**: "Mavis, what's on my screen?", "explain this error", "màn hình đang hiển thị gì", "both screens" for all of them. It takes one screenshot of the screen you are working on and asks Claude Haiku about it. You can ask more about the same picture within 5 seconds.
- **Aquarium**: "Mavis, aquarium mode" or "chuyển sang chế độ hồ cá" turns the display into a small fish tank. Tap near the surface to feed the fish, tap the water to startle them, swipe to change the look. Alerts, reminders and voice still appear on top. "Feed the fish" works too; "thoát hồ cá", "exit the aquarium" or the BOOT button goes back.
- **Open apps by voice**: "Mavis, open VS Code", "mở Word", "bật Zalo lên". An app that is already open comes to the front instead. Only the apps listed in `bridge/apps.py` can be opened, and Mavis never closes one.
- **Open a project in VS Code**: "Mavis, open project Nexus", "mở dự án Nexus". Mavis always asks first, shows the folder on the display, and opens it in a new window only after a yes. List the folders that hold your projects in `.voice/projects.json`, for example `["D:/Work", "D:/Study"]`.
- **PC screens and sleep by voice**: "Mavis, sleep the screen", "on the screen", "tắt màn hình", "mở màn hình", "put the computer to sleep". The screens are covered in black at their lowest brightness rather than powered off, because many laptops fall asleep with the screen and Mavis could no longer hear you. This lasts up to three hours; any key or mouse movement ends it. Before sleep it asks you to confirm. Mavis runs on the PC, so it cannot wake it from sleep.
- **Schedule and reminders (optional)**: with a [Nexus](https://www.nexusworkspace.id.vn) key, the home page lists the next three tasks while Claude is idle. When a task is due it chimes, shows the task, and says so, with a button to be reminded again in 10 minutes (three times at most). Ask "What do I have today?", "What's due tomorrow?" or "What's next?". Reminder times and quiet hours follow your Nexus settings. Mavis can read the schedule but not change it.
- **Spoken answers (optional)**: a synthetic butler voice reads each answer through the speaker. Tap to stop it. It stays silent during quiet hours.
- **Panasonic air conditioner by voice (optional)**: "Mavis, turn on the AC", "set the AC to 26", "is the AC on?", "tắt máy lạnh". Only 20 to 30 degrees are accepted, and Mavis asks again when it is not sure what it heard.
- **Touch settings**: brightness, volume, LED, spoken answers, calling by name, quiet hours, screen flip, language (Vietnamese or English), and usage refresh

## Hardware

LCDWIKI **ES3C28P**: ESP32-S3 N16R8 (16 MB flash, 8 MB PSRAM), 2.8" 320×240 ILI9341V display, FT6336G capacitive touch, ES8311 audio codec.

Sound needs a small speaker on the board's 1.25 mm 2-pin **speaker** socket (4 Ω, 2 W max). The battery socket looks the same, so check the label and unplug USB first.

| Function | GPIO |
| --- | --- |
| LCD CS / DC / MOSI / SCK / MISO / backlight | 10 / 46 / 11 / 12 / 13 / 45 |
| Touch SDA / SCL / RST / INT | 16 / 15 / 18 / 17 |
| I2S MCLK / BCLK / LRCK / DOUT / DIN (mic) | 4 / 5 / 7 / 8 / 6 |
| Amplifier enable (active low) | 1 |
| RGB LED / BOOT button | 42 / 0 |

## How it works

```text
Claude Code ──► bridge/mavis.py (Python on your PC) ──USB or Wi-Fi──► ESP32-S3
```

| Data | Source |
| --- | --- |
| Usage limits | `claude -p "/usage"`, every 2 minutes, without calling a model. If a call ever does reach a model, the bridge stops polling. |
| Schedule | `GET /api/device/tasks` on Nexus, every 15 minutes while you use the PC, before each reminder, and when you ask. The last copy is kept, so reminders work offline. |
| Sessions | Read-only access to `~/.claude/sessions` and the session transcripts |

## Quick start

You need Windows, Python 3.10+, [PlatformIO](https://platformio.org/install/cli), and Claude Code signed in with a subscription.

```powershell
pip install -r bridge/requirements.txt
python -m platformio run -t upload
python bridge/mavis.py
```

`python bridge/mavis.py --dry-run` prints the data without a board. Double-clicking `start-mavis.bat` also starts the bridge.

### Start with Windows

```powershell
pwsh -NoProfile -File tools/install-autostart.ps1
```

This adds a `MAVIS` shortcut to your Startup folder and starts the bridge hidden. Delete the shortcut (`Win+R`, `shell:startup`) to turn it off. The log is `bridge/mavis.log`. Mavis greets you once when you sign in or wake the laptop; during quiet hours the greeting is only shown.

### Wi-Fi (optional)

The board can talk to your PC over Wi-Fi, so it only needs a USB charger. The PC must be on, running the bridge, and on the same network.

1. Plug the board into the PC once with the bridge running. The bridge gives it a private key over USB (needs Python 3.13+ on the PC).
2. On the board, tap **Nối Wi-Fi** on the home page, or **Wi-Fi** in settings. Pick a network and type the password, or tap **Dùng điện thoại** and scan the code to type it on your phone.
3. When it says **Đã nối không dây**, move the board to a charger. USB is used first whenever it is plugged in.

Only 2.4 GHz networks with a normal password (WPA2/WPA3) or no password work. Networks that need an account or a login page, and networks that stop devices from seeing each other (common at schools and cafés), do not.

### Voice (optional)

Needs about 7 GB of disk space while installing. An NVIDIA GPU is recommended; without one it falls back to the CPU and is slower.

```powershell
python -m venv .voice/env
.voice/env/Scripts/python -m pip install faster-whisper transformers torch nvidia-cublas-cu12 nvidia-cudnn-cu12 pyserial psutil
.voice/env/Scripts/hf download openai/whisper-large-v3-turbo --local-dir .voice/whisper-turbo
.voice/env/Scripts/ct2-transformers-converter --model .voice/whisper-turbo --output_dir .voice/whisper-turbo-ct2 --quantization float16 --copy_files tokenizer.json preprocessor_config.json
```

With calling by name ("Gọi tên") on, the model stays loaded and takes about 1 GB of GPU memory. With it off, the model loads on the first question and is unloaded after 10 minutes without one. `tools/voice_test.py` measures how well the microphone and the model understand you; add `--wake` to test calling the name.

### Spoken answers (optional)

Needs an [ElevenLabs](https://elevenlabs.io) account; the free plan works with a voice you designed yourself, but not with library voices.

1. Design a voice in ElevenLabs and put its ID in `VOICE` in `bridge/speech.py`.
2. Create an API key with only **Text to Speech** access and a credit limit.
3. Run `python tools/eleven_voice.py` and paste the key when asked. It is stored encrypted for your Windows account.

An answer costs about half a credit per character, and repeated sentences are reused from `.voice/said`. The 12 lines for finished jobs are created once, on first use, and kept in `.voice/lines`; edit them in `bridge/butler.py`. If a line cannot be spoken within 4 seconds, the board chimes. Speech starts 1.5 to 3 seconds after the text. Without a key, a network connection, or credits, you still get the text.

### Schedule from Nexus (optional)

Only the owner account of a Nexus deployment can create a key.

1. In Nexus, open **Cài đặt → Tài khoản → Mavis**, choose **Kết nối**, and copy the key.
2. Run `python tools/nexus_key.py` and paste it when asked. It is stored encrypted for your Windows account.

To disconnect, choose **Ngắt kết nối** in Nexus. For another Nexus address, set `MAVIS_NEXUS_URL`. Reminders need the PC on and the board plugged in.

### Panasonic air conditioner (optional)

For units that already work in the Panasonic Comfort Cloud app. This uses the unofficial [aio-panasonic-comfort-cloud](https://github.com/sockless-coding/aio-panasonic-comfort-cloud) library, so a change at Panasonic can break it.

1. Install it in its own folder, with the same Python that runs the bridge:

   ```powershell
   python -m venv .climate/env
   .climate/env/Scripts/python -m pip install aio-panasonic-comfort-cloud==2026.11.0
   ```

2. Sign in the same way as in the app: `python tools/panasonic_login.py` for email and password, or add `--apple` for Apple. The password is never saved. The session is stored encrypted for your Windows account.

## Controls

| Action | Result |
| --- | --- |
| Tap a tab, swipe sideways, or press BOOT | Change page |
| Say "Mavis, what is Nexus doing?" | Answers at once |
| Say "Mavis" | It asks what you need, then listens |
| Say "Mavis, remember that my exam is on Friday" | It keeps the note until you say "forget about my exam" |
| Say "Mavis, what did I ask you yesterday?" | It looks through the last 7 days |
| Say "Mavis, forget everything" twice | Erases all notes and past questions |
| Say "Mavis, set the volume to 50" or "Mavis, dim the screen" | Changes it on your computer |
| Say "Mavis, play Shape of You" or "Mavis, next song" | Plays it on YouTube, or changes the song |
| Ask again within 5 seconds of an answer | No name needed, up to six times in a row |
| Tap the mascot | Ask a question; tap again to cancel, or to stop a spoken answer |
| Tap "Nhắc lại sau 10 phút" on a reminder | It comes back in 10 minutes |
| Tap a session | Open its details |

## Troubleshooting

- **Upload fails or the port is busy**: only one program can use the USB port. End the `pythonw.exe` process running `mavis.py` in Task Manager, then upload again.
- **Colors look inverted or swapped**: change `LCD_INVERT` or `LCD_RGB_ORDER` in `src/config.h`.
- **No sound**: check that volume is not "Tắt" and that it is not quiet hours. "Lỗi" means the audio codec was not found.
- **"Chưa nối với máy tính" (not connected)**: check the USB cable or Wi-Fi, and that the bridge is running.
- **"Chưa thấy máy tính" (PC not found) after joining Wi-Fi**: the PC must be on the same network. The board listens on TCP 47820 and UDP 47821; the PC opens the connection, so it needs no incoming firewall rule.

## Privacy and limitations

- Session names and activity go to the board over the USB cable or your local Wi-Fi. If spoken answers are set up, the text of each answer, including plain-ASCII session names, is sent to ElevenLabs. Names with Vietnamese letters, file names, and commands are not. Apart from this, the questions below, song searches, and reading your schedule from Nexus, the bridge makes no network requests. The `claude` command contacts Anthropic to read your usage.
- Over Wi-Fi everything, including microphone audio, is encrypted (TLS 1.2) with a random key shared once over USB; a device without the key cannot connect. The PC keeps the key encrypted for your Windows account in `.voice/wifi.key`. The board keeps the key and the Wi-Fi password in its flash **unencrypted**, so someone holding the board could read them. Tap **Quên mạng này** before giving it away.
- A question Mavis cannot answer from its own data is sent as text to Claude Haiku, with the date, time, and up to eight recent questions. That includes any session name you say in it. Audio is never sent.
- Questions, answers, and notes are kept as plain text in `.voice/memory.json` on your PC: questions and answers for 7 days, notes until you have them forgotten. Your notes are sent to Haiku when a question mentions you ("my", "I"), and matching past questions when you ask about earlier conversations. Do not have it remember passwords.
- With calling by name on (the default once voice is set up), the microphone is always open and all speech near the board is transcribed on your PC to look for the name. The microphone icon next to the clock is teal while it is open. Sentences without the name are discarded and never logged. The exception is the 5 seconds after an answer: a sentence started then is treated as a possible follow-up question, and its text goes to Claude Haiku if Mavis cannot answer it itself. Haiku ignores it if it does not seem meant for Mavis. Saying "thank you" or tapping the answer ends this early. Turn it off with "Gọi tên" in settings; the microphone then opens only when you tap the mascot (icon and LED turn red).
- Task titles from Nexus are kept as plain text in `.voice/nexus.json`. They are sent to Claude Haiku only when a question mentions your schedule and Mavis cannot answer it itself. ElevenLabs gets the spoken sentence: a title without Vietnamese letters is in it, others are called "a task".
- When you call Mavis by name (or tap the mascot) and ask about your screen, a screenshot of that screen, with everything visible on it, is sent to Claude Haiku. The board shows "Đang xem màn hình..." first; tap it to stop. It never looks on its own or for a sentence without the name. The picture is not saved to disk, and the answer is not kept in memory.json.
- When you ask for a song, its name is sent to YouTube to search. This reads YouTube's ordinary results page, so a change there can break it.
- Audio stays in memory on your PC and is not saved, except by `tools/voice_test.py`, which keeps its clips in `.voice/test`.
- Session files are an internal Claude Code format and may change in any update.
- Only Claude Code sessions on this PC appear, not claude.ai chats or cloud sessions.
- Tested only on Windows 11.
- Air conditioner commands go from your PC to Panasonic's servers. They are understood on your PC, and Claude Haiku can never send one.

## Development

```powershell
python -m unittest discover -s bridge
python tools/make_fonts.py                        # regenerate src/fonts.h
python tools/make_preview.py docs/preview.png     # needs Pillow
```

## License

Code: [MIT](LICENSE). Embedded glyphs: Cascadia Mono, under [its own license](licenses/CascadiaMono.txt).

This is an independent project, not affiliated with or endorsed by Anthropic. Claude is a trademark of Anthropic.
