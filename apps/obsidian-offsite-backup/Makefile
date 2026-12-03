APP_NAME := obsidian-offsite-backup
DIFF_MODE := --package apps/obsidian-offsite-backup/manifests
APP_TESTS := apps/obsidian-livesync/tests apps/obsidian-offsite-backup/home/tests
export RUN_ID
ifeq ($(PROFILE),home-pilot)
include $(dir $(lastword $(MAKEFILE_LIST)))../common.mk
.PHONY: home-backup restore-check
home-backup:
	cd $(ROOT) && $(PYTHON) apps/obsidian-offsite-backup/home/pilot.py backup --run "$$RUN_ID"
restore-check:
	cd $(ROOT) && $(PYTHON) apps/obsidian-offsite-backup/home/pilot.py restore --run "$$RUN_ID"
else
include $(dir $(lastword $(MAKEFILE_LIST)))../gitops.mk
endif
