SHELL := /bin/bash
# Use timeout on Linux and gtimeout on macOS
TIMEOUT_CMD := $(shell command -v gtimeout 2>/dev/null || command -v timeout 2>/dev/null || echo timeout)
newsblur := $(shell $(TIMEOUT_CMD) 2s docker ps -qf "name=newsblur_web" 2>/dev/null || docker ps -qf "name=newsblur_web")
ANDROID_SDK_ROOT ?= $(if $(ANDROID_HOME),$(ANDROID_HOME),$(HOME)/Library/Android/sdk)
ANDROID_EMULATOR := $(ANDROID_SDK_ROOT)/emulator/emulator
ANDROID_AVD ?= NewsBlur_API_36
ANDROID_APP_PACKAGE ?= com.newsblur
ANDROID_PROJECT ?= clients/android/NewsBlur
ANDROID_GRADLE_ARGS ?= --console=plain
ANDROID_JAVA_HOME ?=

# iOS simulator build/install/launch (see ios-simulator target)
IOS_PROJECT ?= clients/ios/NewsBlur.xcodeproj
IOS_SCHEME ?= NewsBlur
IOS_CONFIGURATION ?= Debug
IOS_SIMULATOR_DEVICE ?= iPhone 17
IOS_BUNDLE_ID ?= com.newsblur.NewsBlur
IOS_DERIVED_DATA ?= clients/ios/build/DerivedData

# Color function matching NewsBlur's logging system (utils/log.py)
# Usage: @$(call log, "~FBBlue text ~FRRed text~ST")
define log
	ESC=$$(printf '\033'); echo "$(1)" | sed \
		-e "s/~FR/$${ESC}[31m/g" \
		-e "s/~FG/$${ESC}[32m/g" \
		-e "s/~FY/$${ESC}[33m/g" \
		-e "s/~FB/$${ESC}[34m/g" \
		-e "s/~FM/$${ESC}[35m/g" \
		-e "s/~FC/$${ESC}[36m/g" \
		-e "s/~FW/$${ESC}[37m/g" \
		-e "s/~FK/$${ESC}[30m/g" \
		-e "s/~FT/$${ESC}[39m/g" \
		-e "s/~BR/$${ESC}[41m/g" \
		-e "s/~BG/$${ESC}[42m/g" \
		-e "s/~BY/$${ESC}[43m/g" \
		-e "s/~BB/$${ESC}[44m/g" \
		-e "s/~BM/$${ESC}[45m/g" \
		-e "s/~BC/$${ESC}[46m/g" \
		-e "s/~BW/$${ESC}[47m/g" \
		-e "s/~BK/$${ESC}[40m/g" \
		-e "s/~BT/$${ESC}[49m/g" \
		-e "s/~SB/$${ESC}[1m/g" \
		-e "s/~SN/$${ESC}[22m/g" \
		-e "s/~SK/$${ESC}[5m/g" \
		-e "s/~SU/$${ESC}[4m/g" \
		-e "s/~ST/$${ESC}[0m/g"
endef

.PHONY: node api android-emulator ios-simulator

# Default target - smart setup that checks if first-time install or update
.DEFAULT_GOAL := default
default:
	@WORKSPACE_NAME=$$(basename "$$(pwd)"); \
	if [ -d ".git" ]; then \
		CONTAINER_NAME="newsblur_web"; \
		URL="https://localhost"; \
	else \
		CONTAINER_NAME="newsblur_web_$$WORKSPACE_NAME"; \
		HASH=$$(echo -n "$$WORKSPACE_NAME" | md5 | head -c 4); \
		PORT_OFFSET=$$((0x$$HASH % 900 + 100)); \
		HTTPS_PORT=$$((8443 + $$PORT_OFFSET)); \
		URL="https://localhost:$$HTTPS_PORT"; \
	fi; \
	if ! command -v docker >/dev/null 2>&1; then \
		$(call log,~SB~FRdocker is not on your PATH.~SN Install Docker Desktop or open a new terminal so its PATH entry loads.~ST); \
		exit 1; \
	elif ! docker info >/dev/null 2>&1; then \
		$(call log,~SB~FRThe Docker daemon is not running.~SN Start Docker Desktop and run make again.~ST); \
		exit 1; \
	fi; \
	if [ -d ".git" ] && ([ ! -d "docker/volumes/postgres" ] || [ ! -d "docker/volumes/db_mongo" ]); then \
		$(call log,~FYFirst-time setup detected. Running full installation...~ST); \
		$(MAKE) rebuild || exit 1; \
	elif [ -z "$$(docker ps -q -f name=$$CONTAINER_NAME)" ]; then \
		$(call log,~FYContainers not running. Starting NewsBlur...~ST); \
		$(MAKE) nb-fast || exit 1; \
	else \
		$(call log,~FGNewsBlur is already running. Applying any new migrations...~ST); \
		docker exec -t $$CONTAINER_NAME ./manage.py migrate || exit 1; \
	fi; \
	echo ""; \
	$(call log,~SB~FG✓ NewsBlur is ready! Visit ~FC~SB$$URL~ST); \
	$(call log,~FCNote: You may need to type '~SB~FWthisisunsafe~SN~FC' to bypass the self-signed certificate warning.~ST)

android-emulator:
	@if [ ! -x "$(ANDROID_EMULATOR)" ]; then \
		echo "Android emulator binary not found at $(ANDROID_EMULATOR)"; \
		exit 1; \
	fi; \
	if [ ! -x "$(ANDROID_PROJECT)/gradlew" ]; then \
		echo "Android Gradle wrapper not found at $(ANDROID_PROJECT)/gradlew"; \
		exit 1; \
	fi; \
	AVD_DIR="$${ANDROID_AVD_HOME:-$${ANDROID_SDK_HOME:-$$HOME/.android}/avd}"; \
	AVD="$(ANDROID_AVD)"; \
	if [ ! -f "$$AVD_DIR/$$AVD.ini" ]; then \
		if [ "$$AVD" = "NewsBlur_API_36" ]; then \
			FALLBACK_AVD=$$(find "$$AVD_DIR" -maxdepth 1 -name '*.ini' -print 2>/dev/null | sed 's#.*/##; s#\.ini$$##' | sort | head -n 1); \
			if [ -n "$$FALLBACK_AVD" ]; then \
				echo "Configured AVD $$AVD not found in $$AVD_DIR. Falling back to $$FALLBACK_AVD."; \
				AVD="$$FALLBACK_AVD"; \
			else \
				echo "Configured AVD $$AVD not found in $$AVD_DIR and no local AVDs are installed."; \
				exit 1; \
			fi; \
		else \
			echo "Configured AVD $$AVD not found in $$AVD_DIR."; \
			exit 1; \
		fi; \
	fi; \
	if adb devices | grep -q '^emulator-[0-9][0-9]*[[:space:]]'; then \
		echo "Android emulator already running."; \
		SERIAL=$$(adb devices | awk '/^emulator-[0-9]+\tdevice$$/ {print $$1; exit}'); \
	else \
		echo "Starting Android emulator for AVD $$AVD..."; \
		nohup "$(ANDROID_EMULATOR)" -avd "$$AVD" >/tmp/newsblur-android-emulator.log 2>&1 & \
		echo $$! > /tmp/newsblur-android-emulator.pid; \
		echo "Emulator booting in background. Log: /tmp/newsblur-android-emulator.log"; \
		SERIAL=""; \
		for _ in $$(seq 1 120); do \
			SERIAL=$$(adb devices | awk '/^emulator-[0-9]+\tdevice$$/ {print $$1; exit}'); \
			[ -n "$$SERIAL" ] && break; \
			sleep 1; \
		done; \
	fi; \
	if [ -z "$$SERIAL" ]; then \
		echo "No running Android emulator found."; \
		exit 1; \
	fi; \
	echo "Using emulator $$SERIAL"; \
	adb -s "$$SERIAL" wait-for-device >/dev/null; \
	for _ in $$(seq 1 120); do \
		BOOTED=$$(adb -s "$$SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r'); \
		[ "$$BOOTED" = "1" ] && break; \
		sleep 1; \
	done; \
	if [ "$$BOOTED" != "1" ]; then \
		echo "Android emulator $$SERIAL did not finish booting."; \
		exit 1; \
	fi; \
	JAVA_HOME_FOR_GRADLE="$(ANDROID_JAVA_HOME)"; \
	if [ -z "$$JAVA_HOME_FOR_GRADLE" ] && [ -d "/Applications/Android Studio.app/Contents/jbr/Contents/Home" ]; then \
		JAVA_HOME_FOR_GRADLE="/Applications/Android Studio.app/Contents/jbr/Contents/Home"; \
	fi; \
	if [ -z "$$JAVA_HOME_FOR_GRADLE" ] && [ -n "$$JAVA_HOME" ]; then \
		JAVA_HOME_FOR_GRADLE="$$JAVA_HOME"; \
	fi; \
	if [ -z "$$JAVA_HOME_FOR_GRADLE" ]; then \
		echo "Set ANDROID_JAVA_HOME or JAVA_HOME to a JDK before running Android Gradle."; \
		exit 1; \
	fi; \
	echo "Building and installing latest debug app on $$SERIAL..."; \
	(cd "$(ANDROID_PROJECT)" && ANDROID_SERIAL="$$SERIAL" JAVA_HOME="$$JAVA_HOME_FOR_GRADLE" ./gradlew $(ANDROID_GRADLE_ARGS) :app:installDebug) || exit 1; \
	echo "Restarting $(ANDROID_APP_PACKAGE) on $$SERIAL..."; \
	adb -s "$$SERIAL" shell am force-stop "$(ANDROID_APP_PACKAGE)"; \
	adb -s "$$SERIAL" shell monkey -p "$(ANDROID_APP_PACKAGE)" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1; \
	echo "Launched $(ANDROID_APP_PACKAGE) on $$SERIAL."

# Build, install, and launch the iOS app on an iPhone 17 simulator.
# Override the device with: make ios-simulator IOS_SIMULATOR_DEVICE="iPhone 17 Pro"
ios-simulator:
	@if ! command -v xcodebuild >/dev/null 2>&1; then \
		echo "xcodebuild not found. Install Xcode, then run 'sudo xcode-select -s /Applications/Xcode.app/Contents/Developer'."; \
		exit 1; \
	fi; \
	DEVICE="$(IOS_SIMULATOR_DEVICE)"; \
	UDID=$$(xcrun simctl list devices available | grep -E "^ *$$DEVICE \(" | head -n 1 | grep -oE '[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}'); \
	if [ -z "$$UDID" ]; then \
		echo "No available simulator named '$$DEVICE'. Run 'xcrun simctl list devices available' to see options."; \
		exit 1; \
	fi; \
	echo "Using simulator $$DEVICE ($$UDID)"; \
	echo "Booting simulator (if not already booted)..."; \
	xcrun simctl bootstatus "$$UDID" -b; \
	open -a Simulator --args -CurrentDeviceUDID "$$UDID"; \
	echo "Building $(IOS_SCHEME) ($(IOS_CONFIGURATION)) for $$DEVICE..."; \
	xcodebuild \
		-project "$(IOS_PROJECT)" \
		-scheme "$(IOS_SCHEME)" \
		-configuration "$(IOS_CONFIGURATION)" \
		-sdk iphonesimulator \
		-destination "platform=iOS Simulator,id=$$UDID" \
		-derivedDataPath "$(IOS_DERIVED_DATA)" \
		build || exit 1; \
	APP="$(IOS_DERIVED_DATA)/Build/Products/$(IOS_CONFIGURATION)-iphonesimulator/$(IOS_SCHEME).app"; \
	if [ ! -d "$$APP" ]; then \
		echo "Built app not found at $$APP"; \
		exit 1; \
	fi; \
	echo "Installing $$APP on $$UDID..."; \
	xcrun simctl install "$$UDID" "$$APP" || exit 1; \
	echo "Restarting $(IOS_BUNDLE_ID) on $$UDID..."; \
	xcrun simctl terminate "$$UDID" "$(IOS_BUNDLE_ID)" >/dev/null 2>&1 || true; \
	xcrun simctl launch "$$UDID" "$(IOS_BUNDLE_ID)" || exit 1; \
	echo "Launched $(IOS_BUNDLE_ID) on $$DEVICE."

rebuild: pull bounce migrate bootstrap collectstatic
nb-fast: pull bounce-fast migrate bootstrap collectstatic
nbfast: nb-fast
nb: nbfast

# Store artwork and performance recordings live in S3, not git (utils/repo_assets.py).
REPO_ASSETS := docker run --rm -v $(CURDIR):/srv/newsblur -w /srv/newsblur -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY $(if $(wildcard /srv/secrets-newsblur/keys/aws.s3.token),-v /srv/secrets-newsblur/keys:/srv/secrets-newsblur/keys:ro) newsblur/newsblur_python3 python utils/repo_assets.py
assets-pull:
	$(REPO_ASSETS) pull
assets-push:
	$(REPO_ASSETS) push
assets-status:
	$(REPO_ASSETS) status
assets-verify:
	$(REPO_ASSETS) verify

metrics:
	docker compose -f docker-compose.yml -f docker-compose.metrics.yml up -d

collectstatic: 
	rm -fr static
	docker pull newsblur/newsblur_deploy
	docker run --rm -v $(shell pwd):/srv/newsblur newsblur/newsblur_deploy

#creates newsblur, builds new images, and creates/refreshes SSL keys
bounce:
	docker compose down
	@$(MAKE) --no-print-directory keys
	docker compose up -d --build --remove-orphans

bounce-fast:
	docker compose down
	docker compose up -d --remove-orphans

bootstrap:
	docker exec newsblur_web ./manage.py loaddata config/fixtures/bootstrap.json

nbup:
	docker compose up -d --build --remove-orphans

# Git worktree development workflow
worktree:
	./worktree-dev.sh

worktree-log:
	@WORKSPACE_NAME=$$(basename "$$(pwd)"); \
	if [ -f ".worktree/docker-compose.$${WORKSPACE_NAME}.yml" ]; then \
		COMPOSE_PROJECT_NAME="$$WORKSPACE_NAME" docker compose -f ".worktree/docker-compose.$${WORKSPACE_NAME}.yml" logs -f --tail 20 newsblur_web newsblur_node task_celery newsblur_mcp; \
	else \
		echo "No worktree configuration found. Run 'make worktree' first."; \
	fi

worktree-stop:
	@WORKSPACE_NAME=$$(basename "$$(pwd)"); \
	echo "Stopping workspace: $$WORKSPACE_NAME"; \
	if [ -f ".worktree/docker-compose.$${WORKSPACE_NAME}.yml" ]; then \
		COMPOSE_PROJECT_NAME="$$WORKSPACE_NAME" docker compose -f ".worktree/docker-compose.$${WORKSPACE_NAME}.yml" down --remove-orphans 2>/dev/null || true; \
	fi; \
	echo "Removing containers for workspace: $$WORKSPACE_NAME"; \
	docker rm -f newsblur_web_$$WORKSPACE_NAME newsblur_node_$$WORKSPACE_NAME newsblur_celery_$$WORKSPACE_NAME newsblur_nginx_$$WORKSPACE_NAME newsblur_haproxy_$$WORKSPACE_NAME 2>/dev/null || true; \
	echo "✓ Stopped containers for workspace: $$WORKSPACE_NAME"

worktree-close:
	@if [ -f ".git" ]; then \
		echo "Detected git worktree"; \
		WORKSPACE_NAME=$$(basename "$$(pwd)"); \
		WORKTREE_PATH=$$(pwd); \
		MAIN_REPO=$$(git rev-parse --git-common-dir | sed 's|/\.git$$||'); \
		echo "Syncing permissions before cleanup..."; \
		$(MAKE) worktree-permissions || true; \
		echo "Stopping containers..."; \
		$(MAKE) worktree-stop; \
		if [ -z "$$(git status --porcelain)" ]; then \
			echo "Cleaning up config files..."; \
			rm -f ".worktree/docker-compose.$${WORKSPACE_NAME}.yml"; \
			rm -rf ".worktree/haproxy"; \
			rmdir .worktree 2>/dev/null || true; \
			echo "Removing files that may have root ownership..."; \
			docker run --rm -v "$$WORKTREE_PATH:/workdir" alpine rm -rf /workdir/node /workdir/docker 2>/dev/null || rm -rf node docker 2>/dev/null || true; \
			cd "$$MAIN_REPO"; \
			echo "Removing worktree: $$WORKTREE_PATH"; \
			git worktree remove "$$WORKTREE_PATH" --force 2>/dev/null || \
				(rm -rf "$$WORKTREE_PATH" && git worktree prune); \
			echo "✓ Removed worktree. You are now in: $$MAIN_REPO"; \
		else \
			echo "⚠ Worktree has uncommitted changes. Commit or stash changes before closing."; \
			git status --short; \
		fi; \
	else \
		echo "Not in a worktree, keeping directory"; \
	fi

# Bidirectional Claude permissions sync (worktree ↔ parent)
# Only syncs permissions.allow array, merges both directions
worktree-permissions:
	@if [ ! -f ".git" ]; then \
		echo "Not in a worktree, skipping permission sync"; \
		exit 0; \
	fi; \
	PARENT="../../.claude/settings.local.json"; \
	LOCAL=".claude/settings.local.json"; \
	mkdir -p .claude; \
	if [ ! -f "$$PARENT" ] && [ ! -f "$$LOCAL" ]; then \
		exit 0; \
	fi; \
	if [ -f "$$PARENT" ] && [ ! -f "$$LOCAL" ]; then \
		cp "$$PARENT" "$$LOCAL"; \
		echo "✓ Copied permissions from parent repo"; \
		exit 0; \
	fi; \
	if [ ! -f "$$PARENT" ] && [ -f "$$LOCAL" ]; then \
		exit 0; \
	fi; \
	PARENT_PERMS=$$(jq -r '.permissions.allow[]' "$$PARENT" 2>/dev/null | sort); \
	LOCAL_PERMS=$$(jq -r '.permissions.allow[]' "$$LOCAL" 2>/dev/null | sort); \
	NEW_IN_LOCAL=$$(echo "$$LOCAL_PERMS" | grep -vxF "$$PARENT_PERMS" 2>/dev/null || true); \
	NEW_IN_PARENT=$$(echo "$$PARENT_PERMS" | grep -vxF "$$LOCAL_PERMS" 2>/dev/null || true); \
	if [ -n "$$NEW_IN_PARENT" ]; then \
		COUNT=$$(echo "$$NEW_IN_PARENT" | grep -c . || echo 0); \
		echo "Syncing $$COUNT permission(s) from parent → worktree:"; \
		echo "$$NEW_IN_PARENT" | while read perm; do [ -n "$$perm" ] && echo "  + $$perm"; done; \
		MERGED=$$(jq -s '.[0].permissions.allow = (.[0].permissions.allow + .[1].permissions.allow | unique) | .[0]' "$$LOCAL" "$$PARENT"); \
		echo "$$MERGED" > "$$LOCAL"; \
	fi; \
	if [ -n "$$NEW_IN_LOCAL" ]; then \
		COUNT=$$(echo "$$NEW_IN_LOCAL" | grep -c . || echo 0); \
		echo "Syncing $$COUNT permission(s) from worktree → parent:"; \
		echo "$$NEW_IN_LOCAL" | while read perm; do [ -n "$$perm" ] && echo "  + $$perm"; done; \
		MERGED=$$(jq -s '.[0].permissions.allow = (.[0].permissions.allow + .[1].permissions.allow | unique) | .[0]' "$$PARENT" "$$LOCAL"); \
		echo "$$MERGED" > "$$PARENT"; \
	fi; \
	if [ -z "$$NEW_IN_LOCAL" ] && [ -z "$$NEW_IN_PARENT" ]; then \
		echo "✓ Permissions already in sync"; \
	else \
		echo "✓ Permissions synced"; \
	fi

# Clean up orphaned worktree containers and directories
# Run from main repo to remove artifacts from worktrees that no longer exist
worktree-cleanup:
	@echo "Cleaning up orphaned worktree artifacts..."
	@# Stop and remove any containers from worktrees that no longer exist
	@for name in $$(docker ps -a --format '{{.Names}}' | grep -E 'newsblur_(web|node|celery|nginx|haproxy)_' | sed 's/newsblur_[^_]*_//' | sort -u); do \
		if [ ! -d ".worktree/$$name" ] || [ ! -f ".worktree/$$name/.git" ]; then \
			echo "Removing orphaned containers for: $$name"; \
			docker rm -f newsblur_web_$$name newsblur_node_$$name newsblur_celery_$$name newsblur_nginx_$$name newsblur_haproxy_$$name 2>/dev/null || true; \
		fi; \
	done
	@# Clean up orphaned directories in .worktree that aren't valid git worktrees
	@for dir in .worktree/*/; do \
		if [ -d "$$dir" ] && [ ! -f "$${dir}.git" ]; then \
			echo "Removing orphaned directory: $$dir"; \
			docker run --rm -v "$$(pwd)/$$dir:/workdir" alpine rm -rf /workdir 2>/dev/null || rm -rf "$$dir" 2>/dev/null || true; \
		fi; \
	done
	@echo "✓ Cleanup complete"

coffee:
	coffee -c -w **/*.coffee
migrations:
	docker exec -t newsblur_web ./manage.py makemigrations
makemigration: migrations
makemigrations: migrations
datamigration:
	docker exec -t newsblur_web ./manage.py makemigrations --empty $(app)
migration: migrations
migrate:
	docker exec -t newsblur_web ./manage.py migrate
shell:
	docker exec -it newsblur_web ./manage.py shell_plus
bash:
	docker exec -it newsblur_web bash
# allows user to exec into newsblur_web and use pdb.
debug:
	docker attach ${newsblur}
log:
	docker compose logs -f --tail 20 newsblur_web newsblur_node newsblur_mcp
logweb:
	docker compose logs -f --tail 20 newsblur_web newsblur_node newsblur_celery
logcelery:
	docker compose logs -f --tail 20 newsblur_celery
logmcp:
	docker compose logs -f --tail 20 newsblur_mcp
logtask: logcelery
logmongo:
	docker compose logs -f newsblur_db_mongo
alllogs: 
	docker compose logs -f --tail 20
logall: alllogs
tlnb-slow:
	/srv/newsblur/utils/tlnb.py app | awk '{line=$$0; gsub(/\033\[[0-9;]*m/,""); if (match($$0, /\[[0-9]+\.[0-9]*s/)) {t=substr($$0, RSTART+1, RLENGTH-2); if (t+0 >= 1.0) print line}}'
tlnb-samuel:
	$(MAKE) tlnb-user USER=samuel
# tlnb-user: tails production logs for a single user across all app servers.
# Besides the colored terminal stream, it mirrors an ANSI-stripped copy into
# logs/tlnb-<USER>.log (truncated fresh each run). Another Claude/Codex can run
# `tail -f logs/tlnb-<USER>.log` to watch that user's live server activity.
tlnb-user:
	@mkdir -p logs
	@: > logs/tlnb-$(USER).log
	@echo "==> Mirroring live logs for user '$(USER)' to logs/tlnb-$(USER).log (ANSI-stripped, fresh each run)."
	@echo "==> Hand this to another agent to watch the server:  tail -f logs/tlnb-$(USER).log"
	/srv/newsblur/utils/tlnb.py --command "{ cat /srv/newsblur/logs/newsblur.log.1 /srv/newsblur/logs/newsblur.log 2>/dev/null | awk '{orig=\$$0; gsub(/\033\[[0-9;]*m/,\"\"); if (/\[$(USER)\^]/) print orig}' | tail -100; echo '--- Now tailing live logs ---'; tail -f /srv/newsblur/logs/newsblur.log; }" --path "" | awk -v user="$(USER)" -v logfile="logs/tlnb-$(USER).log" '{line=$$0; gsub(/\033\[[0-9;]*m/,""); if ($$0 ~ "\\[" user "\\^]" || /--- Now tailing live logs ---/) {print line; print $$0 >> logfile; fflush(logfile)}}'
# tlnb-staging: full firehose of the staging server's newsblur.log (every request
# plus full DB transactions, useful for debugging). Besides the colored terminal
# stream, it mirrors an ANSI-stripped copy into logs/tlnb-staging.log (truncated
# fresh each run). Another Claude/Codex can run `tail -f logs/tlnb-staging.log`
# to watch staging while debugging.
tlnb-staging:
	@mkdir -p logs
	@: > logs/tlnb-staging.log
	@echo "==> Mirroring staging logs to logs/tlnb-staging.log (ANSI-stripped, fresh each run)."
	@echo "==> Hand this to another agent to watch staging:  tail -f logs/tlnb-staging.log"
	/srv/newsblur/utils/tlnb.py staging | awk -v logfile="logs/tlnb-staging.log" '{line=$$0; gsub(/\033\[[0-9;]*m/,""); print line; print $$0 >> logfile; fflush(logfile)}'
mongo:
	docker exec -it newsblur_db_mongo mongo --port 29019
mongo-repair:
	@echo "Repairing MongoDB database (fixes boot loop on Apple Silicon)..."
	docker compose stop newsblur_db_mongo
	@echo "Cleaning journal and lock files..."
	rm -rf docker/volumes/db_mongo/journal/ docker/volumes/db_mongo/WiredTiger.lock docker/volumes/db_mongo/mongod.lock docker/volumes/db_mongo/WiredTigerLAS.wt
	@echo "Running MongoDB repair..."
	docker run --rm -v $(shell pwd)/docker/volumes/db_mongo:/data/db mongo:4.0 mongod --repair --dbpath /data/db --nojournal
	@echo "Fixing permissions..."
	chmod -R 755 docker/volumes/db_mongo
	@echo "Starting MongoDB..."
	docker compose up -d newsblur_db_mongo
	@echo "MongoDB repair complete! Waiting for startup..."
	@sleep 5
	@docker ps | grep newsblur_db_mongo
redis:
	docker exec -it newsblur_db_redis redis-cli -p 6579
postgres:
	docker exec -it newsblur_db_postgres psql -U newsblur
stripe:
	stripe listen --forward-to localhost/zebra/webhooks/v2/
down:
	docker compose -f docker-compose.yml -f docker-compose.metrics.yml down
stop: down
nbdown: down
# Makefile: local previews skip hosted fonts and leave production _site output intact.
jekyll:
	-pkill -f "jekyll serve" 2>/dev/null; sleep 0.5
	cd blog && JEKYLL_ENV=development bundle exec jekyll serve --config _config.yml --destination /tmp/newsblur-blog-preview
jekyll_drafts:
	-pkill -f "jekyll serve" 2>/dev/null; sleep 0.5
	cd blog && JEKYLL_ENV=development bundle exec jekyll serve --drafts --incremental --config _config.yml --destination /tmp/newsblur-blog-preview
lint:
	docker exec -t newsblur_web isort --profile black --skip-glob '*.worktree/*' --skip-glob '*/archive/*' --skip-glob '.claude/*' .
	docker exec -t newsblur_web black --line-length 110 --exclude '\.worktree/.*|.*/archive/.*|\.claude/.*' .
	docker exec -t newsblur_web flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics --exclude=venv,apps/analyzer/archive,utils/archive,vendor,.worktree,.claude
	
deps:
	@WORKSPACE_NAME=$$(basename "$$(pwd)"); \
	if [ -d ".git" ]; then \
		CONTAINER_NAME="newsblur_web"; \
	else \
		CONTAINER_NAME="newsblur_web_$$WORKSPACE_NAME"; \
	fi; \
	docker exec -t $$CONTAINER_NAME sh -c "cd /srv/newsblur && UV_PROJECT_ENVIRONMENT=/venv uv sync --locked"; \
	docker exec -t $$CONTAINER_NAME sh -c "cd /srv/newsblur && UV_PROJECT_ENVIRONMENT=/venv uv export --locked --no-hashes --no-emit-project -o config/requirements.txt"

jekyll_build:
	cd blog && JEKYLL_ENV=production bundle exec jekyll build
	
# runs tests
# Usage: make test [SCOPE=apps.reader] [ARGS="--noinput -v 2"]
# Each worktree has its own Postgres and Mongo test databases (newsblur_web/test_databases.py), and runs keep
# the Postgres one (--keepdb); utils/testrunner.py drops the Mongo one at the end of every run.
# Compose names a checkout's project after its directory, so in a worktree this runs in newsblur_web_<worktree>.
SCOPE ?= apps
ARGS ?= -v 1 --failfast
test:
	docker compose exec -T newsblur_web python3 manage.py test $(SCOPE) --noinput --keepdb $(ARGS)

# runs Django tests (legacy alias)
# Usage: make test-django [SCOPE=apps.reader] [ARGS="-v 2"]
test-django:
	docker compose exec -T newsblur_web python3 manage.py test $(SCOPE) --noinput $(ARGS)

# runs tests with pytest
# Usage: make test-pytest [PYTEST_SCOPE=apps] [PYTEST_ARGS="-v --tb=short"]
PYTEST_SCOPE ?= apps
PYTEST_ARGS ?= -v --tb=short
test-pytest:
	docker compose exec -T newsblur_web pytest $(PYTEST_SCOPE) $(PYTEST_ARGS)

# runs river stories tests with query profiling
test-river:
	docker compose exec -T newsblur_web python3 manage.py test apps.reader.test_river_stories --noinput --keepdb -v 2

# Drops this checkout's two test databases so the next make test creates them again. Only for a kept database
# left stale by a branch that rewrote migrations it had already applied: dropping a database is the slow step.
test-reset:
	@NAMES=$$(docker compose exec -T newsblur_web python3 -c "from newsblur_web.test_databases import database_names; print(*database_names())") || exit 1; \
	set -- $$NAMES; \
	case "$$1" in test_newsblur*) ;; *) echo "Unexpected Postgres test database name: $$1"; exit 1;; esac; \
	case "$$2" in nb_test|test???????) ;; *) echo "Unexpected Mongo test database name: $$2"; exit 1;; esac; \
	echo "Dropping test databases $$1 (Postgres) and $$2 (Mongo)"; \
	docker exec newsblur_db_postgres dropdb -U newsblur --if-exists "$$1" && \
	docker exec newsblur_db_mongo mongo --port 29019 --quiet "$$2" --eval "printjson(db.dropDatabase())"

# Lists the kept Postgres test databases of worktrees that no longer exist, since closing a worktree leaves its
# database behind to stay quick. make test-prune CONFIRM=1 drops the listed ones. A worktree counts as existing
# while git lists it or its directory is under .worktree/; newsblur_web/test_databases.py decides the rest. A
# short list of worktrees would class live databases as closed, so any failure to read them stops the prune.
# find -H follows .worktree itself when it is a link to the directory that holds the worktrees.
test-prune:
	@GIT_WORKTREES=$$(git worktree list --porcelain) || { echo "git worktree list failed, so nothing was pruned."; exit 1; }; \
	WORKTREE_PATHS=$$(printf '%s\n' "$$GIT_WORKTREES" | sed -n 's#^worktree ##p'); \
	if [ -z "$$WORKTREE_PATHS" ]; then echo "git worktree list named no worktree, so nothing was pruned."; exit 1; fi; \
	ROOT=$$(printf '%s\n' "$$WORKTREE_PATHS" | head -n 1); \
	WORKTREE_DIRECTORIES=""; \
	if [ -e "$$ROOT/.worktree" ]; then \
		if [ ! -d "$$ROOT/.worktree" ] || ! WORKTREE_DIRECTORIES=$$(find -H "$$ROOT/.worktree" -mindepth 1 -maxdepth 1 -type d); then \
			echo "Could not list $$ROOT/.worktree, so nothing was pruned."; exit 1; \
		fi; \
	fi; \
	WORKTREES=$$(printf '%s\n%s\n' "$$WORKTREE_PATHS" "$$WORKTREE_DIRECTORIES" | sed -n 's#^.*/##p' | sort -u); \
	DATABASES=$$(docker exec newsblur_db_postgres psql -U newsblur -d postgres -Atc "select datname from pg_database where datname like 'test_newsblur_%'") || exit 1; \
	CLOSED=$$(docker compose exec -T newsblur_web python3 -c "import sys; from newsblur_web.test_databases import closed_worktree_postgres_names; print(*closed_worktree_postgres_names(sys.argv[1].split(), sys.argv[2].splitlines()))" "$$DATABASES" "$$WORKTREES") || exit 1; \
	if [ -z "$$CLOSED" ]; then echo "No kept Postgres test databases of closed worktrees."; exit 0; fi; \
	for NAME in $$CLOSED; do \
		case "$$NAME" in test_newsblur_?*) ;; *) echo "Unexpected Postgres test database name: $$NAME"; exit 1;; esac; \
	done; \
	echo "Kept Postgres test databases of closed worktrees:"; \
	printf '  %s\n' $$CLOSED; \
	if [ "$(CONFIRM)" != "1" ]; then echo "Run make test-prune CONFIRM=1 to drop them."; exit 0; fi; \
	for NAME in $$CLOSED; do \
		echo "Dropping $$NAME"; \
		docker exec newsblur_db_postgres dropdb -U newsblur --if-exists "$$NAME" || exit 1; \
	done

keys:
	@if [ -f "config/certificates/localhost.pem" ]; then \
		$(call log,~SB~FG✓ SSL certificates already exist~ST); \
	else \
		mkdir -p config/certificates; \
		openssl dhparam -out config/certificates/dhparam-2048.pem 2048; \
		openssl req -x509 -nodes -new -sha256 -days 1024 -newkey rsa:2048 -keyout config/certificates/RootCA.key -out config/certificates/RootCA.pem -subj "/C=US/CN=Example-Root-CA"; \
		openssl x509 -outform pem -in config/certificates/RootCA.pem -out config/certificates/RootCA.crt; \
		openssl req -new -nodes -newkey rsa:2048 -keyout config/certificates/localhost.key -out config/certificates/localhost.csr -subj "/C=US/ST=YourState/L=YourCity/O=Example-Certificates/CN=localhost"; \
		openssl x509 -req -sha256 -days 1024 -in config/certificates/localhost.csr -CA config/certificates/RootCA.pem -CAkey config/certificates/RootCA.key -CAcreateserial -out config/certificates/localhost.crt; \
		cat config/certificates/localhost.crt config/certificates/localhost.key > config/certificates/localhost.pem; \
		if [ "$$(uname)" = "Darwin" ]; then \
			sudo /usr/bin/security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain ./config/certificates/RootCA.crt; \
		elif [ "$$(uname)" = "Linux" ]; then \
			$(call log,~FYInstalling certificate for Linux...~ST); \
			sudo cp ./config/certificates/RootCA.crt /usr/local/share/ca-certificates/newsblur-rootca.crt || true; \
			sudo update-ca-certificates || true; \
			$(call log,~FYCertificate installation attempted. If this fails~FB~SB you may need to manually trust the certificate.~ST); \
		else \
			$(call log,~FRUnknown OS. Please manually trust the certificate at ~SB~FW./config/certificates/RootCA.crt~ST); \
		fi; \
	fi

# Doesn't work yet
mkcert:
	mkdir config/mkcert
	docker run -v $(shell pwd)/config/mkcert:/root/.local/share/mkcert brunopadz/mkcert-docker:latest \
		/bin/sh -c "mkcert -install && \
		mkcert -cert-file /root/.local/share/mkcert/mkcert.pem \
		-key-file /root/.local/share/mkcert/mkcert.key localhost"
	cat config/mkcert/rootCA.pem config/mkcert/rootCA-key.pem > config/certificates/localhost.pem
	sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain ./config/mkcert/rootCA.pem

# Digital Ocean / Terraform
list:
	doctl -t `cat /srv/secrets-newsblur/keys/digital_ocean.token` compute droplet list
sizes:
	doctl -t `cat /srv/secrets-newsblur/keys/digital_ocean.token` compute size list
size: sizes
ratelimit:
	doctl -t `cat /srv/secrets-newsblur/keys/digital_ocean.token` account ratelimit
ansible-deps:
	ansible-galaxy install -p roles -r ansible/roles/requirements.yml --roles-path ansible/roles
tfrefresh:
	terraform -chdir=terraform refresh
plan:
	terraform -chdir=terraform plan -refresh=false
apply:
	terraform -chdir=terraform apply -refresh=false -parallelism=15
inventory:
	./ansible/utils/generate_inventory.py
oldinventory:
	OLD=1 ./ansible/utils/generate_inventory.py
hinventory:
	./ansible/utils/generate_hetzner_inventory.py
# Docker
pull:
	docker pull newsblur/newsblur_python3
	docker pull newsblur/newsblur_node
	docker pull newsblur/newsblur_monitor
	docker pull newsblur/newsblur_mcp

local_build_web:
	docker build $(if $(filter 1 true yes,$(NO_CACHE)),--no-cache,) . --file=docker/newsblur_base_image.Dockerfile --tag=newsblur/newsblur_python3
local_build_web_py313:
	docker build $(if $(filter 1 true yes,$(NO_CACHE)),--no-cache,) . --file=docker/newsblur_base_image.Dockerfile --tag=newsblur/newsblur_python3:py313
local_build_deploy_py313:
	docker tag newsblur/newsblur_python3:py313 newsblur-python3-local:py313 && \
	docker build $(if $(filter 1 true yes,$(NO_CACHE)),--no-cache,) . --file=docker/newsblur_deploy.Dockerfile --build-arg BASE_IMAGE=newsblur-python3-local:py313 --tag=newsblur/newsblur_deploy:py313; \
	STATUS=$$?; docker rmi newsblur-python3-local:py313 >/dev/null 2>&1 || true; exit $$STATUS
local_build_monitor_py313:
	docker build $(if $(filter 1 true yes,$(NO_CACHE)),--no-cache,) . --file=docker/monitor/Dockerfile --tag=newsblur/newsblur_monitor:py313

# Ensure buildx builder exists for multi-platform builds
# The default 'docker' driver doesn't support multi-platform; we need 'docker-container'
buildx_setup:
	@if ! docker buildx inspect newsblur-builder >/dev/null 2>&1; then \
		echo "Creating buildx builder 'newsblur-builder'..."; \
		docker buildx create --name newsblur-builder --driver docker-container --use; \
		docker buildx inspect --bootstrap; \
	else \
		docker buildx use newsblur-builder; \
	fi

# Clean buildx cache (use if builds fail due to disk space)
buildx_clean:
	docker buildx prune -f

BUILDX_NO_CACHE_FLAG := $(if $(filter 1 true yes,$(NO_CACHE)),--no-cache,)

build_web: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --platform linux/amd64,linux/arm64 --file=docker/newsblur_base_image.Dockerfile --tag=newsblur/newsblur_python3
build_node: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --platform linux/amd64,linux/arm64 --file=docker/node/Dockerfile --tag=newsblur/newsblur_node
build_monitor: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --platform linux/amd64,linux/arm64 --file=docker/monitor/Dockerfile --tag=newsblur/newsblur_monitor
build_deploy: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --platform linux/amd64,linux/arm64 --file=docker/newsblur_deploy.Dockerfile --tag=newsblur/newsblur_deploy
build_mcp: buildx_setup
	docker buildx build ./newsblur_mcp $(BUILDX_NO_CACHE_FLAG) --platform linux/amd64,linux/arm64 --file=newsblur_mcp/Dockerfile --tag=newsblur/newsblur_mcp
build: build_web build_node build_monitor build_deploy build_mcp
push_web: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=docker/newsblur_base_image.Dockerfile --tag=newsblur/newsblur_python3
push_web_py313: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=docker/newsblur_base_image.Dockerfile --tag=newsblur/newsblur_python3:py313
push_node: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=docker/node/Dockerfile --tag=newsblur/newsblur_node
push_monitor: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=docker/monitor/Dockerfile --tag=newsblur/newsblur_monitor
push_monitor_py313: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=docker/monitor/Dockerfile --tag=newsblur/newsblur_monitor:py313
push_deploy: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=docker/newsblur_deploy.Dockerfile --tag=newsblur/newsblur_deploy
push_deploy_py313: buildx_setup
	docker buildx build . $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=docker/newsblur_deploy.Dockerfile --build-arg BASE_IMAGE=newsblur/newsblur_python3:py313 --tag=newsblur/newsblur_deploy:py313
push_py313: push_web_py313 push_deploy_py313 push_monitor_py313
push_mcp: buildx_setup
	docker buildx build ./newsblur_mcp $(BUILDX_NO_CACHE_FLAG) --push --platform linux/amd64,linux/arm64 --file=newsblur_mcp/Dockerfile --tag=newsblur/newsblur_mcp
push_cli:
	gh workflow run publish-cli.yml -f dry_run=false
push_images: push_web push_node push_monitor push_deploy push_mcp
push: push_images

# Tasks
deploy_web:
	ansible-playbook ansible/deploy.yml -l app
deploy: deploy_web
app: deploy_web
web: deploy_web
deploy_static:
	ansible-playbook ansible/deploy.yml -l app --tags static
static: deploy_static
deploy_mcp:
	ansible-playbook ansible/playbooks/deploy_mcp.yml
mcp: deploy_mcp
deploy_node:
	ansible-playbook ansible/deploy.yml -l node
node: deploy_node
deploy_task:
	ansible-playbook ansible/deploy.yml -l task
task: deploy_task
celery: deploy_task
# Makefile: deploy, celery and staging already migrate first (ansible/playbooks/deploy_migrate.yml); this runs only that step.
deploy_migrate:
	ansible-playbook ansible/deploy.yml -l app --tags migrate
deploy_www:
	ansible-playbook ansible/deploy.yml -l haproxy
www: deploy_www
deploy_work:
	ansible-playbook ansible/deploy.yml -l work
work: deploy_work
deploy_monitor:
	ansible-playbook ansible/deploy.yml -l db
monitor: deploy_monitor
deploy_staging:
	ansible-playbook ansible/deploy.yml -l staging
staging: deploy_staging
deploy_blog:
	ansible-playbook ansible/deploy.yml -l blogs
blog: deploy_blog
# Makefile: regenerate the committed blog/_site. The fonts, analytics and comments in
# blog/_includes/head.html and disqus_comments.html only render when JEKYLL_ENV=production.
blog-build:
	cd blog && bundle install --quiet && JEKYLL_ENV=production bundle exec jekyll build
deploy_staging_static: staging_static
staging_static:
	ansible-playbook ansible/deploy.yml -l staging --tags static
test_deploy_staging:
	./utils/load_test_deploy.sh --staging
test_deploy_staging_static:
	./utils/load_test_deploy.sh --staging --static
test_deploy_app:
	./utils/load_test_deploy.sh --app
test_deploy_app_static:
	./utils/load_test_deploy.sh --app --static
test_haproxy:
	./utils/test_haproxy_toggle.sh
test_haproxy_staging:
	./utils/test_haproxy_toggle.sh --staging
celery_restart:
	ansible-playbook ansible/deploy.yml -l task --tags restart
work_restart:
	ansible-playbook ansible/deploy.yml -l work --tags restart
celery_stop:
	ansible-playbook ansible/deploy.yml -l task --tags stop
deploy_sentry:
	ansible-playbook ansible/setup.yml -l sentry -t sentry
enable:
	ansible-playbook ansible/playbooks/enable_app.yml
maintenance_on:
	ansible-playbook ansible/deploy.yml -l web --tags maintenance_on
maintenance_off:
	ansible-playbook ansible/deploy.yml -l web --tags maintenance_off
env:
	ansible-playbook ansible/setup.yml -l app,task --tags env

# Provision
firewall:
	ansible-playbook ansible/all.yml -l db --tags ufw
oldfirewall:
	ANSIBLE_CONFIG=/srv/newsblur/ansible.old.cfg ansible-playbook ansible/all.yml  -l db --tags firewall
repairmongo:
	sudo docker run -v "/srv/newsblur/docker/volumes/db_mongo:/data/db" mongo:4.0 mongod --repair --dbpath /data/db
mongodump:
	docker exec -t newsblur_db_mongo mongodump --port 29019 -d newsblur -o /data/mongodump
	cp -fr docker/volumes/db_mongo/mongodump docker/volumes/mongodump
# docker exec -t newsblur_db_mongo cp -fr /data/db/mongodump /data/mongodump
# docker exec -t newsblur_db_mongo rm -fr /data/db/
mongorestore:
	cp -fr docker/volumes/mongodump docker/volumes/db_mongo/
	docker exec -t newsblur_db_mongo mongorestore --port 29019 -d newsblur /data/db/mongodump/newsblur
pgrestore:
	docker exec -t newsblur_db_postgres bash -c "psql -U newsblur -c 'CREATE DATABASE newsblur_prod;'; pg_restore -U newsblur --role=newsblur --dbname=newsblur_prod /var/lib/postgresql/data/backup_postgresql_2023-10-10-04-00.sql.sql"
redisrestore:
	docker exec -t newsblur_db_redis bash -c "redis-cli -p 6579 --pipe < /data/backup_db_redis_user_2023-10-21-04-00.rdb.gz"
	docker exec -t newsblur_db_redis bash -c "redis-cli -p 6579 --pipe < /data/backup_db_redis_story2_2023-10-21-04-00.rdb.gz"
index_feeds:
	docker exec -t newsblur_web ./manage.py index_feeds
index_stories:
	docker exec -t newsblur_web ./manage.py index_stories -R

# performance tests
perf-cli:
	locust -f perf/locust.py --headless -u $(users) -r $(rate) --run-time 5m --host=$(host)

perf-ui:
	locust -f perf/locust.py

perf-docker:
	docker build . --file=./perf/Dockerfile --tag=perf-docker
	docker run -it -p 8089:8089 perf-docker locust -f locust.py

clean:
	find . -name \*.pyc -delete

# API testing with authenticated curl
# Usage: make api URL=/reader/feeds
# Usage: make api URL=/reader/feeds CURL_ARGS="-X POST -d 'foo=bar'"
api:
	@WORKSPACE_NAME=$$(basename "$$(pwd)"); \
	if [ -d ".git" ]; then \
		CONTAINER_NAME="newsblur_web"; \
		API_BASE_URL="https://localhost"; \
	else \
		CONTAINER_NAME="newsblur_web_$$WORKSPACE_NAME"; \
		HASH=$$(echo -n "$$WORKSPACE_NAME" | md5 | head -c 4); \
		PORT_OFFSET=$$((0x$$HASH % 900 + 100)); \
		HTTPS_PORT=$$((8443 + $$PORT_OFFSET)); \
		API_BASE_URL="https://localhost:$$HTTPS_PORT"; \
	fi; \
	if [ ! -f .dev_session ]; then \
		$(call log,~FYGenerating dev session...~ST); \
		docker exec -t $$CONTAINER_NAME ./manage.py generate_dev_session; \
	fi; \
	SESSION_ID=$$(cat .dev_session); \
	$(call log,~FCUsing container: ~SB~FW$$CONTAINER_NAME~SN~FC~SB URL: ~FW$$API_BASE_URL$(URL)~ST); \
	curl -sk -H "Cookie: newsblur_sessionid=$$SESSION_ID" $$API_BASE_URL$(URL) $(CURL_ARGS)

grafana-dashboards:
	uv run python utils/grafana_backup.py

# Off-site backup to Home Assistant box
# Hardware: Intel Celeron N5105, 3.6GB RAM, HAOS (Alpine-based)
# SSH: key-based auth via Advanced SSH & Web Terminal add-on (protection mode off)
# Backup drive: WD 12TB at /media/newsblur-backup (ext4, label=newsblur-backup)
#   UUID: ef981d62-7a0b-4858-9ee9-38db68f1e46f, mounted on-demand (not at boot — prevents 24/7 spinning)
# Scripts/keys persist in /config/scripts/ (/root/.ssh/ is ephemeral, don't use it)
# Python venv at /config/scripts/venv (boto3 for S3 downloads); setup_cron.sh rebuilds it
#   whenever an add-on update ships a new Python (3.12 -> 3.14 orphaned it in 2026)
# Cron job in SSH add-on: nightly 6am, run_offsite_backup.sh mounts the drive, runs
#   offsite_pull.sh, then unmounts and deauthorizes USB. Nothing may keep a file open on
#   the drive at unmount time: until Oct 2026 the cron line logged onto the drive, every
#   umount failed, and the lazy-unmount fallback cut power under the live filesystem.
# Installed by /config/scripts/setup_cron.sh, which MUST run on add-on startup via the
#   add-on's init_commands option: the crontab and crond live inside the add-on container
#   and vanish on every add-on auto-update or reboot. init_commands was never set and
#   backups silently stopped Apr-Sep 2026. setup_cron.sh now sets it via the Supervisor API.
# Dead man's switch: offsite_pull.sh uploads offsite_backup/{started,completed}.json to the
#   S3 backup bucket; utils/monitor_offsite_backup.py (daily cron on htask-work-1, see
#   ansible/roles/celery_task) emails if they go stale, so a dead cron here gets noticed.
# HAOS gotchas:
#   - SSH add-on runs in a container, not on the host
#   - For host-level ops (mount, fdisk): docker run --rm --privileged --pid=host alpine nsenter -t 1 -m -- <cmd>
#   - No scp/sftp subsystem (Dropbear), use: cat file | ssh host "cat > path"
#   - No pip (externally-managed), use venv
#   - "ha os datadisk move" moves the HA data partition -- do NOT use for backup drives
# Troubleshooting:
#   ssh root@192.168.1.27 "tail -50 /media/newsblur-backup/backup.log"
#   ssh root@192.168.1.27 "du -sh /media/newsblur-backup/*"
#   ssh root@192.168.1.27 "df -h /media/newsblur-backup"
#   ssh root@192.168.1.27 "crontab -l; pgrep -x crond"   (empty crontab = init_commands not run)
#   ssh root@192.168.1.27 "tail -20 /config/scripts/offsite_backup_runs.log"   (mount/unmount per run, off the drive)
#   The backup.log/backup_run.log paths above only exist with the drive mounted; without it
#   /media/newsblur-backup is an empty directory on HA's eMMC. Mount it first with
#   ssh root@192.168.1.27 /config/scripts/mount_backup_drive.sh (or use make offsite-backup-status).
HA_HOST := root@192.168.1.27
HA_SCRIPTS := /config/scripts

offsite-backup-install:
	@$(call log,~FB---> Installing off-site backup on HA box~ST)
	ssh $(HA_HOST) "mkdir -p $(HA_SCRIPTS)"
	cat utils/backups/offsite_pull.sh | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/offsite_pull.sh"
	ssh $(HA_HOST) "chmod +x $(HA_SCRIPTS)/offsite_pull.sh"
	cat utils/backups/run_offsite_backup.sh | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/run_offsite_backup.sh"
	ssh $(HA_HOST) "chmod +x $(HA_SCRIPTS)/run_offsite_backup.sh"
	cat utils/backups/offsite_status.py | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/offsite_status.py"
	cat utils/backups/offsite_verify.py | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/offsite_verify.py"
	cat utils/backups/mount_backup_drive.sh | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/mount_backup_drive.sh"
	ssh $(HA_HOST) "chmod +x $(HA_SCRIPTS)/mount_backup_drive.sh"
	cat utils/backups/unmount_backup_drive.sh | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/unmount_backup_drive.sh"
	ssh $(HA_HOST) "chmod +x $(HA_SCRIPTS)/unmount_backup_drive.sh"
	cat utils/backups/setup_cron.sh | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/setup_cron.sh"
	ssh $(HA_HOST) "chmod +x $(HA_SCRIPTS)/setup_cron.sh"
	cat /srv/secrets-newsblur/keys/docker.key | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/docker.key"
	ssh $(HA_HOST) "chmod 600 $(HA_SCRIPTS)/docker.key"
	@awk -F= '/aws_access_key_id/{print $$2}' /srv/secrets-newsblur/keys/aws.s3.token | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/aws_s3_credentials"
	@awk -F= '/aws_secret_access_key/{print $$2}' /srv/secrets-newsblur/keys/aws.s3.token | ssh $(HA_HOST) "cat >> $(HA_SCRIPTS)/aws_s3_credentials"
	ssh $(HA_HOST) "chmod 600 $(HA_SCRIPTS)/aws_s3_credentials"
	@sed -n 's/^MAILGUN_ACCESS_KEY = "\(.*\)"/\1/p' /srv/secrets-newsblur/settings/common_settings.py | ssh $(HA_HOST) "cat > $(HA_SCRIPTS)/mailgun_credentials"
	@sed -n 's/^MAILGUN_SERVER_NAME = "\(.*\)"/\1/p' /srv/secrets-newsblur/settings/common_settings.py | ssh $(HA_HOST) "cat >> $(HA_SCRIPTS)/mailgun_credentials"
	ssh $(HA_HOST) "chmod 600 $(HA_SCRIPTS)/mailgun_credentials"
	@$(call log,~FB---> Setting up Python venv with boto3 on HA box~ST)
	ssh $(HA_HOST) "python3 -m venv $(HA_SCRIPTS)/venv && $(HA_SCRIPTS)/venv/bin/pip install boto3 requests"
	@$(call log,~FB---> Installing cron job~ST)
	ssh $(HA_HOST) "$(HA_SCRIPTS)/setup_cron.sh"
	@$(call log,~FG---> Off-site backup installed. Cron runs nightly at 6am.~ST)

# Pass MONGO=1 to force a full MongoDB dump on a day other than the weekly
# MONGO_BACKUP_DAY in offsite_pull.sh (takes 12+ hours, so run it detached):
#   make offsite-backup MONGO=1
offsite-backup:
	@$(call log,~FB---> Running off-site backup pull~ST)
	ssh $(HA_HOST) "$(HA_SCRIPTS)/run_offsite_backup.sh $(if $(MONGO),--force-mongo)"

# The pgrep patterns are bracketed ('[o]ffsite_pull.sh') so they don't match the
# remote shell running this very command, which also contains the script names.
# Without the bracket, pgrep -f always matched itself, the status always said
# "backup in progress", and the drive was never unmounted after a status check.
# A failed mount stops here: reading the bare mount point on HA's eMMC reported
# "last backup March 31" in Oct 2026 while the nightly backups were fine.
offsite-backup-status:
	@ssh $(HA_HOST) "if ! $(HA_SCRIPTS)/mount_backup_drive.sh > /dev/null; then echo 'Backup drive did not mount, so there is no status to show'; $(HA_SCRIPTS)/unmount_backup_drive.sh > /dev/null; exit 1; fi; echo '=== Backup runs ==='; tail -6 $(HA_SCRIPTS)/offsite_backup_runs.log 2>/dev/null; echo; echo '=== Backup log ==='; tail -15 /media/newsblur-backup/backup.log 2>/dev/null; echo; echo '=== Mongo stream ==='; tail -5 /media/newsblur-backup/backup_run.log 2>/dev/null; echo; /config/scripts/venv/bin/python3 /config/scripts/offsite_status.py; if pgrep -f '[r]un_offsite_backup.sh|[o]ffsite_pull.sh' > /dev/null 2>&1; then echo '  (drive left mounted — backup in progress)'; else $(HA_SCRIPTS)/unmount_backup_drive.sh > /dev/null; fi"

offsite-backup-uninstall:
	@$(call log,~FY---> Removing off-site backup from HA box~ST)
	ssh $(HA_HOST) "rm -f $(HA_SCRIPTS)/offsite_pull.sh $(HA_SCRIPTS)/run_offsite_backup.sh $(HA_SCRIPTS)/docker.key"
	@$(call log,~FG---> Removed. Don't forget to remove shell_command + automation from HA config.~ST)
