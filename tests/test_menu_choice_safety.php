<?php

declare(strict_types=1);

namespace bbsengine6\menu {
    function hook_buildchoices($choices = []): array
    {
        return [
            ["name" => "home", "title" => "Home", "url" => "/"],
            ["name" => "docs", "title" => "Docs", "url" => "https://example.com/docs"],
            ["name" => "script", "title" => "Bad", "url" => "javascript:alert(1)"],
            ["name" => "protocol", "title" => "Bad", "url" => "//"],
            ["name" => ["bad"], "title" => "Bad", "url" => "/safe"],
            ["name" => "bad-title", "title" => ["bad"], "url" => "/safe"],
        ];
    }
}

namespace {

if (!defined('PEAR_LOG_DEBUG')) {
    define('PEAR_LOG_DEBUG', 7);
}
require_once(__DIR__ . '/../php/util.php');
require_once(__DIR__ . '/../php/bbsengine6config.php');

$choices = \bbsengine6\menu\buildchoices([]);
$names = array_column($choices, 'name');
$passed = 0;
$failed = 0;

function menu_test(bool $condition, string $message): void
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

menu_test($names === ['home', 'docs'], 'keeps safe root-relative and HTTPS choices');
menu_test(!in_array('script', $names, true), 'drops JavaScript-scheme choices');
menu_test(!in_array('protocol', $names, true), 'drops malformed protocol-relative choices');
menu_test(count($choices) === 2, 'drops malformed name and title values');

echo "Passed: {$passed}; failed: {$failed}\n";
exit($failed === 0 ? 0 : 1);

}

?>
