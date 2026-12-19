<?php

require_once("/srv/www/bbsengine6/php/bootstrap.php");

require_once("Text/CAPTCHA.php");
require_once("Text/CAPTCHA/Driver/Image.php");

if (($_SERVER["REQUEST_METHOD"] ?? "") !== "GET") {
    header("Allow: GET");
    http_response_code(405);
    header("Content-Type: text/plain; charset=UTF-8");
    exit("Method Not Allowed");
}

session_start();

$sessionVar = $_GET["var"] ?? "_HTML_QuickForm_CAPTCHA";
if (!is_string($sessionVar)
    || preg_match('/\A[A-Za-z0-9_-]{1,64}\z/', $sessionVar) !== 1) {
    http_response_code(400);
    header("Content-Type: text/plain; charset=UTF-8");
    exit("Invalid CAPTCHA request");
}

$captcha = $_SESSION[$sessionVar] ?? null;
if (!is_object($captcha)
    || !method_exists($captcha, "setPhrase")
    || !method_exists($captcha, "getCAPTCHAAsJPEG")) {
    http_response_code(404);
    header("Content-Type: text/plain; charset=UTF-8");
    exit("CAPTCHA not found");
}

try {
    // Force a new CAPTCHA for each one displayed.
    $captcha->setPhrase();
    $jpeg = $captcha->getCAPTCHAAsJPEG();
    if (!is_string($jpeg) || $jpeg === "") {
        throw new RuntimeException("CAPTCHA renderer returned no image");
    }
} catch (Throwable $e) {
    \bbsengine6\util\logentry("gencaptchaimage: image generation failed");
    http_response_code(500);
    header("Content-Type: text/plain; charset=UTF-8");
    exit("CAPTCHA unavailable");
}

header("Content-Type: image/jpeg");
header("X-Content-Type-Options: nosniff");
header("Cache-Control: no-store");
echo $jpeg;

?>
