"""Virtual Lab (brain.md D104; the user: "Build Virtual Lab as a New Standalone App in Invisible Canvas Home ...
Explore 3D models, perform virtual experiments, and learn with AI"). A separate application: its own screens, state
and HOME button, opened from the home screen (the fifth app) or alone (`python -m invisible_canvas virtual-lab`).
It reuses the home screen's session (camera, projector, the checked calibration and mapping, the hand tracker, the
light on the hand) and the apps' gestures; nothing of Invisible Canvas or AI Learning is changed.

- `catalog`: the subjects, the models and their structures (names, colours, fact cards written for it).
- `build`: the Human Heart made from BodyParts3D (CC BY 4.0, credited) into `models/vlab/heart.npz` (downloaded
  models stay out of git, as the hand model and Whisper's).
- `renderer`: the 3D view (OpenGL through moderngl, offscreen; the picture laid into the projector's image): turn,
  zoom, highlight, see-through walls, which part is under a point.
- `lab`: the app's screens (its home with the subjects, the model view with its parts panel) and what the hand does
  there (hold to press, a V to turn the model, hold still on a part to select it).

Phase 1 (this): the home, the subjects, the viewer, the Heart, the gestures, selection and highlighting. Later
phases (AI explanations, Learn, voice, experiments, quiz) are not here yet and are not shown.
"""
