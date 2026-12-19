<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");
require_once("config.php");
require_once("engine.php");
require_once("session.php");

header("Cache-Control: no-store");

if (($_SERVER["REQUEST_METHOD"] ?? "GET") === "POST") {
    // The canonical handler enforces POST and validates the synchronizer token.
    require_once(dirname(__DIR__, 3) . "/engine/logout.php");
    exit;
}
if (($_SERVER["REQUEST_METHOD"] ?? "GET") !== "GET") {
    header("Allow: GET, POST");
    http_response_code(405);
    header("Content-Type: text/plain; charset=UTF-8");
    exit("Method Not Allowed");
}

\bbsengine6\session\start();
header("Content-Type: text/html; charset=UTF-8");
echo '<!doctype html><html lang="en"><meta charset="utf-8"><title>Log out</title>';
echo '<h1>Log out</h1><form method="post" action="/logout">';
echo \bbsengine6\util\csrfTokenField();
echo '<button type="submit">Log out</button></form></html>';

?>
