# Tasks

## 1. Correct the reading

- [x] 1.1 Map the online test result in `api.py` as the spec says and set the recorded fixture value to `2`; verify tests cover 2, 1, 0, 3, a non-number and a failed command
- [x] 1.2 Update `README.md` and `docs/API.md`; verify neither still says `1` means online
- [x] 1.3 Run `.venv/bin/pytest`, `.venv2611/bin/pytest` and `ruff check`; verify all pass

## 2. On the device

- [x] 2.1 Deploy to Home Assistant and restart (with the owner's go-ahead); verify the Internet sensor is on while the web page shows "Connected"
