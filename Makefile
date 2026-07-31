# mypunch — canonical commands (playbook §1.6, §2.4)

.PHONY: up down logs test lint scan psql

up:            ## Start the full local stack
	docker compose up --build -d

down:          ## Stop and remove containers (volumes preserved)
	docker compose down

logs:          ## Tail api + worker logs
	docker compose logs -f api worker

test:          ## Deterministic tier — no network, no DB, 100% required (§2.2)
	cd backend && python -m pytest tests -q

lint:          ## Architectural lint: providers constructed only via factories (§3.2)
	@! grep -rn --include='*.py' -E 'LocalDiskStorageProvider\(|FfmpegTranscoderProvider\(' \
		backend/src --exclude-dir=providers \
		&& echo "lint OK: no direct provider construction outside factories" \
		|| (echo "LINT FAIL: provider constructed outside its factory (ADR-001)"; exit 1)

scan:          ## Trigger an inbox scan against the running api
	curl -s -X POST http://localhost:8000/v1/videos/scan | python3 -m json.tool

psql:          ## Shell into Postgres
	docker compose exec db psql -U $${POSTGRES_USER:-mypunch} $${POSTGRES_DB:-mypunch}
