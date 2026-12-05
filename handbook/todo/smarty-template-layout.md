# bbsengine6 Smarty template layout (deferred)

Status: decided, deferred. Not built. Do not start until the message-template work is done.

## Problem

`bbsengine6/skin/` sits at the top level, next to `php/`, `engine/` and `www/`. The name is ambiguous: it reads as a
skin for the whole project, not as the engine's Smarty templates. The directory holds `tmpl/` (Smarty templates) and
`scss/` and `css/` (stylesheets).

## Decision

1. **Move the Smarty templates to `smarty/templates/`.** `smarty/` already holds the engine's Smarty plugins, so the
   templates sit beside their plugins, and the name says what they are.
2. **Leave `skin/scss` and `skin/css` alone.** They are stylesheets, not Smarty templates, and are out of scope.
3. **Do the move as a planned change**, with its own commit and deploy note, because the path is part of the deploy
   contract.

## Known references to update (from a read-only survey)

- `php/bbsengine6config.php:251`: `extra()` returns `dirname(__DIR__) . "/skin/tmpl/"`.
- `engine/router.php` (comments at 105, 816, 821) and `engine/serve-tmpl.php` (149, 164, 179): the template root.
- `skin/tmpl/Makefile` and `skin/Makefile`: the staging targets (`ENGINESTAGE`/`ENGINEPROD`) that copy to the deployed engine.
- Root `Makefile:134-136` (`skin-prod`) and `Makefile:324`.
- `php/test_breadcrumbs.php`, `php/test_teos_plugin_configless.php`, `php/test_smarty_template.php`: hard-coded paths.
- `www/org/config-prod.php`, `www/com/config-prod.php`, `www/org/skin/tmpl/Makefile`: site configs that include the path.
- Handbook and changelog mentions (`handbook/SMOOTHSTATE.md`, `handbook/specs/decisions.md`, `CHANGELOG.md`): docs only.

## Steps (when resumed)

1. Survey again; the list above is from one read and may be stale.
2. Add the new directory, and make the engine's template root point at it, with a test that the template root resolves.
3. Update the staging Makefiles so the deployed engine gets the templates at the new path, and check a staged build.
4. Update the references above, and the www site configs.
5. Remove the old `skin/tmpl/` only after the staged build passes.
6. Commit in steps: root path, Makefiles, site configs, docs.

## Out of scope

- `skin/scss` and `skin/css`.
- The message templates (see `message-display.md`). They live in each game's package, not in this directory.
