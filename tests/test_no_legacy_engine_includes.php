<?php

declare(strict_types=1);

$root = realpath(__DIR__ . '/..');
$legacyHelper = realpath($root . '/www/org/php/bbsengine4.php');
$pattern = '/\b(?:require|include)(?:_once)?\s*\(?\s*(["\'])[^"\']*bbsengine[45]\.php\1/i';
$failures = [];

$iterator = new RecursiveIteratorIterator(
    new RecursiveDirectoryIterator($root, FilesystemIterator::SKIP_DOTS)
);
foreach ($iterator as $file) {
    if (!$file->isFile() || strtolower($file->getExtension()) !== 'php') {
        continue;
    }
    $path = $file->getRealPath();
    if ($path === false || $path === $legacyHelper || str_contains($path, DIRECTORY_SEPARATOR . 'vendor' . DIRECTORY_SEPARATOR)) {
        continue;
    }
    $source = file_get_contents($path);
    if (is_string($source) && preg_match($pattern, $source) === 1) {
        $failures[] = str_replace($root . DIRECTORY_SEPARATOR, '', $path);
    }
}

if ($failures !== []) {
    fwrite(STDERR, "Active PHP includes still refer to the old engine files:\n");
    foreach ($failures as $failure) {
        fwrite(STDERR, "  - {$failure}\n");
    }
    exit(1);
}

$pythonRoot = $root . '/py/src';
$pythonFailures = [];
$pythonIterator = new RecursiveIteratorIterator(
    new RecursiveDirectoryIterator($pythonRoot, FilesystemIterator::SKIP_DOTS)
);
foreach ($pythonIterator as $file) {
    if (!$file->isFile() || strtolower($file->getExtension()) !== 'py') {
        continue;
    }
    $path = $file->getRealPath();
    $source = $path === false ? false : file_get_contents($path);
    if (is_string($source)
        && preg_match('/^\s*(?:from\s+bbsengine[45]\b|import\s+bbsengine[45]\b)/m', $source) === 1) {
        $pythonFailures[] = str_replace($root . DIRECTORY_SEPARATOR, '', $path);
    }
}
if ($pythonFailures !== []) {
    fwrite(STDERR, "Active bbsengine6 Python modules still import an old engine:\n");
    foreach ($pythonFailures as $failure) {
        fwrite(STDERR, "  - {$failure}\n");
    }
    exit(1);
}

$orgPhpRoot = $root . '/www/org/php';
$legacyGlobalCalls = [];
foreach (glob($orgPhpRoot . '/*.php') ?: [] as $path) {
    if (basename($path) === 'bbsengine4.php') {
        continue;
    }
    $source = file_get_contents($path);
    if (is_string($source)
        && preg_match('/(?<!\\\\)\b(?:dbconnect|startsession|flag|getpage|displayredirectpage|displaypermissiondenied|displayerrormessage)\s*\(/', $source) === 1) {
        $legacyGlobalCalls[] = basename($path);
    }
}
if ($legacyGlobalCalls !== []) {
    fwrite(STDERR, "Org endpoints still call old global helper APIs:\n");
    foreach ($legacyGlobalCalls as $failure) {
        fwrite(STDERR, "  - {$failure}\n");
    }
    exit(1);
}

echo "PASS: active bbsengine6 PHP/Python use no old-engine includes or org globals\n";

?>
