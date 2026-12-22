PYTHON ?= python3
OUT ?= results/local

.PHONY: test smoke demo sweep graph check lint format types bundle
test:
	$(PYTHON) -m unittest -v
smoke:
	$(PYTHON) -m eval.runner --backend no_mem --tier 1 --mode fast
demo:
	$(PYTHON) -m eval.handoff
sweep:
	$(PYTHON) -m eval.sweep experiments/engineering.json $(OUT)/sweep
graph:
	$(PYTHON) -m eval.ablation $(OUT)/graph
check: test
	$(PYTHON) -m compileall -q eval memengine tools tests
	git diff --check
lint:
	ruff check .
	ruff format --check .
format:
	ruff format .
types:
	pyright
bundle:
	$(PYTHON) tools/bundle.py $(OUT)/squirel.pyz
