ifeq ($(OS),Windows_NT)
PYTHON ?= py
VENV_PYTHON = .venv/Scripts/python.exe
else
PYTHON ?= python3
VENV_PYTHON = .venv/bin/python
endif

.PHONY: setup test serve-pwa test-pwa

setup:
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install -r requirements.txt

test:
	$(VENV_PYTHON) -m unittest discover -s tests -v

serve-pwa:
	$(VENV_PYTHON) -m http.server 8080 --directory pwa

test-pwa:
	node --test pwa/tests/unit.test.mjs
	node pwa/tests/e2e.mjs
