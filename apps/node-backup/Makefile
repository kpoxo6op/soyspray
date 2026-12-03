include $(dir $(lastword $(MAKEFILE_LIST)))../common.mk
.PHONY: check diff bootstrap restore-check home-backup
export SNAPSHOT RUN_ID NODE_HOME_IMAGE NODE_HOME_CA_SHA256

check:
	cd $(ROOT) && $(PYTHON) -m unittest discover -s apps/node-backup/tests
	cd $(ROOT) && kubectl kustomize apps/node-backup/argocd >/dev/null
	cd $(ROOT) && kubectl kustomize apps/node-backup >/dev/null

diff:
	cd $(ROOT) && $(PYTHON) -m scripts.app_diff --app node-backup --package apps/node-backup

bootstrap:
	cd $(ROOT) && $(ANSIBLE) apps/node-backup/bootstrap.yml --vault-password-file $(HOME)/.config/soyspray/recovery/vault-password

home-backup:
	cd $(ROOT) && $(PYTHON) apps/node-backup/home_job.py

restore-check:
ifeq ($(PROFILE),home-pilot)
	cd $(ROOT) && $(PYTHON) apps/node-backup/restore.py --profile home-pilot --snapshot "$$SNAPSHOT"
else
	cd $(ROOT) && $(PYTHON) apps/node-backup/restore.py --snapshot "$$SNAPSHOT"
endif

.DEFAULT:
	@printf 'unknown: node-backup has no maintained %s operation yet.\n' "$@" >&2
	@exit 2
