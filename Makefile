# mypunch — canonical commands (playbook §1.6, §2.4)
# Run `make` or `make help` for the list.

.PHONY: help up down logs test lint scan psql \
        mobile mobile-ios mobile-android mobile-release mobile-install \
        mobile-test lan-ip

help:          ## Show this list
	@grep -hE '^[a-z-]+:.*?##' $(MAKEFILE_LIST) \
		| sed -e 's/:.*##/\t/' \
		| awk -F'\t' '{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

.DEFAULT_GOAL := help

# ---------------------------------------------------------------- backend ---

up:            ## Start the full local stack (db + api + worker)
	docker compose up --build -d

down:          ## Stop and remove containers (volumes preserved)
	docker compose down

logs:          ## Tail api + worker logs
	docker compose logs -f api worker

test:          ## Backend deterministic tier — runs inside the api image (§2.2, §4.3)
	docker compose run --rm api python -m pytest tests -q

lint:          ## Architectural lint: providers constructed only via factories (§3.2)
	@! grep -rn --include='*.py' -E 'LocalDiskStorageProvider\(|FfmpegTranscoderProvider\(' \
		backend/src --exclude-dir=providers \
		&& echo "lint OK: no direct provider construction outside factories" \
		|| (echo "LINT FAIL: provider constructed outside its factory (ADR-001)"; exit 1)

scan:          ## Register new videos from media/inbox and queue transcoding
	curl -s -X POST http://localhost:8000/v1/videos/scan | python3 -m json.tool

psql:          ## Shell into Postgres
	docker compose exec db psql -U $${POSTGRES_USER:-mypunch} $${POSTGRES_DB:-mypunch}

# ----------------------------------------------------------------- mobile ---
# Daily loop: `make up` once, then `make mobile` and open the app on the phone.
# `make mobile-ios` is only needed after native changes (new native module,
# app.json/Info.plist edits) — JS/TS edits hot-reload through Metro.

mobile:        ## Start the Metro dev server (leave running; app loads JS from it)
	cd mobile && npx expo start --dev-client

mobile-ios:    ## Build + install the native app on a connected iPhone (slow)
	cd mobile && npx expo run:ios --device

mobile-android: ## Build + install the native app on a connected Android device (slow)
	cd mobile && npx expo run:android --device

mobile-release: ## Install a standalone build (JS embedded — runs without Metro)
	@echo "NOTE: bakes in API_BASE_URL=$$(grep -o 'http://[0-9.]*:[0-9]*' mobile/src/api/client.ts | head -1)"
	@echo "      free Apple ID signing expires after 7 days — rerun this to renew."
	cd mobile && npx expo run:ios --device --configuration Release

mobile-install: ## Install JS dependencies (never use `npm audit fix --force` here)
	cd mobile && npm install && npx expo install --fix

mobile-test:   ## Mobile deterministic tier — pure voice + formatting layers
	cd mobile && npm test

lan-ip:        ## Print this Mac's LAN IP (must match API_BASE_URL in mobile/src/api/client.ts)
	@ip=$$(ipconfig getifaddr en0 || ipconfig getifaddr en1); \
	echo "LAN IP:      $$ip"; \
	echo "Backend URL: http://$$ip:8000"; \
	echo "Configured:  $$(grep -o 'http://[0-9.]*:[0-9]*' mobile/src/api/client.ts | head -1)"
