.PHONY: all clean convert-tmpl help stage

# Default target
all: stage

# Stage handbook sources to HANDBOOKDIR for runtime rendering by
# engine/router.php via \bbsengine6\markdown\parseDocument
# (request-time path, matching teos's teospath chain). The router
# reads .md files directly from TEOSDIR (set by the URI-prefix
# detection in engine/router.php's HTTP entry point to the matched
# /handbook/<v>/ tree), so this rsync MUST include them — no
# install-time conversion happens anywhere in the chain.
#
# Writes to $(WWWSTAGE)html/handbook/$(VERSION)/ (exported by the
# root Makefile) so a sibling handbook-deploy-prod target can ssh
# the staged tree to $(WWWPROD)html/handbook/$(VERSION)/ on merlin
# without any fs bind-mount assumption. Uses $(RSYNC) (also
# exported) for the --rsh=ssh + chmod consistency with the rest of
# the deploy chain.
stage:
	@echo "Staging handbook sources..."
	@mkdir -p $(WWWSTAGE)html/handbook/$(VERSION)/
	@$(RSYNC) --exclude '*.pyc' \
		--exclude '__pycache__' \
		--exclude '.sass-cache' \
		--exclude 'Makefile' \
		--exclude '.*' \
		. $(WWWSTAGE)html/handbook/$(VERSION)/
	@echo "✓ Handbook sources staged to $(WWWSTAGE)html/handbook/$(VERSION)/"

# DEPRECATED manual compatibility target. The default stage/deploy path copies
# Markdown for request-time PHP rendering and does not run this converter.
convert-tmpl:
	@echo "DEPRECATED: convert-tmpl is a legacy helper; install the bbsengine6 legacy-md2tpl extra to use it." >&2
	@echo "Converting markdown files to Smarty templates..."
	@find . -name "*.md" -not -name "*.md~" | while read f; do \
		PYTHONPATH=/home/opencode/data/work/bbsengine6/py/src python3 -m bbsengine6.md2tpl "$$f"; \
	done
	@echo "✓ Template conversion complete"

# Clean up generated files and backups
clean:
	@echo "Cleaning up..."
	-find . -name "*.md~" -delete
	-find . -name "*.bak" -delete
	-find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@echo "✓ Cleanup complete"

# Display help
help:
	@echo "Handbook Makefile targets:"
	@echo "  make stage          - Stage handbook sources (.md etc.) to HANDBOOKDIR for runtime rendering"
	@echo "  make convert-tmpl  - DEPRECATED: legacy Markdown-to-Smarty conversion helper"
	@echo "  make clean         - Remove backup files and temp content"
	@echo "  make help          - Display this help message"
	@echo ""
	@echo "Usage:"
	@echo "  make                      # Stage handbook sources (default)"
	@echo "  make stage                # Same as default"
