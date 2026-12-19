<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("config.php");
require_once("engine.php");
require_once("session.php");
require_once("database.php");
require_once("libmember.php");
require_once("bbsenginedotorg.php");
require_once("pathutils.php");

\bbsengine6\session\start();

if (($_SERVER["REQUEST_METHOD"] ?? "") !== "GET") {
    header("Allow: GET");
    http_response_code(405);
    header("Content-Type: text/plain; charset=UTF-8");
    echo "Method Not Allowed";
    exit;
}

$name = $_GET["name"] ?? null;
if (!is_string($name) || $name === "" || strlen($name) > 4096 || strpos($name, "\0") !== false) {
    http_response_code(400);
    header("Content-Type: text/plain; charset=UTF-8");
    echo "Invalid file request";
    exit;
}

try {
    $pdo = \bbsengine6\database\connect(\bbsengine6\database\getDSN());
    $stmt = $pdo->prepare("SELECT * FROM repo.file WHERE filepath = :filepath");
    $stmt->execute([":filepath" => $name]);
    $file = $stmt->fetch(\PDO::FETCH_ASSOC);
} catch (\Throwable $e) {
    \bbsengine6\util\logentry("download: failed to load release record");
    http_response_code(500);
    header("Content-Type: text/plain; charset=UTF-8");
    echo "Unable to process download";
    exit;
}

if (!is_array($file)) {
    http_response_code(404);
    header("Content-Type: text/plain; charset=UTF-8");
    echo "File not found";
    exit;
}

if (!accessfile("download", $file)) {
    http_response_code(403);
    header("Content-Type: text/plain; charset=UTF-8");
    echo "Forbidden";
    exit;
}

$resolvedFile = bbsengine6_org_resolve_release_file($file["filepath"] ?? null, RELEASESDIR);
if ($resolvedFile === false) {
    \bbsengine6\util\logentry("download: stored path failed containment or file checks");
    http_response_code(404);
    header("Content-Type: text/plain; charset=UTF-8");
    echo "File not found";
    exit;
}

$filename = basename($resolvedFile);
$asciiFilename = preg_replace('/[^A-Za-z0-9._-]/', '_', $filename) ?: "download";
$contentType = "application/octet-stream";
if (class_exists("finfo")) {
    $finfo = new \finfo(FILEINFO_MIME_TYPE);
    $detectedType = $finfo->file($resolvedFile);
    if (is_string($detectedType) && preg_match('#\A[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+\z#', $detectedType) === 1) {
        $contentType = $detectedType;
    }
}

header("Content-Type: " . $contentType);
header("X-Content-Type-Options: nosniff");
header("Cache-Control: private, no-store");
header("Content-Disposition: attachment; filename=\"{$asciiFilename}\"; filename*=UTF-8''" . rawurlencode($filename));
$size = filesize($resolvedFile);
if (is_int($size) && $size >= 0) {
    header("Content-Length: " . $size);
}

$bytesSent = readfile($resolvedFile);
if ($bytesSent === false) {
    \bbsengine6\util\logentry("download: validated file could not be streamed");
    exit;
}

try {
    $legacyMemberId = getcurrentorgmemberid();
    $update = $pdo->prepare(
        "UPDATE __file SET totaldownloads = COALESCE(totaldownloads, 0) + 1, " .
        "datelastdownloaded = now(), lastdownloadedbyid = :memberid WHERE id = :id"
    );
    $update->execute([
        ":memberid" => $legacyMemberId,
        ":id" => (int)$file["id"],
    ]);
} catch (\Throwable $e) {
    // The transfer already succeeded; a statistics failure must not corrupt it.
    \bbsengine6\util\logentry("download: failed to update download statistics");
}

?>
