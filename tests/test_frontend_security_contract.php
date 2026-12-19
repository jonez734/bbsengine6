<?php

declare(strict_types=1);

$root = realpath(__DIR__ . '/..');
$checks = [
    'js/bbsengine6.js' => [
        'no JSONP transport' => ['pattern' => '/dataType\s*:\s*["\']jsonp/', 'expected' => false],
        'no callback placeholder' => ['pattern' => '/callback=\?/', 'expected' => false],
        'bounded numeric polling interval' => '/Number\.isFinite\(interval\)/',
        'bounded upper polling interval' => '/MAX_INTERVAL_MS/',
        'topbar update catches request failures' => '/updatetopbaritem:[\s\S]*?catch\s*\(error\)/',
    ],
    'js/topbar.js' => [
        'JSON transport' => '/dataType:\s*["\']json["\']/',
        'no JSONP callback' => ['pattern' => '/callback=\?/', 'expected' => false],
        'status inserted as text' => '/\.text\("\["\s*\+\s*status\s*\+\s*"\]"\)/',
    ],
    'js/clock.js' => [
        'clock output uses text sinks' => '/\.find\(["\']\.currenthours["\']\)\.text\(/',
    ],
    'js/redirectpage.js' => [
        'countdown reads text' => '/counterspan\.text\(\)/',
        'countdown writes text' => '/counterspan\.text\(counterval\)/',
        'countdown bounds malformed or extreme values' => '/counterval\s*<\s*0.*counterval\s*>\s*3600/s',
    ],
    'www/org/js/clock.js' => [
        'uses bbsengine6 singleton instead of legacy global' => ['pattern' => '/getbbsengine\s*\(/', 'expected' => false],
        'clock output uses text sinks' => '/\.find\(["\']\.currenthours["\']\)\.text\(/',
    ],
    'php/bbsengine6config.php' => [
        'menu hook choices pass safe URL validation' => '/safeMenuUrl\(\$choice\[.url.\]\s*\?\?\s*null\)/',
    ],
    'skin/tmpl/topbar-choices.tmpl' => [
        'choice URL is escaped for HTML attribute context' => "~\\\$choice\\.url\\|escape:'html'~",
        'choice title and name are HTML escaped' => "~\\\$choice\\.(?:title|name)\\|escape:'html'~",
    ],
];

$passed = 0;
$failed = 0;
foreach ($checks as $relativePath => $rules) {
    $source = file_get_contents($root . '/' . $relativePath);
    foreach ($rules as $description => $rule) {
        $pattern = is_array($rule) ? $rule['pattern'] : $rule;
        $expected = is_array($rule) ? $rule['expected'] : true;
        $matched = is_string($source) && preg_match($pattern, $source) === 1;
        if ($matched === $expected) {
            $passed++;
            echo "PASS: {$relativePath}: {$description}\n";
        } else {
            $failed++;
            echo "FAIL: {$relativePath}: {$description}\n";
        }
    }
}

echo "Passed: {$passed}; failed: {$failed}\n";
exit($failed === 0 ? 0 : 1);

?>
