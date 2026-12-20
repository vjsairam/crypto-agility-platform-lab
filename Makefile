.PHONY: setup check e2e
setup:
	bash scripts/setup-kind.sh
check:
	python3 -m unittest discover -s tests -v
	bash -n scripts/rehearse.sh
	bash -n scripts/setup-kind.sh
e2e: check
	bash scripts/rehearse.sh
