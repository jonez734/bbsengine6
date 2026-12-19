<?php

declare(strict_types=1);

$root = realpath(__DIR__ . '/..');
$checks = [];

$login = file_get_contents($root . '/engine/login.php');
$join = file_get_contents($root . '/engine/join.php');
$libmember = file_get_contents($root . '/php/libmember.php');
$logout = file_get_contents($root . '/engine/logout.php');
$orgPage = file_get_contents($root . '/www/org/skin/tmpl/page.tmpl');
$greetings = file_get_contents($root . '/skin/tmpl/topbar-greetings.tmpl');
$credits = file_get_contents($root . '/skin/tmpl/topbar-credits.tmpl');

$checks[] = [is_string($login) && !str_contains($login, 'crypt('), 'login does not use PostgreSQL crypt()'];
$checks[] = [is_string($login) && !str_contains($login, 'verifiedbyid'), 'login uses the current member schema'];
$checks[] = [is_string($login) && str_contains($login, 'memberlib\\checkpassword'), 'login uses local bbsengine6 password verification'];
$checks[] = [is_string($login) && str_contains($login, 'memberlib\\approved') && str_contains($login, 'EMAILVERIFIED'), 'login enforces current approval and email-verification flags'];
$rotationStart = is_string($login) ? strpos($login, 'function login_rotate_session_id') : false;
$rotationEnd = is_string($login) ? strpos($login, 'function login_validate', $rotationStart === false ? 0 : $rotationStart) : false;
$rotation = ($rotationStart !== false && $rotationEnd !== false)
    ? substr($login, $rotationStart, $rotationEnd - $rotationStart)
    : '';
$clearAuthAt = strpos($rotation, 'unset($_SESSION["currentmoniker"], $_SESSION["currentmemberid"])');
$regenerateAt = strpos($rotation, 'session_regenerate_id(false)');
$checks[] = [is_string($login)
    && $rotation !== ''
    && str_contains($login, '!login_rotate_session_id()')
    && $clearAuthAt !== false
    && $regenerateAt !== false
    && $clearAuthAt < $regenerateAt
    && !str_contains($login, 'session_regenerate_id(true)'), 'login rotates without deleting old data or retaining old auth markers'];
$checks[] = [is_string($login) && str_contains($login, 'setflag("AUTHENTICATED", true, $moniker)'), 'login writes authentication state by moniker'];
$checks[] = [is_string($join) && str_contains($join, 'password\\hash_password'), 'registration hashes passwords through bbsengine6'];
$checks[] = [is_string($join) && str_contains($join, 'createdbymoniker') && !str_contains($join, 'createdbyid'), 'registration uses moniker-based member columns'];
$checks[] = [is_string($libmember)
    && str_contains($libmember, 'function setflag($name, $value, $moniker=null)')
    && str_contains($libmember, 'ON CONFLICT (moniker, name)'), 'flag updates use the moniker key'];
$checks[] = [is_string($logout) && str_contains($logout, 'setflag("AUTHENTICATED", false, $moniker)'), 'logout clears authentication by moniker'];
$checks[] = [is_string($orgPage) && str_contains($orgPage, '$currentmoniker !== null'), 'org UI gating uses moniker instead of numeric ID'];
$checks[] = [is_string($greetings) && str_contains($greetings, '$currentmoniker !== null'), 'greeting visibility uses moniker'];
$checks[] = [is_string($credits) && str_contains($credits, '$currentmoniker !== null'), 'credits visibility uses moniker'];

$passed = 0;
$failed = 0;
foreach ($checks as [$condition, $description]) {
    if ($condition) {
        $passed++;
        echo "PASS: {$description}\n";
    } else {
        $failed++;
        echo "FAIL: {$description}\n";
    }
}

echo "Passed: {$passed}; failed: {$failed}\n";
exit($failed === 0 ? 0 : 1);

?>
