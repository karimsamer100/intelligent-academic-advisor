PYTHON ?= python

.PHONY: install check extract transform rag validate reports export sqlite all approve
install:
	$(PYTHON) -m pip install -r requirements.txt
check:
	$(PYTHON) pipeline.py check-sources
extract:
	$(PYTHON) pipeline.py extract
transform:
	$(PYTHON) pipeline.py transform
rag:
	$(PYTHON) pipeline.py rag
validate:
	$(PYTHON) pipeline.py validate
reports:
	$(PYTHON) pipeline.py reports
export:
	$(PYTHON) pipeline.py export
sqlite:
	$(PYTHON) pipeline.py sqlite
approve:
	$(PYTHON) pipeline.py approve
all:
	$(PYTHON) pipeline.py all
