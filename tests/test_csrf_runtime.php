<?php

declare(strict_types=1);

if (!defined('PEAR_LOG_DEBUG')) {
    define('PEAR_LOG_DEBUG', 7);
}

class Log
{
    public static function factory(...$args)
    {
        return new class {
            public function log($message, $priority = null): void
            {
                $GLOBALS['csrf_test_logs'][] = $message;
            }
        };
    }
}

require_once(__DIR__ . '/../php/util.php');

$passed = 0;
$failed = 0;

function csrf_test(bool $condition, string $message): void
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

ini_set('session.save_path', sys_get_temp_dir());
session_id('bbs6csrf' . bin2hex(random_bytes(12)));
session_start();
$_SESSION = [];
$GLOBALS['csrf_test_logs'] = [];

try {
    $token = \bbsengine6\util\csrfGetToken();
    csrf_test(preg_match('/\A[a-f0-9]{64}\z/', $token) === 1, 'generates a 32-byte hex token');
    csrf_test(\bbsengine6\util\csrfValidateToken($token), 'accepts the session token');
    csrf_test(!\bbsengine6\util\csrfValidateToken('wrong-token'), 'rejects a wrong token');
    csrf_test(!\bbsengine6\util\csrfValidateToken(str_repeat('z', 64)), 'rejects non-hex token material');

    $_SERVER['REQUEST_METHOD'] = 'POST';
    $_POST = ['csrf_token' => $token];
    csrf_test(\bbsengine6\util\csrfCheckRequest(), 'accepts a valid POST token');
    $_POST = [];
    csrf_test(!\bbsengine6\util\csrfCheckRequest(), 'rejects a missing POST token');
    $_POST = ['csrf_token' => ['not-a-string']];
    csrf_test(!\bbsengine6\util\csrfCheckRequest(), 'rejects an array-shaped POST token without throwing');

    $_SERVER['REQUEST_METHOD'] = 'GET';
    $_GET = [];
    csrf_test(\bbsengine6\util\csrfCheckRequest(), 'allows a read-only GET without a token by default');
    csrf_test(!\bbsengine6\util\csrfCheckRequest(true), 'can require a token on GET');
    $_GET = ['csrf_token' => ['not-a-string']];
    csrf_test(!\bbsengine6\util\csrfCheckRequest(), 'rejects an array-shaped GET token without throwing');

    $_SERVER['REQUEST_METHOD'] = 'PUT';
    csrf_test(!\bbsengine6\util\csrfCheckRequest(), 'rejects unknown mutating methods');
    $_SERVER['REQUEST_METHOD'] = 'DELETE';
    csrf_test(!\bbsengine6\util\csrfCheckRequest(), 'rejects DELETE without explicit CSRF handling');

    $_SESSION['csrf_token'] = ['corrupt'];
    $repaired = \bbsengine6\util\csrfGetToken();
    csrf_test(preg_match('/\A[a-f0-9]{64}\z/', $repaired) === 1, 'replaces malformed session token state');

    $sessionId = session_id();
    $fingerprint = \bbsengine6\util\sessionLogFingerprint($sessionId);
    csrf_test($fingerprint !== $sessionId, 'session log fingerprint is not the bearer ID');
    csrf_test(preg_match('/\A[a-f0-9]{24}\z/', $fingerprint) === 1, 'session fingerprint is a bounded hex value');
    csrf_test(\bbsengine6\util\sessionLogFingerprint($sessionId) === $fingerprint, 'fingerprint is stable for log correlation');
    csrf_test(\bbsengine6\util\sessionLogFingerprint([]) === 'invalid', 'malformed session IDs map to a safe marker');

    csrf_test(\bbsengine6\util\safeMenuUrl('/engine/login'), 'allows a root-relative menu URL');
    csrf_test(\bbsengine6\util\safeMenuUrl('https://example.com/docs'), 'allows an HTTPS menu URL');
    csrf_test(\bbsengine6\util\safeMenuUrl('//example.com/docs'), 'allows a valid protocol-relative menu URL');
    csrf_test(!\bbsengine6\util\safeMenuUrl('javascript:alert(1)'), 'rejects javascript menu URLs');
    csrf_test(!\bbsengine6\util\safeMenuUrl('data:text/html,hi'), 'rejects data menu URLs');
    csrf_test(!\bbsengine6\util\safeMenuUrl('//'), 'rejects protocol-relative URLs without a host');
    csrf_test(!\bbsengine6\util\safeMenuUrl("/path\r\nLocation: https://attacker.example"), 'rejects control characters in menu URLs');

    csrf_test(\bbsengine6\util\safeRedirectUrl('/engine/login') === '/engine/login', 'keeps a local redirect path');
    csrf_test(\bbsengine6\util\safeRedirectUrl('https://bbsengine.org/login?next=1') === '/login?next=1', 'normalizes absolute URLs to local paths');
    csrf_test(\bbsengine6\util\safeRedirectUrl('https://evil.example/phish') === '/phish', 'strips external hosts from absolute return URLs');
    csrf_test(\bbsengine6\util\safeRedirectUrl('//evil.example/phish') === false, 'rejects authority-relative redirects');
    csrf_test(\bbsengine6\util\safeRedirectUrl('javascript:alert(1)') === false, 'rejects script-scheme redirects');
    csrf_test(\bbsengine6\util\safeRedirectUrl("/path\r\nLocation: https://evil.example") === false, 'rejects header-injection characters in redirects');

    $sessionSource = file_get_contents(__DIR__ . '/../php/session.php');
    csrf_test(
        is_string($sessionSource)
            && preg_match('/logentry\([^;\n]*(?:sessionid\s*=|var_export\(\$sessionid)/i', $sessionSource) !== 1,
        'session handler logs no raw session IDs'
    );
} finally {
    $_SESSION = [];
    if (session_status() === PHP_SESSION_ACTIVE) {
        session_destroy();
    }
}

echo "Passed: {$passed}; failed: {$failed}\n";
exit($failed === 0 ? 0 : 1);

?>
