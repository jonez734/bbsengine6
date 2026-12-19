<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("config.php");
require_once("engine.php");
require_once("session.php");
require_once("pathutils.php");

\bbsengine6\session\start();
\bbsengine6\setcurrentpage("documentation");

$version = $_GET["version"] ?? null;
$path = bbsengine6_org_resolve_version_directory($version, \config\DOCUMENTROOT);
if ($path === false || !is_readable($path)) {
    \bbsengine6\util\logentry("org.dir: invalid or unavailable version directory");
    \bbsengine6\page\error("Documentation directory not found.", 404);
    exit;
}

$entries = @scandir($path);
if (!is_array($entries)) {
    \bbsengine6\util\logentry("org.dir: failed to enumerate version directory");
    \bbsengine6\page\error("Documentation directory is unavailable.", 500);
    exit;
}

$items = [];
foreach ($entries as $entry) {
    if ($entry === "." || $entry === ".." || $entry === "" || $entry[0] === ".") {
        continue;
    }

    $entryPath = $path . DIRECTORY_SEPARATOR . $entry;
    if (is_link($entryPath) || !is_readable($entryPath)) {
        continue;
    }
    $isDirectory = is_dir($entryPath);
    if (!$isDirectory && !is_file($entryPath)) {
        continue;
    }

    $items[] = [
        "name" => $entry . ($isDirectory ? "/" : ""),
        "href" => rawurlencode($entry) . ($isDirectory ? "/" : ""),
    ];
}

$data = [
    "title" => "bbsengine6 documentation",
    "version" => $version,
    "items" => $items,
];

\bbsengine6\displaypage($data, "dir.tmpl");

?>
