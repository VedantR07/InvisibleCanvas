# Invisible Canvas

A vision-based spatial interaction platform. A laptop, a USB webcam and a projector turn an ordinary surface into an interactive digital workspace, with no touchscreen.

**Start with [brain.md](brain.md).** It holds the project's architecture, decisions, roadmap, current phase and test results.

## Setup (Windows)

Requires Python 3.12 (64-bit).

```
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
```

Exact versions are in `requirements.lock` (`pip install -r requirements.lock`). The only OpenCV wheel is
`opencv-contrib-python` (MediaPipe needs it); never install `opencv-python` next to it.

The fingertip cursor (Phase 1D) also needs the MediaPipe hand model, downloaded once into `models/`
(not committed; its SHA-256 is checked when it is loaded, see brain.md D33):

```
mkdir models
curl.exe -L -o models\hand_landmarker.task https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task
```

## Commands

```
python -m invisible_canvas devices        # hardware diagnostics: displays, projector, cameras
python -m invisible_canvas projector      # alignment pattern on the projector
python -m invisible_canvas camera         # live feed, fps, saturation; --preview: large view; --seconds 60: report
python -m invisible_canvas latency        # display -> camera latency
python -m invisible_canvas calibrate      # automatic four-point calibration (--manual: click the corners)
python -m invisible_canvas validate       # held-out accuracy test, automatic (--manual: click the targets)
python -m invisible_canvas repeatability  # corner variation over recent calibrations of one method
python -m invisible_canvas mapdemo        # hover in the camera view -> crosshair on the surface
python -m invisible_canvas cursor         # index-fingertip cursor on the projection (--accuracy: 9-target test)
python -m invisible_canvas detect         # cross-detector diagnostic (read-only)
python -m invisible_canvas setupcheck     # repeated automatic setup checks (read-only)
python -m invisible_canvas gestures       # Phase 2: guided recording, pointing vs not (G1'; --angles: G1'',
                                          #          --video: save the camera video for replay; --busy --light ab: G8)
python -m invisible_canvas home           # the home screen (D82): clock, date, temperature, the apps; point
                                          #          at an app and hold (or Enter / 1: Invisible Canvas, 2: AI
                                          #          Learning) to open it; Esc in the app comes back; also
                                          #          "Invisible Canvas.bat"
python -m invisible_canvas browser        # D100: Invisible Canvas's own browser on the laptop (--profile
                                          #          personal|guest, --layout full|window|split, --url); the
                                          #          home screen's Astraa tile (3) opens it too
python -m invisible_canvas learn          # AI Learning (brain.md §9.20), phase 1: the learning blackboard;
                                          #          --new: a new board, --project ID: a given one; c or
                                          #          CHECK SETUP (held 2 s) checks the setup (D87)
python -m invisible_canvas draw           # Phase 2: index finger = use the tool (pen / eraser / move),
                                          #          open hand or fist = cursor; hold on a button 1 s to press;
                                          #          a stroke stops at the toolbar; a slashed ring = not drawing:
                                          #          open the hand, then point again (D56); if the projector or
                                          #          camera is moved, it recalibrates by itself (D58: keep clear)
                                          #          the hand is lit plain white, with a ring cursor, so writing
                                          #          already on the wall does not fall on it (D50; on by default
                                          #          since D69, --no-light for a session without it); the l key
                                          #          switches it on / off during a session (D68); it fits the
                                          #          hand's own shape, and [ / ] make it tighter / looser (D70);
                                          #          D109: it covers where a moving hand will be (each point its
                                          #          own way, wider the faster it moves), still as tight when still;
                                          #          the same light in every app (home, AI Learning, Astraa, Virtual
                                          #          Lab, Document Studio)
python -m invisible_canvas replay DIR     # Phase 2: replay a `gestures --video` recording offline (D48)
python -m invisible_canvas draw          # with the AI (on by default, D57; `draw --no-ai` for a session
                                          #          without it): SELECT a loop around writing, AI button -> the AI
                                          #          summarizes / explains / ... / explores the topic (EXPLORE:
                                          #          background, key facts, a connected concept; D54).
                                          #          Free and offline by default:
                                          #          Ollama + `ollama pull qwen3-vl:8b-instruct` (D52). Optional paid
                                          #          backend: [ai] backend = "claude" + `pip install -e .[ai]`.
python -m invisible_canvas draw --resume  # continue the newest board: all its pages and the open document
                                          #          (--load FILE: a given board-*.json or canvas-*.json)
python -m pytest                          # unit tests
```

## The home screen (`home`, D82)

Double-click **Invisible Canvas.bat** in this folder (or run `python -m invisible_canvas home`). The projector shows a smart-board home screen: a plain off-white screen with a dark clock and the apps' own icons (D103, D108: a board and pen on blue, a graduation cap on amber, Astraa's A and its ring on navy, a gear on graphite,
a flask on teal, a page and its highlighter on red; or your own image, `[home] wallpaper`, with white text), the clock and date from this laptop, the temperature of `[home] place` (Raipur) from Open-Meteo (free, no account; only the place's coordinates are sent, every 15 minutes; without internet the temperature is simply not shown; `[home] weather = false` turns it off), and one app, **Invisible Canvas**. Point at the app and hold for a second (as a toolbar button), press Enter on the laptop, or click it: the app opens and runs exactly as `draw` (its setup check first). Esc in the app saves and comes back to the home screen; Esc on the home screen closes everything. **Start it before the audience arrives (D83):** the camera opens and the setup check (the markers, and a recalibration if something moved) runs once, before the home screen appears; after that the app opens in about a second, with no markers. If the projector or camera is moved while the home screen is shown, press `c` on the laptop to check the setup again. Nothing else is on the wall (D84); whether the camera, the AI (Ollama) and the microphone are ready is shown in the camera window on the laptop. The laptop's camera window always shows the live camera (D85); if the setup check failed it says SETUP CHECK FAILED (the reason is in the terminal): keep the projection clear and press `c`, or close with Esc and run `calibrate`. The camera picture looks dark around the projection on purpose: its exposure is fixed low so the projection is not washed out. Options passed on to the app: `--mic`, `--no-ai`, `--no-voice`, `--no-light`, `--resume`.

## AI Learning (`learn`, brain.md §9.20)

The second app on the home screen, beside Invisible Canvas: a white learning board (D91, the user's picture) in a white frame (D95). Write a topic or a question
on the board (or loop SELECT round part of it) and choose one of the **three modes** at the right of the bottom row
(D89); the first one reads the board with the local AI (or press **UNDERSTAND** in the top bar to read new writing):

- **AI CORE CONCEPTS**: the essentials, short: full form, definition, purpose, uses, 3-4 key points, one example (with
  code where the subject has code), a small step diagram only when it helps. A few seconds.
- **DEEP LEARNING**: a full lesson planned for the subject (6-9 sections, beginner to advanced: headings,
  paragraphs, points, code, formulas, worked examples, step diagrams), shown section by section as the AI writes it
  (the first after ~10-15 s; a whole lesson ~1-2 min); scroll with the arrows (hold them to keep scrolling).
- **PRACTICE**: EASY / MEDIUM / HARD sets of 5 questions (3 multiple choice, 1 short answer, 1 practical); hold an
  option to answer (marked at once, with the reason), or TYPE MY ANSWER on the laptop keyboard (Enter sends, Esc
  cancels; marked by the AI with the correct answer, the mistakes and what to revise); NEXT QUESTION, NEW SET.

**Wrong reading?** The AI panel shows what was read from the board, the AI's other readings as buttons and **Type it** (type the topic on the laptop, Enter): one press starts the right topic (D92). For a topic newer than the AI's knowledge (a new phone, a recent event) it says so in an amber box. The lesson sheet shows the mode at the right of the board; press the mode on show again to fold it away. **Scroll it with two fingers (D90):** hold the index and middle fingers up and apart (a V, ring and little finger curled) over the sheet and move the hand up or down: the content follows, as on a phone (a V never presses a button; two fingers held together read as pointing). The arrows still work. The topic
and every mode's content stay when you switch modes, and are saved with the board (`lesson.json`). Drawing goes on
while the AI writes. Everything runs on the laptop's own AI (Ollama, free); `learn --no-ai` (or `home --no-ai`) for
the board alone.

The board: PEN (dark blue; COLOUR opens dark blue, red, blue, green, purple and orange), SIZE, ERASER, SELECT (UNDO right after it deselects),
UNDO, REDO, CLEAR (hold 2 s); the menu button folds the sidebar away; RECENT lists the boards (each one a learning
project in `data/learning/projects/<id>/`, saved a few seconds after every change, when another is opened and on
exit), NEW BOARD starts one; HOME (top right, or Esc) goes back to the home screen. Keys: `z` undo, `y` redo, `s`
save, `c` check the setup. If the projector or camera is moved, the setup is checked again by itself, but only where
the room's light lets the camera see the board's edges: AI Learning tests this at its start and says on the laptop
whether move detection is on (D91c; with the room light on it usually is not). Hold **Check Setup** (2 s: a 4-s
countdown, step out of the picture) or press `c` after a move. **RECENT** lists the boards as "Board n - topic"; hold the **x** of a row for 2 s to
delete that board (it is moved to `data/learning/trash/`, so it can be brought back by hand).

**Invisible Canvas has the same HOME button (D88)** at its top right: hold it 1 s to save and go back to the home
screen (as Esc); it hides while the AI, PAGES or voice panel is open there.

## Astraa, the built-in browser (D100, D102)

Invisible Canvas has its own browser, **Astraa**: Chromium through Qt WebEngine (PySide6), with its own profiles and
data. The laptop's Chrome is never started, controlled or read.

- **From the home screen**: the **Astraa** tile (key **3** on the laptop) opens it and shows it on the whole
  board; **W** (from any screen) or holding **Board** on the wall brings the board back; the app underneath keeps
  running, nothing drawn meanwhile.
- **By hand on the wall (D101)**: the page fills the wall above a dock, one page pixel to one wall pixel.
  - **Hold still** on a link, a button or a video for about a second: it is clicked (once; move the hand away
    before the next). The ring fills while you hold.
  - **Two fingers apart (a V)** drag the page up and down, as in AI Learning; the box under the hand scrolls
    (a list inside a page, a YouTube comment area), else the page.
  - **The dock** (held, as every button): Back, Forward, Reload, Home, the address (held: type an address or a
    search), the **mic** (D103: say what to search for), the keyboard, the tabs (switch, close, new), zoom - / +,
    **Board**.
  - **The wall keyboard** opens when you tap a text box (a search box, YouTube's search, a form); hold a key for
    about half a second; Backspace repeats while held; what you type shows above the keys (a password as dots).
  - **Copied** (D108), under what you type: the last texts copied on the laptop (Ctrl+C anywhere, Document Studio's
    Copy) while Astraa runs; hold one to paste it into the text box (or the address). Kept in memory only, never on
    disk; a password manager's copies are never kept; in a password box they show only as "Copied 1, 2..."
  - The laptop's mouse and keyboard keep working at the same time; nothing moves the laptop's mouse pointer.
- **On its own**: `python -m invisible_canvas browser` (`--profile personal|guest`, `--layout full|window|split`,
  `--url ADDRESS`). Install: `pip install -e .[browser]` (PySide6 6.12, tested).
- **The look (D101)**: the tabs on top as in Chrome and Edge (**+** right after them), one clean bar under them:
  Back, Forward, Reload, Home, the address bar (an address opens with https://, words are searched), the star
  (bookmark), Split screen, Full screen, the profile (Personal / Guest), **...** (new tab, bookmarks, history,
  zoom, settings), Close. Ctrl+T, Ctrl+W, Ctrl+L, Alt+Left / Right, F5, F11, Ctrl+D, Ctrl+H work too.
- **The start page (D102)**: a new tab (and the home page, unless Settings chooses another) shows the Astraa name
  and mark, a wide search box (an address or words to search) and up to 8 tiles: your bookmarks, then the sites you
  visit, the most and the most recent first (a visit a week old counts half), then Wikipedia, YouTube, Khan
  Academy, NCERT and Google. Each tile shows **the site's own logo**: kept when you open the site, or asked once of
  the site itself (its home page's icon, else its favicon; nothing goes to Google or any other service, no cookie is
  sent, certificates are always checked). A site that refuses keeps its coloured letter until you open it in Astraa
  (NCERT does: its certificate chain is incomplete for anything but a browser). Personal keeps the logos in its
  folder (`Personal\icons`); Guest keeps them in memory only. The **wallpaper** is chosen in Settings > Astraa.
- **The mic (D103)**: press the mic (in the start page's search box, beside the address bar on the laptop, Ctrl+M,
  or on the wall's dock) and say what to look for ("photosynthesis", "search for the water cycle", "YouTube dot
  com"): when you pause, it is searched, or opened if it is an address. The words come from voice writing's own
  recognizer on this laptop (faster-whisper `base.en`: English, free, offline; nothing is sent anywhere), from the
  `[voice] device` microphone, else Windows' default one. It listens once: it stops after what you said, after 8 s
  of silence, or when you press the mic again. The mic turns red while it listens.
- **Personal** keeps its sign-ins (cookies, session cookies too), site data, bookmarks, history and open tabs in
  `%LOCALAPPDATA%\InvisibleCanvas\Browser\Personal`. **Guest** is off the record: nothing is written, everything
  is gone when it closes; it never sees Personal's cookies, and Personal never sees Guest's. Switching profile
  opens the other profile's window and closes this one (leaving Guest asks first); Settings chooses which one starts.
- **Safety**: https by default (http only when typed in full, or for this laptop and the local network, then marked
  "Not secure"); an invalid certificate is refused; a site's camera, microphone, screen, location, notifications,
  clipboard and fonts are refused (the camera is Invisible Canvas's); popups only from a click; each download is
  asked for and saved in Downloads; programs and scripts (.exe, .msi, .bat, .ps1, .js, ...) are refused; no password
  is ever saved.
- **Split screen** (**B** on the laptop from any screen, or the browser's Split button): the laptop's screen in two
  halves, the browser on the left, Invisible Canvas's laptop window on the right showing the wall as it is, the
  camera and the status. **B** again, the browser's Split / Full screen, or closing the browser ends it. The
  projector keeps the board full screen: its window, the calibration and the camera are never touched.
- **Limits**: Google's sign-in page opens, but Google may refuse to sign in inside an embedded browser ("This
  browser or app may not be secure"); nothing hides the browser from Google, so use the laptop's own Chrome for that
  if it happens. Videos in H.264 / AAC (some MP4 files and sites) do not play (Qt's free build); YouTube's usual VP9
  / AV1 does. Sites that need DRM (Netflix and similar) do not play. Closing it takes a few seconds in the background
  (its data is written first; if Qt's own shutdown hangs, as it sometimes does after Google's pages, the program is
  ended after 6 s).

## Virtual Lab (D104-D106)

A separate application: **Explore 3D models, perform virtual experiments, and learn with AI.** The fifth app on the
home screen (a flask; key **5** on the laptop), or alone: `python -m invisible_canvas virtual-lab`. Its own screens
and state; **Home** (top right) comes back to the home screen. It uses the home screen's camera, checked setup, hand
tracking and light on the hand: nothing of Invisible Canvas or AI Learning is changed.

- **Install** (once): `pip install -e .[vlab]` (moderngl: OpenGL, free), then
  `python -m invisible_canvas virtual-lab --build-models`: downloads BodyParts3D's mesh archive (62 MB, resumed if the
  connection drops; or `--zip` / `--parts` for files already downloaded) and makes the body models in `models/vlab/`
  (the heart, brain, lungs, digestive and urinary systems, eye and skeleton: about 15 s), and fetches the seven
  molecules from PubChem (public domain). The models made in code need nothing. A model not built yet shows a grey
  card saying so. (`--build-heart` makes the heart alone, again.)
- **Its home**: four subjects as tabs (Tab on the laptop: the next one), their models six to a page (the arrows at the
  right turn the page). 45 models, every one animated (D106 added the experiments marked *new*):
  - **Biology** (BodyParts3D, real adult anatomy from scans): the **Human Heart** beating (the atria, then the
    ventricles; oxygen-poor blood, blue, through the right side, oxygen-rich, red, through the left; it opens with the
    chambers see-through); the **Human Brain** (its lobes drawn apart and back); **Lungs and Breathing** (the airways
    and the lungs' arteries and veins inside an outline of each lung, breathing with the diaphragm: BodyParts3D has no
    lung surface, so the outline is drawn round the airways and vessels and is labelled as an outline); the
    **Digestive System** (a mouthful of food from the oesophagus to the rectum; the organ it is in turns see-through);
    the **Urinary System** (urine down the ureters, the bladder filling); the **Human Eye** (light bent by the cornea
    and the lens onto the back of the eye); the **Human Skeleton** (turning); *new*: **Cell Division (Mitosis)**, from
    interphase to two daughter cells.
  - **Physics and Earth**: the Solar System, Earth's Seasons, Earth's Layers, the Atom (carbon), a Simple Pendulum,
    a DC Electric Motor, an AC Generator; *new*, each moved by its equations with its numbers in the caption:
    **Projectile Motion** (20 m/s at 30°, 45° and 60°: the paths kept to compare, the velocity's parts as arrows),
    **Free Fall: Air and Vacuum** (a ball and a feather; flash photos every 0.05 s), **Circular Motion** (the
    string then cut: the ball goes straight on), **Spring Oscillation (SHM)** (the mass draws its own graph),
    **Newton's Cradle** (one ball, then two), **Inclined Plane: Forces** (weight, normal force, friction, net force),
    **Transverse and Longitudinal Waves**, **Light through a Prism** (Snell's law at each face; the colours' spread
    drawn 5 times wider than real glass, said on the screen), **Simple Electric Circuit** (the switch, the electrons,
    the current).
  - **Chemistry**: water, carbon dioxide, methane, ammonia, ethanol, benzene and glucose (their real 3D shapes from
    PubChem, their outer atoms vibrating along their bonds), a salt crystal, diamond, graphite, the DNA double helix;
    *new*: **States of Matter** (the particles of a solid, a liquid and a gas), **Methane Burning** (bonds break,
    the atoms rearrange, new bonds form, energy comes out; every atom kept).
  - **Maths and engineering**: a cube, a square pyramid, a cylinder and a cone opening into their nets, a four-stroke
    engine, a gear train; *new*: **Sine Wave from a Circle**, **Conic Sections** (a plane tilting through a double
    cone: circle, ellipse, parabola, hyperbola).
- **A model**: a caption above it says what is happening now; **Pause / Play** and **Speed** (0.5x, 1x, 2x; space on
  the laptop pauses). The parts are listed at the right (up to 18).
- **The Human Heart** (D104): 15 parts: the four chambers, the four valves, the aorta, the pulmonary trunk, the two
  venae cavae, the pulmonary veins, the coronary arteries and the cardiac veins (and, since D105, the two blood flows).
  The same hand controls work on every model:
  - **Two fingers apart (a V)** drag it round (left / right turns it, up / down tips it).
  - **Hold one finger still** on a part for about a second: it is selected (it stays in colour, the rest fades, its
    name points at it, its card at the right says what it does). On the background: the selection is cleared.
    The part under a still finger is named.
  - **Hold a part's name** in the list at the right to select it (the small valves are easier this way).
  - **Zoom out / Zoom in / Reset view**; **See inside**: the chambers' walls see-through, to show the valves.
  - **Subjects** goes back to Virtual Lab's home. Keys: the arrows turn, + / - zoom, r resets, i sees inside, Esc back.
- Credit: "BodyParts3D, © The Database Center for Life Science, licensed under CC Attribution 4.0 International"
  (shown in the app and in `models/vlab/CREDITS.txt`); the molecules' shapes from PubChem (public domain). The fact
  cards are written in the code, not by an AI.
- **Not built yet** (next phases): the AI's explanations, Learn mode, voice commands, experiments and the quiz.

## Document Studio (D107, built in five phases)

A separate application: **Upload documents, explore concepts and learn with AI.** The sixth app on the home screen
(a page with a spark, on purple; key **6** on the laptop), or alone: `python -m invisible_canvas document-studio`.
**Home** (top right) comes back to the home screen. It uses the home screen's camera, checked setup, hand tracking
and light on the hand; nothing of the other apps is changed.

- **Phase 1 (built)**: laid out like a document app, in the product's light look: the AI tools down the left (Analyse,
  Summarise, Deep learning, Practice; the selection and Use selection), a grey desk in the middle with the page on it
  (or, for the dictation board, an exercise-book page: cream paper, blue lines, a red margin, today's date), Results at
  the right, and a floating toolbar under the page: Select, Pen, Eraser, Switch (the document or the dictation board:
  each kept as it was), Voice; Open file and Home at the top. Hold the hand on a button to press it, or on the laptop:
  Esc Home, Tab Switch, s / p / e the tools, v Voice, u Open file, 1-4 the AI tools, or click the projector's window.
- **Phase 2 (built): documents.** **Open file** (or o on the laptop) opens the Windows Open dialog on the laptop;
  the file opens in the background while a card says what is happening (or why it could not be opened, with Open
  another file and Back). PDF; Word (DOCX, DOC, RTF) and PowerPoint (PPTX, PPT) exported to PDF by the Microsoft Office
  installed on the laptop (read-only: the original is never changed; the PDF kept in `data/studio/converted/`, so
  opening it again is instant); text files (laid out in pages); pictures (PNG, JPG, BMP, TIFF). Scanned pages and
  pictures are read by Windows' own offline OCR (`pip install -e .[studio]`), so their words can be selected
  (phase 3); the sidebar's foot says whether the text is ready. On the desk the pages lie one under the other: **two
  fingers apart (a V)** move them up and down (and sideways when zoomed in); the page bar: previous / next page, the
  page number, zoom out / in, Fit width, **Documents** (the files opened this session: switch between them, each
  keeps its page and zoom). Keys: PgUp / PgDn, the arrows, Home / End, + / -, f, d. Drag-and-drop is not possible on
  the projector's windows.
- **Phase 3 (built): selecting and the AI.** With **Select**, draw round what you want with one finger (D108: a
  circle, any shape; the shape shows as you draw): exactly the words inside it are selected; round a picture or a
  diagram (few words inside): an area, sent as a picture to an AI that reads pictures; a line drawn along words: from
  the first to the last. (Holding a finger still no longer selects.) The selection shows at the left as a quote with its file and page, and a small bar beside it: Analyse,
  Summarise, Clear. **Analyse**, **Summarise** (Concise or Detailed), **Deep learning** and **Practice** (Easy,
  Medium, Hard; hold an option to answer a multiple-choice question, or Type answer on the laptop's keyboard and
  Enter: the AI marks it, says what was missing and what to revise; never "mastered" on one answer) read the
  selection, else the page shown, or **Whole document**. The answers appear at the right with headings and points;
  what the AI adds beyond the document is labelled so; earlier answers stay (the arrows), Copy puts one on the
  laptop's clipboard. **Cloud AI** (off at first, the user's choice): off, everything stays on the laptop (the local
  AI, Ollama); on, Gemini then Groq may read what you send (then the local AI if they fail); every answer says which
  AI wrote it and whether the content left the laptop.
- **Phase 4 (built): the dictation board, the pen and the eraser.** **Voice** opens the dictation board (the
  document stays as it was) and listens: say a sentence, pause, and it is written on the notebook's lines (voice
  writing's own offline recognizer, faster-whisper on the laptop: nothing is sent anywhere; the AI never touches what
  you dictate until you ask it to). The bar above the notebook says what is happening (Getting ready, Listening,
  Processing, Transcription complete, Paused, Microphone unavailable, Recognition error) with the microphone's level,
  and has **Start / Stop**, **Pause / Resume**, **Undo**, **Redo** and **Clear** (press it twice; Undo brings it all
  back). Voice writing's commands, said alone between pauses: "new line", "new paragraph", "full stop", "comma",
  "delete last word", "delete last sentence", "clear current line" (twice), "scratch that", "I mean ..." (replaces
  what was just said), "undo", "redo", "stop listening" / "resume listening", "delete selection". The microphone is
  `[voice] device` in the config, else Windows' default one. **Pen** writes with the pointing finger (as in Invisible
  Canvas) on the board (a blue ballpoint) and on a document's pages (a red pen: notes kept apart from the file, on the
  same words at any zoom; Undo on the page bar); **Eraser** rubs out only that writing, never the document or the
  dictated text. **Select** on the board: hold on a dictated word for its sentence, again for the paragraph; the bar
  beside it: Analyse, Summarise, **Delete**, Clear. The AI tools read the selected words, or the whole board (with a
  picture of it when there is handwriting). **Switch** keeps both: the document's page, zoom, selection and notes; the
  board's text, writing and selection (dictation stops when the board is left). Keys: z / y undo / redo, v Voice.
  Kept with the session (phase 5).
- **Phase 5 (built): questions, sessions, Find, better selecting and notes.**
  - **Ask** (the box at the foot of Results): type a question on the laptop and Enter, or press the mic and say it.
    The line above the box says what it is about: the answer on show (a follow-up: no need to select again; the AI
    is given the answer and the questions so far), or, once you select something else, turn the page or switch, what
    is selected now. Each answer says whether it comes **from the document** (or the board) or is **general
    knowledge**, kept apart under "Beyond the document".
  - **The session** stays on the laptop (`data/studio/session.json`) and comes back when Document Studio opens again:
    the dictation board, the AI's answers and questions, and the **recent documents** (on the empty page, and in
    Documents), each reopening at its page and zoom with its notes (only if the file has not changed since). **Clear
    session** (press it twice) forgets all of it and removes Document Studio's converted copies of Office files; your
    own files are never touched. Cloud AI always starts off.
  - **Find** (on the page bar, or / or Ctrl+F on the laptop): type a word or words in a row; every place on every
    page is marked, the view goes to each in turn (previous / next; Esc closes).
  - **Select by drawing** (D108): with Select, draw round words (on a page or on the board), or along them.
    **Smooth scrolling** (D108): the pages and the answers glide after two fingers, and a flick carries the pages on,
    slowing down; the next pages are drawn ahead. **Pen again** opens its inks: red, blue, green, black, and a see-through **marker** that
    highlights like a real one (the words stay readable); each workspace keeps its own.
- The AI (phase 3, the user's choice): the laptop's local AI first; a visible **Cloud AI** switch lets Gemini, then
  Groq, read the content, and every result says which AI answered and whether anything left the laptop.
- First drawn dark, as the prompt asked: on the wall in room light the dark panels and grey text nearly vanished, and
  it looked AI-made; redrawn light (the user's request), which reads clearly on the wall.

## Settings (D96)

The fourth app on the home screen (a gear; key **4** on the laptop). Point at a choice and hold, click it, or use the
keys (Tab: the next section; the arrows: the wallpaper pages; Esc: back to the home screen). Every choice is saved at
once in `data/settings.json` and used when the home screen and the apps open; a choice not made means what `.env` and
`config/default.toml` say.

- **Appearance:** Light or Dark. Dark makes the interface dark (the bars, the toolbar, the menus, Settings, the home
  screen); the boards you write on stay white, because the projector's light is what lets the camera find your hand.
- **Wallpaper** (the home screen): six mountain landscapes drawn by the app (Dawn peaks, Alpine day, Misty valley,
  Mountain lake, Sunset ridge, Night peaks), the plain screen, or your own pictures (put PNG or JPG files in
  `data\wallpapers`). The light landscapes keep their lower part pale, where the apps are pointed at.
- **Astraa** (D102): the wallpaper of the browser's start page: soft colours (Mint, the default, Sky, Peach,
  Lavender, Sand, Midnight), the plain screen, the six landscapes, or your own pictures (the same `data\wallpapers`).
  The next new tab shows it; the browser need not be restarted. Under them (D103): **Hold still to click on the
  wall**, 0.6, 0.8 (the default), 1 or 1.2 s.
- **AI:** Auto (Gemini, then Groq, then the local AI), Gemini only, Groq only or Local only; whether opened
  documents may go to the cloud AI; which keys are set (never the keys).
- **Home screen:** the weather on or off, a 24- or 12-hour clock, the place for the weather (typed on the laptop and
  looked up with Open-Meteo's free place search: only the name is sent).
- **Drawing:** Invisible Canvas's pen colour and width when it opens; how long to hold a button (0.6-1.5 s; Clear
  always 2 s).
- **System:** the camera, the local AI and the microphone, the keys, and CHECK THE SETUP AGAIN.

## The look: white, one accent (D95)

All three screens (the home screen, Invisible Canvas, AI Learning) share one look, chosen by the user from three
previews: white boards, off-white bars and thin grey lines, near-black text in Segoe UI, and one accent, a deep ink
blue (#1E4FA3), used only for what is in use (a light tint with the icon and label in ink blue), the one main action
(Understand), the selection and the hold-to-press progress. Green, red and amber keep meaning right, wrong and partly
right. No dark bars, gradients or glows; the AI panels are sections on hairlines, not boxed cards. Every button is
where it was. Because the whole projection is now bright, AI Learning's setup watch watches its outline, as
Invisible Canvas always has.

## The AI: Google Gemini first, then Groq, then the local model (D93, D94)

Every AI request of both apps (AI Learning's reading of the board and its three modes; Invisible Canvas's AI panel on
writing) goes through one provider (`ai/provider.py`), which asks, in order:
1. **Gemini** (`gemini-3.5-flash-lite`, Google's official SDK `google-genai`);
2. **Groq** (`openai/gpt-oss-120b`, Groq's official SDK `groq`), when Gemini cannot answer;
3. the **local model** (Ollama, `qwen3-vl:8b-instruct`), when neither can.

No internet, a timeout (15-30 s per request), an overloaded service, a used-up quota, a refused key or an unusable
answer: the next one answers that request at once, and the one that failed is tried again later (overloaded 20 s, no
internet 30 s, a timeout 60 s, a used-up quota as long as its `retry-after` says or 15 min, a refused key or an unknown
model not this session; never retried in a loop). If all three fail, the wall says why. Without internet everything
works with the local model, as before; the app never needs internet to start. **Images** (the board's writing, the AI
panel's selections) go from Gemini to the local model: Groq's only model reading images is a preview, so Groq answers
text only unless `GROQ_VISION_MODEL` names one. A switch loses nothing: each AI gets the same request (the topic, the
mode's task, the lesson plan, the practice question and the student's answer, the image).

**Set it up (once):**
1. Gemini: a free key at https://aistudio.google.com/apikey; keep its Google project **without billing** (the free
   tier, never charged). Groq: a free key at https://console.groq.com/keys (the free plan; stay on it).
2. In this folder copy `.env.example` to `.env` and put the keys after `GEMINI_API_KEY=` and `GROQ_API_KEY=` (no
   quotes needed). `.env` is git-ignored; never put a key anywhere else (not in `.env.example`, which is committed).
3. Start the app as usual (`Invisible Canvas.bat`, or `.venv\Scripts\python -m invisible_canvas home`). Without a
   key that AI is skipped; with `AI_PROVIDER=ollama` in `.env` only the local model is used.

`AI_PROVIDER=auto` (default) | `gemini` | `groq` | `ollama` (each alone); `GEMINI_MODEL`, `GROQ_MODEL`,
`GROQ_VISION_MODEL`, `OLLAMA_MODEL`, `OLLAMA_BASE_URL` too. `GEMINI_MODEL=gemini-3.8-flash` is Google's strongest
Flash (on 2026-11-18 it was overloaded). **Who answered:** AI Learning shows *Gemini – Connected* / *Groq – Active* /
*Ollama – Offline Mode* / *AI – Unavailable* in its top bar and "By Gemini" / "By Groq: Gemini is busy or down" / "By
the local AI (Ollama): no internet" above each answer; Invisible Canvas's AI panel says "(Gemini)", "(Groq)" or
"(local AI)" in its title. Smart Lines' line reading and the voice fix stay on the local model. **Documents stay on
the laptop:** the AI on an opened document's page is the local model's, unless `GEMINI_DOCUMENTS=true` in `.env`.
**Privacy:** on Gemini's free tier Google may use what is sent (the image of the selected writing, the question, the
topic, typed answers) to improve its products; Groq states it does not retain inference data by default (logs up to 30
days only for troubleshooting or abuse; can be switched off in its Data Controls). With `AI_PROVIDER=ollama` nothing
leaves the laptop.

## Pages, documents and the AI on documents (`draw`)

- **The toolbar (D80).** Along the bottom of the board, in the look of the user's mockup: PEN, ERASER, MOVE, SELECT, LINES; the colours; the pen widths; UNDO, REDO, CLEAR; PAGES, AI, VOICE. Each button shows its icon above its label; the tool, colour and width in use are light blue with a blue edge. Hold the cursor on a button for 1 s to press it (CLEAR 2 s).
- **Pages (D59).** The PAGES button on the toolbar opens a small panel at the top right: `< PAGE`, `PAGE >`,
  `+ PAGE` (a blank page after the current one), `OPEN FILE`, `SHOW DOC` / `SHOW BOARD`, `CLOSE DOC` and `CLOSE`.
  Buttons that cannot act (first or last page, no document) are greyed out. "Page 2 of 5" is shown at the top left.
  Every page keeps its own drawing and its own undo / redo; the pen, the eraser, SELECT and the AI work on the page
  shown.
- **Documents (D60).** OPEN FILE (or the `o` key) shows the Windows Open dialog on the laptop: PNG, JPG or PDF. The
  page is fitted to the wall with its aspect ratio kept. While it is shown, the panel's arrows turn its pages
  (`< DOC`, `DOC >`, "PDF page 3 of 12"), and what you draw is a separate annotation layer for that page: the file is
  only read, never changed. `SHOW BOARD` goes back to the whiteboard (the document stays open, `SHOW DOC` returns
  to it) and `CLOSE DOC` closes it; nothing on the whiteboard is touched. A file that cannot be opened (damaged,
  protected, not supported) gives a message on the wall and drawing goes on.
- **Zoom on a document (D72).** While a document is shown, a zoom bar sits at the bottom right above the toolbar
  (left of the AI panel while it is open): `-` and `+` step through 100 % (the page whole), 125, 150, 200, 250, 300
  and 400 %, keeping the middle of the view in place, and `FIT` shows the whole page again; hold the cursor on them
  as on the toolbar. To see the rest of a zoomed page, choose MOVE and drag the page (start where there is no ink;
  on ink, MOVE moves the ink as before); a slim scroll bar shows which part is seen. What you write stays on the same
  words at every zoom. A page turn keeps the zoom and starts at the top of the next page; the zoom is saved with the
  board. The AI still reads the whole page.
- **Voice writing (D75).** VOICE (last on the toolbar) opens the voice panel at the top right and the microphone
  (`[voice] device`, a part of its name: the wireless mic is "Microphone (USBAudio1.0)", D81; MIC on the panel
  switches microphones; `draw --mic NAME`). Speak, then pause: about a second
  later the sentence is written as typed text in the framed area left of the panel, wrapped at whole words; the
  area scrolls with the scroll column at its right edge (hold ▲ / ▼; the blue bar shows where you are).
  Speech to text is faster-whisper on this laptop (free, offline,
  `pip install -e .[voice]`, model in `models/whisper/base.en`); quieter voices in the room are not written.
  Commands, said alone between pauses (COMMANDS ON / OFF on the panel): "new line", "new paragraph", "delete last
  word", "delete last sentence", "undo", "redo", "clear current line" (say it twice), "stop listening" / "resume
  listening", "comma", "full stop", "question mark". PAUSE / RESUME, DONE (keeps the text), CANCEL (puts back what
  the pages had when voice writing began). While the panel is open UNDO / REDO / CLEAR act on the typed text. Each
  page keeps its own text, saved with the board. Whiteboard pages only; `draw --no-voice` hides the button.
  Corrections: "I mean ..." (or "sorry, I mean", "no, I meant", "correction ...") replaces the last phrase written
  with what follows; "scratch that" deletes it. SELECT around typed words chooses them (highlighted): DELETE (it
  appears on the voice panel) or "delete selection" removes only them; the AI panel then reads the chosen words
  ("AI on the selected words"), or the page's whole typed text when nothing is chosen ("AI on the typed text").
  DELETE shows only when words are chosen; the scroll column stays after voice writing while the text is
  longer than the area. `[voice] vocabulary` lists names to expect. If the microphone has heard nothing 10 s after
  it opened, the panel says "Nothing heard yet": check that the mic is switched on and near you, or press MIC for
  another microphone.
  **The AI fix (D77):** while the AI is on, each dictated sentence is read once more by the local model, which corrects
  names and terms the recognizer misheard ("Rachi" → "Ranchi", "touchmail" → "Taj Mahal") before it is written, about
  0.4 s later; commands are never sent, an answer that is not the same sentence is not used, and if the model is off
  or busy the sentence is written as heard (`[voice] fix`; nothing leaves the laptop). It fixes names and terms only,
  never the grammar (D78). Words it cannot know (a new surname) still need `[voice] vocabulary`, "I mean ...", or
  SELECT + DELETE. "Remove that" and "erase that" also undo the last phrase (as "scratch that"); a transcription
  that is only the vocabulary list (the recognizer writing its own hint back) is not written. `[voice] fix_words`
  (D79) are names only the AI fix knows ("Navam Meish" → "Navomesh"); a longer recognizer hint made its accuracy
  worse. While PAUSE is on, only short sounds are transcribed (to hear "resume listening"), so talk in the room does
  not hold up the text when you resume.
- **The AI on part of a document (D74).** With a document shown, SELECT draws a loop around a part of the page (a
  paragraph, a diagram, a table): it is framed in magenta, also while zoomed, and the AI panel ("AI on part of PDF
  page 2 of 12") then works on that part only, rendered sharply from the page itself (your ink on it is not sent).
  A loop off the page (or a slip) goes back to the whole page; a page turn, SHOW BOARD, CLOSE DOC and CLEAR drop
  the selection. **UNDO right after a SELECT (D79)** clears that selection (on the whiteboard too), and REDO brings
  it back; once something was drawn after it, UNDO works on the drawing as before.
- **The AI on documents (D61).** With a document shown, the AI panel reads the page itself (the picture, or the PDF
  page rendered at 1600 px); its title says what it reads ("AI on PDF page 3 of 12", "AI on the selection", "AI
  on the whole canvas"). The six actions work on the page. **ASK**: type a question on the laptop keyboard; it
  appears in the panel as you type; Enter sends it, Esc cancels it (while you type, `z`, `s`, `c` and `o` are
  text, and Esc cancels the question instead of quitting). ASK also works on the writing. The answers come from the local model (Ollama),
  free and offline. **Facts (D79):** `[ai] facts` are sentences the AI is given with every request and uses as plain
  facts (the college is in Raipur: the model had guessed "Chennai, Tamil Nadu"); it is also told never to state a
  guess as a fact, so for a detail it does not know (where a particular school is) it says it does not know.
- **Fuller AI answers (D76).** SUMMARIZE, EXPLAIN, SIMPLIFY, EXAMPLES, QUESTIONS and ASK answer with the
  substance (the main idea and key points, how or why, a concrete example), each point on its own line, up to
  about 100 words; when an answer is longer than the panel, MORE (between ASK and CLOSE) shows the rest, page by
  page. EXPLORE is unchanged. SUMMARIZE on writing states the topic itself ("SQL is ...", not "The text asks
  ..."), answers a written question, and takes unclear words in their everyday meaning.
- **Smart Lines (D62, D64, D66, D71).** The LINES tool writes one line at a time in the writing area (marked by corner
  guides, a dashed frame and a baseline, at the middle height; "Write here" in it until you write). Ink appears only
  inside it: pointing elsewhere draws nothing, and the ink begins as soon as the fingertip enters the area (no need to
  open the hand first). **DONE** (right of it; blue when there is a line to keep) keeps the line exactly as written as
  the next numbered line in the notes panel at the top, which scrolls (the column right of it: arrows, a blue scroll
  bar and a "last line shown / all lines" counter) when it is full. With the AI on, each line is then read in the
  background by the local model (free, offline): the note turns blue with a suggestion, and the bar above the writing
  area offers **OK** (the suggestion; filled blue), **AS WRITTEN** (the literal reading), **EDIT** (type the line on
  the laptop: Enter saves, Esc cancels), **KEEP INK** (keep the handwriting) and **RETRY**. Nothing becomes text until
  you press one; hold the cursor on a note line to review it again. While the AI or PAGES panel is open, DONE, these
  buttons and the scroll column stand just left of it (D65), so they stay usable. The handwriting is always kept. With
  LINES, UNDO / REDO / CLEAR act on the Smart Lines only (CLEAR: the unfinished line); an unfinished line stays when
  you switch tools or pages. **ERASER while writing Smart Lines (D78)** rubs out all the ink under it, starting in the
  writing area: the line being written and any PEN ink there; UNDO / REDO / CLEAR and DONE stay on the Smart Lines
  (the PEN ink it took: PEN, then UNDO), and LINES (or a colour) writes again. Completed lines are not ink: to change
  one, UNDO (with LINES) brings it back into the writing area. ERASER chosen from another tool erases the page's ink
  as before, never the line being written. Smart Lines work on whiteboard pages (not on documents). Positions, numbering, font and
  text size: `[smart_lines]` in `config/default.toml`; line images and readings are saved in `data/ai/lines/`.
- **Saving.** On exit and with `s`: every page to `data/canvas/board-<time>.json` plus one PNG per page; an open
  document is stored by its path with its annotations (it is reopened by `--resume` if the file still exists).

The order of the hardware acceptance session is in brain.md §9.8.

## Layout

```
src/invisible_canvas/   application package
tests/                  unit tests
config/                 configuration (added in Phase 1)
data/                   runtime output: calibration, reports (not committed)
```
