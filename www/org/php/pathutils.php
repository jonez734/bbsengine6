<?php

/** Resolve a single version directory under DOCUMENTROOT. */
function bbsengine6_org_resolve_version_directory($version, $documentRoot): string|false
{
    if (!is_string($version)
        || preg_match('/\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\z/', $version) !== 1
        || $version === '.'
        || $version === '..') {
        return false;
    }

    $path = \bbsengine6\util\safe_path_web(
        [$version],
        ['base_dir' => $documentRoot, 'must_exist' => true]
    );

    return is_string($path) && is_dir($path) ? $path : false;
}

/** Resolve a stored release filepath inside RELEASESDIR. */
function bbsengine6_org_resolve_release_file($relativePath, $releaseRoot): string|false
{
    if (!is_string($relativePath)
        || $relativePath === ''
        || strlen($relativePath) > 4096
        || strpos($relativePath, "\0") !== false) {
        return false;
    }

    foreach (preg_split('#[\\\\/]#', $relativePath) as $segment) {
        if ($segment === "." || $segment === "..") {
            return false;
        }
    }

    $path = \bbsengine6\util\safe_path_web(
        [$relativePath],
        ['base_dir' => $releaseRoot, 'must_exist' => true]
    );

    return is_string($path) && is_file($path) && is_readable($path) ? $path : false;
}

?>
