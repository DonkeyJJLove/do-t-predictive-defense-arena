.PHONY: up down status test reset
up:
	python3 scripts/configure.py
	docker compose config --quiet
	docker compose build world
	docker compose up -d --no-build
down:
	docker compose down
status:
	docker compose ps
test:
	python3 -m unittest discover -s tests -v
