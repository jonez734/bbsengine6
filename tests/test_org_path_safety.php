<?php

declare(strict_types=1);

if (!defined('PEAR_LOG_DEBUG')) {
    define('PEAR_LOG_DEBUG', 7);
}

require_once(__DIR__ . '/../php/util.php');
require_once(__DIR__ . '/../www/org/php/pathutils.php');

$passed = 0;
$failed = 0;

function path_test(bool $condition, string $message): void
{
    global $passed, $failed;
    if ($condition) {
        $passed++;
        echo "PASS: {$message}\n";
    } else {
        $failed++;
        echo "FAIL: {$message}\n";
    }
}

function remove_test_tree(string $path): void
{
    if (is_link($path) || is_file($path)) {
        unlink($path);
        return;
    }
    if (!is_dir($path)) {
        return;
    }
    foreach (new DirectoryIterator($path) as $entry) {
        if ($entry->isDot()) {
            continue;
        }
        remove_test_tree($entry->getPathname());
    }
    rmdir($path);
}

$root = sys_get_temp_dir() . '/bbsengine6-path-' . bin2hex(random_bytes(8));
$outside = $root . '-outside';
if (!mkdir($root, 0700) || !mkdir($outside, 0700)) {
    fwrite(STDERR, "could not create isolated path test directories\n");
    exit(2);
}

try {
    mkdir($root . '/v6', 0700);
    mkdir($root . '/releases', 0700);
    file_put_contents($root . '/releases/safe.zip', 'fixture');
    file_put_contents($outside . '/secret.txt', 'outside');
    $symlinkCreated = @symlink($outside . '/secret.txt', $root . '/releases/escape.zip');

    path_test(
        bbsengine6_org_resolve_version_directory('v6', $root) === realpath($root . '/v6'),
        'accepts a valid version directory under the document root'
    );
    foreach ([null, ['v6'], '../outside', 'v6/../outside', '/etc', '..', '.'] as $candidate) {
        path_test(
            bbsengine6_org_resolve_version_directory($candidate, $root) === false,
            'rejects unsafe version selector'
        );
    }

    path_test(
        bbsengine6_org_resolve_release_file('safe.zip', $root . '/releases') === realpath($root . '/releases/safe.zip'),
        'accepts a readable release file inside RELEASESDIR'
    );
    path_test(
        bbsengine6_org_resolve_release_file('../secret.txt', $root . '/releases') === false,
        'rejects traversal outside RELEASESDIR'
    );
    path_test(
        !$symlinkCreated || bbsengine6_org_resolve_release_file('escape.zip', $root . '/releases') === false,
        $symlinkCreated ? 'rejects a symlink resolving outside RELEASESDIR' : 'symlink escape test skipped (symlink unavailable)'
    );
    path_test(
        bbsengine6_org_resolve_release_file(['safe.zip'], $root . '/releases') === false,
        'rejects array-shaped file paths'
    );

    $dirSource = file_get_contents(__DIR__ . '/../www/org/php/dir.php');
    $downloadSource = file_get_contents(__DIR__ . '/../www/org/php/download.php');
    path_test(str_contains($dirSource, 'bbsengine6_org_resolve_version_directory'), 'directory endpoint uses the safe resolver');
    path_test(str_contains($downloadSource, 'bbsengine6_org_resolve_release_file'), 'download endpoint uses the safe resolver');
} finally {
    remove_test_tree($root);
    remove_test_tree($outside);
}

echo "Passed: {$passed}; failed: {$failed}\n";
exit($failed === 0 ? 0 : 1);

?>
