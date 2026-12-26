# BoardLab development instructions

BoardLab is a Python and PySide6 surfboard CAD editor. Use the repository root as the working directory. Read the relevant sections of README.md and inspect the affected code and tests before editing.

## Working agreement

- If asked for an explanation, review or design discussion, answer without editing. When asked to implement, make the change, test it and update the documentation in the same task.
- Treat suggestions as proposals until the user asks for implementation. Ask only when a missing decision materially changes the result.
- Keep changes focused. Preserve unrelated edits and avoid broad reformatting. Check Git status before editing and review the diff afterwards.
- Keep the root working/ directory private. Do not list, search, read, modify, stage or upload its contents unless the user explicitly requests it. Scope searches and tools to project paths. Use temporary directories for generated test data.
- Leave staging, commits, pushes, tags, releases and version changes to the user unless explicitly requested. Never discard local changes to get a clean checkout.
- When the user says "commit and push", stage, commit and push all outstanding project changes, including new untracked files, modifications and deletions. Respect .gitignore and keep the root working/ directory private unless the user explicitly requests otherwise.
- Use concise, direct explanations. For Windows instructions, give CMD commands and VS Code menu paths. Avoid changing machine or editor settings without approval.

## Python and testing

On this Windows workstation use C:\.venv\Scripts\python.exe for the application, tests and package operations. Call it directly even if the terminal has no activation prefix. Do not silently fall back to global Python. If missing, report it. On other systems use the project environment available there. Ask before installing or upgrading packages in the shared environment.

Run the relevant tests during development. For code changes, run the full suite before handover when available. Use these commands from the repository root in Windows CMD.

```cmd
C:\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
C:\.venv\Scripts\python.exe -m ruff check boardlab tests main.py editor.py compare_engines.py compare_views.py
C:\.venv\Scripts\python.exe -m ruff format --check boardlab tests main.py editor.py compare_engines.py compare_views.py
C:\.venv\Scripts\python.exe -m mypy
```

Launch the editor for interactive verification with `C:\.venv\Scripts\python.exe main.py`. Add regression tests for bug fixes and new behaviour. Use offscreen Qt tests for UI interactions where practical. Do not weaken tests or loosen tolerances to hide failures.

## Architecture and geometry

- Keep the geometry model, state, controllers and file adapters independent of Qt. Preserve the import boundaries in tests/controllers/test_architecture.py.
- Use BoardLabApplication and the existing controller transactions for edits shared by the desktop and headless API. Keep painting, picking and camera behaviour in views. Preserve undo and redo.
- Store geometry in millimetres with straight-line X. Use the existing conversion functions for display units, stringer distance and file formats. Avoid rounding internal values for display.
- Respect coordinate locks, editable and derived curves, passive points and manual tangent ownership. For continuous handles, preserve the opposite handle length when changing its direction. Check affected Top, Side and Slice projections together.
- For geometry changes, compare representative boards before and after. Report unintended shape or volume differences. For numerical fitting, check both accuracy and responsiveness.
- Preserve native BoardLab data and Shape3D compatibility. For file changes, test save, reopen and save again, then check the standard Shape3D geometry independently. Use copies of examples. Distinguish automated round-trip checks from verification in Shape3D or FreeCAD.

## Documentation and handover

Maintain README.md as the single user manual and engineering reference. Update affected instructions, controls, architecture, file formats and test guidance when behaviour changes. Keep docstrings current and explain non-obvious engineering decisions in comments.

Finish with what changed, what passed or failed, and any checks that remain. Give a short manual verification procedure when GUI or external CAD behaviour still needs checking. Never claim a test or visual inspection was performed unless it was.
