<?php

// Keep the old direct URL as a compatibility alias for the supported login flow.
$method = $_SERVER["REQUEST_METHOD"] ?? "GET";
header("Cache-Control: no-store");
header("Location: /login", true, $method === "POST" ? 303 : 302);
exit;

?>
