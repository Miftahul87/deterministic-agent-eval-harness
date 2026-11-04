.PHONY: build test bench clean

IMAGE_NAME := agent-eval-sandbox:latest

build:
	docker build -t $(IMAGE_NAME) .

test:
	python3 -m unittest discover -v -s tests

bench:
	python3 -m harness.runner --bench-all --output artifacts/benchmark_report.json

clean:
	rm -rf artifacts/*.json .pytest_cache __pycache__ harness/__pycache__ tests/__pycache__
